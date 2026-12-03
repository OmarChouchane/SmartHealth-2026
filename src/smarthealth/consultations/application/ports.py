"""Ports sortants : ce dont les cas d'usage ont besoin, sans dire comment c'est fait."""
from collections.abc import Sequence
from typing import Protocol

from smarthealth.consultations.domain.model import Consultation, PraticienId


class ConsultationRepository(Protocol):
    def save(self, consultation: Consultation, events: Sequence[object] = ()) -> None:
        """Enregistre la consultation ET ses événements de façon atomique (outbox).

        Lève DomainError si le créneau est pris entre-temps (garde côté base, concurrence).
        """
        ...

    def get(self, consultation_id: str) -> Consultation | None: ...
    def list_by_praticien(self, praticien_id: PraticienId) -> list[Consultation]: ...
