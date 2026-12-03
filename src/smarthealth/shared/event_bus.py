"""Bus d'événements in-memory (adaptateur du port EventPublisher).

Un abonné en panne ne bloque ni l'émetteur ni les autres abonnés : l'événement
est gardé dans `en_echec` et rejoué par `rejouer_echecs()` (démo de résilience EDA).
En production : RabbitMQ/Kafka + transactional outbox derrière le même port.
"""
import logging
from collections import defaultdict
from typing import Any, Callable

log = logging.getLogger(__name__)
Handler = Callable[[Any], None]


class InMemoryEventBus:
    def __init__(self) -> None:
        self._abonnes: dict[type, list[Handler]] = defaultdict(list)
        self.en_echec: list[tuple[Any, Handler]] = []

    def subscribe(self, event_type: type, handler: Handler) -> None:
        self._abonnes[event_type].append(handler)

    def publish(self, event: Any) -> None:
        for handler in self._abonnes[type(event)]:
            self._livrer(event, handler)

    def rejouer_echecs(self) -> None:
        a_rejouer, self.en_echec = self.en_echec, []
        for event, handler in a_rejouer:
            self._livrer(event, handler)

    def _livrer(self, event: Any, handler: Handler) -> None:
        try:
            handler(event)
        except Exception:  # noqa: BLE001 — isoler l'abonné défaillant
            # Pas de données patient dans les logs : seulement le type d'événement.
            log.warning("Échec de livraison de %s, mis en attente", type(event).__name__)
            self.en_echec.append((event, handler))
