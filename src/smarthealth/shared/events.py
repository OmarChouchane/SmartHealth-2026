"""Kernel partagé : contrats d'événements entre modules. Rien de métier ici."""
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ConsultationDemandee:
    consultation_id: str
    patient_id: str
    praticien_id: str
    debut: datetime
    fin: datetime
    motif: str


@dataclass(frozen=True)
class ConsultationValidee:
    consultation_id: str
    patient_id: str
    praticien_id: str
    debut: datetime
