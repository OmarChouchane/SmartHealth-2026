"""Tests d'intégration : API REST + SQLite + outbox + projection CQRS + notifications."""
import pytest
from fastapi.testclient import TestClient

DEMANDE = {
    "patient_id": "P-001",
    "praticien_id": "DR-01",
    "debut": "2026-12-10T09:00:00",
    "fin": "2026-12-10T09:30:00",
    "motif": "Suivi glycémie",
}


@pytest.fixture
def client(make_app):
    return TestClient(make_app())


def canaux(journal: dict) -> list[str]:
    return sorted(n["canal"] for n in journal["envoyees"])


def test_flux_complet_demande_validation_historique(client):
    r = client.post("/consultations", json=DEMANDE)
    assert r.status_code == 201
    cid = r.json()["id"]

    # La projection de lecture est alimentée par l'événement ConsultationDemandee
    assert client.get("/patients/P-001/historique").json()[0]["statut"] == "DEMANDEE"

    assert client.post(f"/consultations/{cid}/validation").json()["statut"] == "VALIDEE"
    assert client.get("/patients/P-001/historique").json()[0]["statut"] == "VALIDEE"

    journal = client.get("/demo/notifications").json()
    assert canaux(journal) == ["email", "sms"] and journal["en_attente"] == 0


def test_chevauchement_renvoie_409(client):
    client.post("/consultations", json=DEMANDE)
    r = client.post("/consultations", json={**DEMANDE, "patient_id": "P-002"})
    assert r.status_code == 409


def test_validation_inconnue_404(client):
    assert client.post("/consultations/inconnue/validation").status_code == 404


def test_double_validation_409(client):
    cid = client.post("/consultations", json=DEMANDE).json()["id"]
    client.post(f"/consultations/{cid}/validation")
    assert client.post(f"/consultations/{cid}/validation").status_code == 409


def test_resilience_eda_sms_en_panne_puis_rejoue(client):
    """Le SMS est down : la validation réussit quand même, le SMS part au rétablissement."""
    client.post("/demo/sms/panne/true")
    cid = client.post("/consultations", json=DEMANDE).json()["id"]

    assert client.post(f"/consultations/{cid}/validation").status_code == 200
    journal = client.get("/demo/notifications").json()
    assert canaux(journal) == ["email"]  # les autres consommateurs ne sont pas bloqués
    assert journal["en_attente"] == 1

    client.post("/demo/sms/panne/false")  # le relais tourne après chaque écriture
    journal = client.get("/demo/notifications").json()
    assert canaux(journal) == ["email", "sms"] and journal["en_attente"] == 0
    assert len(client.app.state.smtp.journal) == 1  # pas de doublon d'email au rejeu
