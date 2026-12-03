"""Adaptateur entrant : API REST. Traduit HTTP <-> cas d'usage, aucune règle métier ici."""
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from smarthealth.consultations.application.use_cases import (
    ConsultationIntrouvable,
    DemanderConsultation,
    DemanderConsultationCommand,
    ValiderConsultation,
)
from smarthealth.consultations.domain.model import Consultation, DomainError


class DemandeIn(BaseModel):
    patient_id: str
    praticien_id: str
    debut: datetime
    fin: datetime
    motif: str


class ConsultationOut(BaseModel):
    id: str
    statut: str

    @classmethod
    def from_entity(cls, c: Consultation) -> "ConsultationOut":
        return cls(id=c.id, statut=c.statut.value)


def build_router(demander: DemanderConsultation, valider: ValiderConsultation) -> APIRouter:
    router = APIRouter(prefix="/consultations", tags=["consultations (écriture)"])

    @router.post("", status_code=201)
    def demander_consultation(body: DemandeIn) -> ConsultationOut:
        try:
            return ConsultationOut.from_entity(
                demander.execute(DemanderConsultationCommand(**body.model_dump()))
            )
        except DomainError as e:
            raise HTTPException(409, str(e)) from e

    @router.post("/{consultation_id}/validation")
    def valider_consultation(consultation_id: str) -> ConsultationOut:
        try:
            return ConsultationOut.from_entity(valider.execute(consultation_id))
        except ConsultationIntrouvable as e:
            raise HTTPException(404, "Consultation introuvable") from e
        except DomainError as e:
            raise HTTPException(409, str(e)) from e

    return router
