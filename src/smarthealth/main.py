"""Composition root du monolithe modulaire : câble modules, adaptateurs et bus."""
import sqlite3

from fastapi import FastAPI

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
)
from smarthealth.shared.event_bus import InMemoryEventBus
from smarthealth.shared.events import ConsultationDemandee, ConsultationValidee


def create_app(write_db: str = "smarthealth_write.db", read_db: str = "smarthealth_read.db") -> FastAPI:
    # CQRS : deux bases distinctes (écriture normalisée / lecture dénormalisée).
    write_conn = sqlite3.connect(write_db, check_same_thread=False)
    read_conn = sqlite3.connect(read_db, check_same_thread=False)

    bus = InMemoryEventBus()
    repo = SqliteConsultationRepository(write_conn)
    projection = HistoriqueProjection(read_conn)
    smtp, sms = FakeSmtpNotifier(), FakeSmsNotifier()

    bus.subscribe(ConsultationDemandee, projection.on_demandee)
    bus.subscribe(ConsultationValidee, projection.on_validee)
    bus.subscribe(ConsultationValidee, NotificationService(smtp).on_consultation_validee)
    bus.subscribe(ConsultationValidee, NotificationService(sms).on_consultation_validee)

    app = FastAPI(title="SmartHealth 2026 — Gestion des Consultations")
    app.include_router(build_router(DemanderConsultation(repo, bus), ValiderConsultation(repo, bus)))

    @app.get("/patients/{patient_id}/historique", tags=["history (lecture CQRS)"])
    def historique(patient_id: str) -> list[dict]:
        return projection.historique(patient_id)

    # --- endpoints de démo (journal des fakes, simulation de panne) ---
    @app.get("/demo/notifications", tags=["demo"])
    def journal_notifications() -> dict:
        return {"email": smtp.journal, "sms": sms.journal, "en_attente": len(bus.en_echec)}

    @app.post("/demo/sms/panne/{etat}", tags=["demo"])
    def panne_sms(etat: bool) -> dict:
        sms.en_panne = etat
        if not etat:
            bus.rejouer_echecs()
        return {"sms_en_panne": sms.en_panne, "en_attente": len(bus.en_echec)}

    app.state.bus, app.state.sms, app.state.smtp = bus, sms, smtp
    return app
