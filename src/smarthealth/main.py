"""Composition root du monolithe modulaire : câble modules, adaptateurs et outbox."""
import sqlite3

from fastapi import FastAPI, Request

from smarthealth.consultations.adapters.inbound.rest_api import build_router
from smarthealth.consultations.adapters.outbound.sqlite_repository import (
    SqliteConsultationRepository,
)
from smarthealth.consultations.application.use_cases import (
    DemanderConsultation,
    ValiderConsultation,
)
from smarthealth.history.projection import HistoriqueProjection
from smarthealth.notifications.service import (
    FakeSmsNotifier,
    FakeSmtpNotifier,
    NotificationService,
    lister_envoyees,
)
from smarthealth.shared.events import ConsultationDemandee, ConsultationValidee
from smarthealth.shared.outbox import OutboxRelay


def create_app(
    write_db: str = "smarthealth_write.db",
    read_db: str = "smarthealth_read.db",
    notif_db: str = "smarthealth_notifications.db",
    smtp: FakeSmtpNotifier | None = None,
    sms: FakeSmsNotifier | None = None,
) -> FastAPI:
    # Écriture (consultations + outbox) : une connexion par opération, dans le repository.
    # Lecture CQRS et notifications : chaque module a sa propre base.
    read_conn = sqlite3.connect(read_db, check_same_thread=False)
    notif_conn = sqlite3.connect(notif_db, check_same_thread=False)
    smtp = smtp or FakeSmtpNotifier()
    sms = sms or FakeSmsNotifier()

    repo = SqliteConsultationRepository(write_db)
    relay = OutboxRelay(write_db)
    projection = HistoriqueProjection(read_conn)

    # Noms d'abonnés stables : ils identifient les livraisons déjà faites entre redémarrages.
    relay.subscribe(ConsultationDemandee, "history", projection.on_demandee)
    relay.subscribe(ConsultationValidee, "history", projection.on_validee)
    relay.subscribe(ConsultationValidee, "notifications.email",
                    NotificationService(smtp, "email", notif_conn).on_consultation_validee)
    relay.subscribe(ConsultationValidee, "notifications.sms",
                    NotificationService(sms, "sms", notif_conn).on_consultation_validee)

    app = FastAPI(title="SmartHealth 2026 — Gestion des Consultations")
    app.include_router(build_router(DemanderConsultation(repo), ValiderConsultation(repo)))

    @app.middleware("http")
    async def relayer_apres_ecriture(request: Request, call_next):
        # Démo : le relais tourne après chaque écriture. En production : un worker séparé.
        response = await call_next(request)
        if request.method != "GET":
            relay.dispatch()
        return response

    @app.get("/patients/{patient_id}/historique", tags=["history (lecture CQRS)"])
    def historique(patient_id: str) -> list[dict]:
        return projection.historique(patient_id)

    # --- endpoints de démo (journal des envois, simulation de panne) ---
    @app.get("/demo/notifications", tags=["demo"])
    def journal_notifications() -> dict:
        return {"envoyees": lister_envoyees(notif_conn), "en_attente": relay.en_attente()}

    @app.post("/demo/sms/panne/{etat}", tags=["demo"])
    def panne_sms(etat: bool) -> dict:
        sms.en_panne = etat
        return {"sms_en_panne": sms.en_panne}

    # Au démarrage : reprendre les événements restés en attente (ex. après un crash).
    relay.dispatch()

    app.state.relay, app.state.smtp, app.state.sms = relay, smtp, sms
    app.state.connexions = [read_conn, notif_conn]
    return app
