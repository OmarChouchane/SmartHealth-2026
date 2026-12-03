# ADR 0003 — CQRS pour l'historique patient

**Contexte :** l'historique est lu bien plus souvent qu'il n'est écrit, avec une cible p95 < 300 ms.
**Décision :** modèle d'écriture normalisé (table `consultations`) et modèle de lecture dénormalisé (`historique_patient`) alimenté par les événements, dans une base séparée.
**Conséquences :** + lectures rapides sans jointure, scaling indépendant ; − cohérence à terme, deux copies de données de santé à protéger. Les invariants restent vérifiés sur le modèle d'écriture.
