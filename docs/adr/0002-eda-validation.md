# ADR 0002 — Communication par événements pour la validation

**Contexte :** la validation déclenche des notifications et la mise à jour de l'historique ; le SMS est un service externe peu fiable.
**Décision :** publier `ConsultationValidee` sur un bus (port `EventPublisher` ; in-memory en démo, RabbitMQ + transactional outbox en production).
**Conséquences :** + pas de couplage temporel, résilience, ajout de consommateurs sans modifier l'émetteur ; − cohérence à terme, débogage → traces distribuées, consommateurs idempotents obligatoires.
