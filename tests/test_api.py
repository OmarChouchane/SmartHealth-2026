"""Tests d'intégration : API REST + SQLite + bus + projection CQRS + notifications."""
import pytest
from fastapi.testclient import TestClient

from smarthealth.main import create_app

DEMANDE = {
    "patient_id": "P-001",
    "praticien_id": "DR-01",
    "debut": "2026-12-10T09:00:00",
    "fin": "2026-12-10T09:30:00",
    "motif": "Suivi glycémie",
}


@pytest.fixture
def client():
    return TestClient(create_app(":memory:", ":memory:"))


def test_flux_complet_demande_validation_historique(client):
    r = client.post("/consultations", json=DEMANDE)
    assert r.status_code == 201
    cid = r.json()["id"]

    # La projection de lecture est alimentée par l'événement ConsultationDemandee
    assert client.get("/patients/P-001/historique").json()[0]["statut"] == "DEMANDEE"

    assert client.post(f"/consultations/{cid}/validation").json()["statut"] == "VALIDEE"
    assert client.get("/patients/P-001/historique").json()[0]["statut"] == "VALIDEE"

    journal = client.get("/demo/notifications").json()
    assert len(journal["email"]) == 1 and len(journal["sms"]) == 1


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
    assert journal["sms"] == [] and journal["en_attente"] == 1
    assert len(journal["email"]) == 1  # les autres consommateurs ne sont pas bloqués

    client.post("/demo/sms/panne/false")
    journal = client.get("/demo/notifications").json()
    assert len(journal["sms"]) == 1 and journal["en_attente"] == 0
    assert len(journal["email"]) == 1  # pas de doublon d'email au rejeu
