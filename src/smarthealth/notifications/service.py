"""Module notifications : réagit à ConsultationValidee (consommateur EDA).

Port `Notifier` + adaptateurs SMTP/SMS factices qui écrivent dans un journal en mémoire.
Idempotent : chaque envoi est mémorisé par (event_id, canal) dans la base du module ;
un événement relivré (rejeu, redémarrage) n'est pas renvoyé.
"""
import sqlite3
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
    def __init__(self, en_panne: bool = False) -> None:
        self.journal: list[dict] = []
        self.en_panne = en_panne  # pour la démo de résilience

    def envoyer(self, destinataire: str, message: str) -> None:
        if self.en_panne:
            raise ConnectionError("Passerelle SMS indisponible")
        self.journal.append({"canal": "sms", "a": destinataire, "message": message})


def ensure_table(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS notifications_envoyees (
                event_id TEXT NOT NULL,
                canal TEXT NOT NULL,
                consultation_id TEXT NOT NULL,
                PRIMARY KEY (event_id, canal)
            )"""
        )


def lister_envoyees(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT event_id, canal, consultation_id FROM notifications_envoyees")
    return [{"event_id": e, "canal": c, "consultation_id": cid} for e, c, cid in rows]


class NotificationService:
    """Un service par canal : si le SMS échoue, seul le SMS est rejoué (pas de double email)."""

    def __init__(self, notifier: Notifier, canal: str, conn: sqlite3.Connection) -> None:
        self.notifier, self.canal, self.conn = notifier, canal, conn
        ensure_table(conn)

    def on_consultation_validee(self, e: ConsultationValidee) -> None:
        if self._deja_envoye(e.event_id):
            return  # relivraison : déjà traité
        message = f"Votre consultation du {e.debut:%d/%m/%Y %H:%M} est confirmée."
        self.notifier.envoyer(e.patient_id, message)
        # Limite : un crash entre l'envoi et cet INSERT renverrait le message. En production,
        # passer event_id comme clé d'idempotence au fournisseur SMS/SMTP.
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO notifications_envoyees VALUES (?, ?, ?)",
                (e.event_id, self.canal, e.consultation_id),
            )

    def _deja_envoye(self, event_id: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM notifications_envoyees WHERE event_id = ? AND canal = ?",
            (event_id, self.canal),
        ).fetchone() is not None
