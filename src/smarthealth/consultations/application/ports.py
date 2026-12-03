"""Ports sortants : ce dont les cas d'usage ont besoin, sans dire comment c'est fait."""
from typing import Any, Protocol

from smarthealth.consultations.domain.model import Consultation, PraticienId


class ConsultationRepository(Protocol):
    def save(self, consultation: Consultation) -> None: ...
    def get(self, consultation_id: str) -> Consultation | None: ...
    def list_by_praticien(self, praticien_id: PraticienId) -> list[Consultation]: ...


class EventPublisher(Protocol):
    def publish(self, event: Any) -> None: ...
