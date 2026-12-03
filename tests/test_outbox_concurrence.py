"""Outbox persistante, redémarrage, idempotence des handlers, garde de concurrence."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from smarthealth.consultations.adapters.outbound.sqlite_repository import (
    SqliteConsultationRepository,
)
from smarthealth.consultations.application.use_cases import (
    DemanderConsultation,
    DemanderConsultationCommand,
)
from smarthealth.consultations.domain.model import (
    Consultation,
    CreneauHoraire,
    DomainError,
    Motif,
    PatientId,
    PraticienId,
)
from smarthealth.history.projection import HistoriqueProjection
from smarthealth.notifications.service import FakeSmsNotifier, NotificationService
from smarthealth.shared.events import ConsultationDemandee, ConsultationValidee

T0 = datetime(2026, 12, 10, 9, 0)
DEMANDE = {
    "patient_id": "P-001", "praticien_id": "DR-01",
    "debut": "2026-12-10T09:00:00", "fin": "2026-12-10T09:30:00", "motif": "Contrôle",
}


def consultation(patient: str = "P-001") -> Consultation:
    return Consultation(
        PatientId(patient), PraticienId("DR-01"),
        CreneauHoraire(T0, T0 + timedelta(minutes=30)), Motif("Contrôle"),
    )


def outbox_count(db: str) -> int:
    with sqlite3.connect(db) as conn:
        return conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]


# --- Outbox : persistance et atomicité ---

def test_evenement_en_attente_survit_au_redemarrage(make_app):
    """SMS down -> validation -> redémarrage (SMS toujours down) -> SMS rétabli -> envoyé une fois."""
    app1 = make_app(sms=FakeSmsNotifier(en_panne=True))
    c1 = TestClient(app1)
    cid = c1.post("/consultations", json=DEMANDE).json()["id"]
    c1.post(f"/consultations/{cid}/validation")
    assert c1.get("/demo/notifications").json()["en_attente"] == 1

    # Redémarrage : nouveaux objets, rien en mémoire, mêmes fichiers SQLite.
    app2 = make_app(sms=FakeSmsNotifier(en_panne=True))
    c2 = TestClient(app2)
    assert c2.get("/demo/notifications").json()["en_attente"] == 1  # toujours là

    c2.post("/demo/sms/panne/false")
    journal = c2.get("/demo/notifications").json()
    assert journal["en_attente"] == 0
    assert len(app2.state.sms.journal) == 1   # SMS envoyé après le redémarrage
    assert app2.state.smtp.journal == []      # email déjà livré avant : pas renvoyé
    assert c2.get("/patients/P-001/historique").json()[0]["statut"] == "VALIDEE"


def test_outbox_et_consultation_dans_la_meme_transaction(tmp_path):
    db = str(tmp_path / "w.db")
    repo = SqliteConsultationRepository(db)
    c = consultation()
    with pytest.raises(TypeError):
        repo.save(c, [object()])  # événement non sérialisable -> échec dans la transaction
    assert repo.get(c.id) is None  # rollback : ni consultation…
    assert outbox_count(db) == 0   # …ni événement


# --- Idempotence des handlers ---

def test_notification_idempotente():
    sms = FakeSmsNotifier()
    service = NotificationService(sms, "sms", sqlite3.connect(":memory:"))
    e = ConsultationValidee("C-1", "P-001", "DR-01", T0)
    service.on_consultation_validee(e)
    service.on_consultation_validee(e)  # relivraison
    assert len(sms.journal) == 1


def test_projection_idempotente():
    projection = HistoriqueProjection(sqlite3.connect(":memory:"))
    demandee = ConsultationDemandee("C-1", "P-001", "DR-01", T0, T0 + timedelta(minutes=30), "x")
    projection.on_demandee(demandee)
    projection.on_validee(ConsultationValidee("C-1", "P-001", "DR-01", T0))
    projection.on_demandee(demandee)  # relivraison tardive : ne doit pas revenir à DEMANDEE
    historique = projection.historique("P-001")
    assert len(historique) == 1 and historique[0]["statut"] == "VALIDEE"


# --- Concurrence : règle de non-chevauchement ---

def test_garde_base_rejette_un_agenda_perime(tmp_path):
    """Course check-then-act : deux demandes lisent le même agenda vide, la 2e écriture est refusée."""
    db = str(tmp_path / "w.db")
    repo = SqliteConsultationRepository(db)
    agenda_lu = repo.list_by_praticien(PraticienId("DR-01"))  # lu par les deux requêtes : vide
    a = Consultation.demander(PatientId("P-001"), PraticienId("DR-01"),
                              CreneauHoraire(T0, T0 + timedelta(minutes=30)), Motif("a"), agenda_lu)
    b = Consultation.demander(PatientId("P-002"), PraticienId("DR-01"),
                              CreneauHoraire(T0 + timedelta(minutes=15), T0 + timedelta(minutes=45)),
                              Motif("b"), agenda_lu)
    repo.save(a, [ConsultationDemandee(a.id, "P-001", "DR-01", T0, T0, "a")])
    with pytest.raises(DomainError, match="occupé"):
        repo.save(b, [ConsultationDemandee(b.id, "P-002", "DR-01", T0, T0, "b")])
    assert repo.get(b.id) is None and outbox_count(db) == 1  # rien de b n'est écrit


def test_demandes_concurrentes_un_seul_gagnant(tmp_path):
    repo = SqliteConsultationRepository(str(tmp_path / "w.db"))
    use_case = DemanderConsultation(repo)

    def demander(i: int) -> bool:
        try:
            use_case.execute(DemanderConsultationCommand(
                f"P-{i}", "DR-01", T0, T0 + timedelta(minutes=30), "Contrôle"))
            return True
        except DomainError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        resultats = list(pool.map(demander, range(8)))
    assert resultats.count(True) == 1
    assert len(repo.list_by_praticien(PraticienId("DR-01"))) == 1
