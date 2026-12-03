"""Ports entrants (cas d'usage). Orchestrent le domaine et les ports sortants."""
from dataclasses import dataclass
from datetime import datetime

from smarthealth.consultations.application.ports import ConsultationRepository, EventPublisher
from smarthealth.consultations.domain.model import (
    Consultation,
    CreneauHoraire,
    Motif,
    PatientId,
    PraticienId,
)
from smarthealth.shared.events import ConsultationDemandee, ConsultationValidee


class ConsultationIntrouvable(Exception):
    pass


@dataclass(frozen=True)
class DemanderConsultationCommand:
    patient_id: str
    praticien_id: str
    debut: datetime
    fin: datetime
    motif: str


class DemanderConsultation:
    def __init__(self, repo: ConsultationRepository, events: EventPublisher) -> None:
        self.repo, self.events = repo, events

    def execute(self, cmd: DemanderConsultationCommand) -> Consultation:
        praticien = PraticienId(cmd.praticien_id)
        consultation = Consultation.demander(
            PatientId(cmd.patient_id),
            praticien,
            CreneauHoraire(cmd.debut, cmd.fin),
            Motif(cmd.motif),
            agenda_praticien=self.repo.list_by_praticien(praticien),
        )
        self.repo.save(consultation)
        self.events.publish(ConsultationDemandee(
            consultation.id, cmd.patient_id, cmd.praticien_id, cmd.debut, cmd.fin, cmd.motif,
        ))
        return consultation


class ValiderConsultation:
    def __init__(self, repo: ConsultationRepository, events: EventPublisher) -> None:
        self.repo, self.events = repo, events

    def execute(self, consultation_id: str) -> Consultation:
        consultation = self.repo.get(consultation_id)
        if consultation is None:
            raise ConsultationIntrouvable(consultation_id)
        consultation.valider()
        self.repo.save(consultation)
        self.events.publish(ConsultationValidee(
            consultation.id,
            consultation.patient_id.value,
            consultation.praticien_id.value,
            consultation.creneau.debut,
        ))
        return consultation
