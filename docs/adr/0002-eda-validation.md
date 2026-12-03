# ADR 0002 — Communication par événements pour la validation

**Contexte :** la validation déclenche des notifications et la mise à jour de l'historique ; le SMS est un service externe peu fiable.
**Décision :** le repository écrit `ConsultationValidee` dans une table `outbox` dans la même transaction que le changement de statut (transactional outbox, SQLite). Un relais livre chaque événement à chaque abonné et enregistre les livraisons ; en production il publie vers RabbitMQ.
**Conséquences :** + pas de couplage temporel ; aucun événement perdu, même en cas de crash ou de redémarrage ; ajout de consommateurs sans modifier l'émetteur. − cohérence à terme ; livraison « au moins une fois » → handlers idempotents obligatoires (clé `event_id`) ; débogage → traces distribuées.
