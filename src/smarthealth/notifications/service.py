"""Module notifications : réagit à ConsultationValidee (consommateur EDA).

Port `Notifier` + adaptateurs SMTP/SMS factices qui écrivent dans un journal en mémoire.
"""
from typing import Protocol

from smarthealth.shared.events import ConsultationValidee


class Notifier(Protocol):
    def envoyer(self, destinataire: str, message: str) -> None: ...


class FakeSmtpNotifier:
    def __init__(self) -> None:
        self.journal: list[dict] = []

    def envoyer(self, destinataire: str, message: str) -> None:
        self.journal.append({"canal": "email", "a": destinataire, "message": message})


class FakeSmsNotifier:
    def __init__(self) -> None:
        self.journal: list[dict] = []
        self.en_panne = False  # pour la démo de résilience

    def envoyer(self, destinataire: str, message: str) -> None:
        if self.en_panne:
            raise ConnectionError("Passerelle SMS indisponible")
        self.journal.append({"canal": "sms", "a": destinataire, "message": message})


class NotificationService:
    """Un service par canal : si le SMS échoue, seul le SMS est rejoué (pas de double email)."""

    def __init__(self, notifier: Notifier) -> None:
        self.notifier = notifier

    def on_consultation_validee(self, e: ConsultationValidee) -> None:
        message = f"Votre consultation du {e.debut:%d/%m/%Y %H:%M} est confirmée."
        self.notifier.envoyer(e.patient_id, message)
