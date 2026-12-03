"""Transactional outbox (SQLite) + relais de livraison « au moins une fois ».

1. `enqueue()` écrit l'événement dans la table `outbox` DANS la transaction de l'appelant
   (même connexion, même COMMIT que le changement métier) : pas d'événement perdu, pas
   d'événement fantôme si la transaction échoue.
2. `OutboxRelay.dispatch()` livre les événements en attente à chaque abonné et enregistre
   chaque livraison réussie dans `outbox_livraisons`. Tout est persistant : un redémarrage
   reprend là où on s'était arrêté.
3. Un abonné en échec est bloqué pour la suite du lot : ses événements suivants attendent,
   ce qui préserve l'ordre par abonné. Les autres abonnés ne sont pas affectés.
4. Un crash entre « handler réussi » et « livraison enregistrée » provoque une seconde
   livraison : les handlers DOIVENT être idempotents (clé : event_id).

En production : même principe, le relais publie vers RabbitMQ au lieu d'appeler les handlers.
"""
import logging
import sqlite3
import threading
from collections import defaultdict
from contextlib import closing
from typing import Any, Callable

from smarthealth.shared.events import deserialize, serialize

log = logging.getLogger(__name__)
Handler = Callable[[Any], None]


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL UNIQUE,
            type TEXT NOT NULL,
            payload TEXT NOT NULL,
            traite INTEGER NOT NULL DEFAULT 0
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS outbox_livraisons (
            event_id TEXT NOT NULL,
            abonne TEXT NOT NULL,
            PRIMARY KEY (event_id, abonne)
        )"""
    )


def enqueue(conn: sqlite3.Connection, event: Any) -> None:
    """À appeler à l'intérieur de la transaction métier (ne fait PAS de commit)."""
    nom, payload = serialize(event)
    conn.execute(
        "INSERT INTO outbox (event_id, type, payload) VALUES (?, ?, ?)",
        (event.event_id, nom, payload),
    )


class OutboxRelay:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._abonnes: dict[type, list[tuple[str, Handler]]] = defaultdict(list)
        self._lock = threading.Lock()  # un seul relais actif à la fois dans ce processus
        with self._connect() as conn:
            ensure_tables(conn)

    def subscribe(self, event_type: type, abonne: str, handler: Handler) -> None:
        """`abonne` : nom stable, sert à mémoriser les livraisons entre redémarrages."""
        self._abonnes[event_type].append((abonne, handler))

    def dispatch(self) -> None:
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, event_id, type, payload FROM outbox WHERE traite = 0 ORDER BY id"
            ).fetchall()
            bloques: set[str] = set()
            for id_, event_id, type_, payload in rows:
                event = deserialize(type_, payload)
                complet = True
                for abonne, handler in self._abonnes[type(event)]:
                    if self._deja_livre(conn, event_id, abonne):
                        continue
                    if abonne in bloques or not self._livrer(conn, event, abonne, handler):
                        bloques.add(abonne)
                        complet = False
                if complet:
                    with conn:
                        conn.execute("UPDATE outbox SET traite = 1 WHERE id = ?", (id_,))

    def en_attente(self) -> int:
        with closing(self._connect()) as conn:
            return conn.execute("SELECT COUNT(*) FROM outbox WHERE traite = 0").fetchone()[0]

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=5)

    @staticmethod
    def _deja_livre(conn: sqlite3.Connection, event_id: str, abonne: str) -> bool:
        return conn.execute(
            "SELECT 1 FROM outbox_livraisons WHERE event_id = ? AND abonne = ?",
            (event_id, abonne),
        ).fetchone() is not None

    @staticmethod
    def _livrer(conn: sqlite3.Connection, event: Any, abonne: str, handler: Handler) -> bool:
        try:
            handler(event)
        except Exception:  # noqa: BLE001 — isoler l'abonné défaillant
            # Pas de données patient dans les logs : type d'événement et abonné seulement.
            log.warning("Échec de livraison de %s à %s, sera rejoué", type(event).__name__, abonne)
            return False
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO outbox_livraisons VALUES (?, ?)", (event.event_id, abonne)
            )
        return True
