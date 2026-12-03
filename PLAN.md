# Plan de travail avec Claude Code — SmartHealth 2026

Règle d'or pour l'oral : après chaque étape, demande à Claude
« Explique-moi ce que tu viens de faire et pourquoi, comme si j'étais le prof qui me questionne. »
Note les réponses dans `docs/notes-oral.md`. Si tu ne sais pas l'expliquer, ce n'est pas fini.

Lance Claude Code en mode plan (`Shift+Tab`) pour chaque étape : il propose, tu valides, puis il code.

---

## Étape 0 — Squelette (≈1 h)
> Lis CLAUDE.md. Crée le squelette du repo : pyproject (uv), docker-compose (Postgres, RabbitMQ,
> otel-collector, Jaeger), Makefile, config import-linter avec les contrats hexagonaux et de
> frontières de modules, CI GitHub Actions qui lance lint + tests. Aucun code métier encore.

**Vérif :** `make lint` échoue si tu ajoutes volontairement `import fastapi` dans `domain/`.
(Bonne démo pour l'oral : la règle d'architecture est appliquée par la CI, pas seulement par une promesse.)

## Étape 1 — Phase 1 : dossier d'analyse (`docs/phase1.md`)
> Rédige docs/phase1.md : 3 BF prioritaires, 5 BNF (performance, disponibilité, sécurité/confidentialité,
> scalabilité, auditabilité/conformité), un scénario de qualité à 6 éléments pour la performance sous
> charge avec une mesure chiffrée (ex. p95 < 300 ms à 10 000 req/s). Puis la grille d'arbitrage :
> distingue architecture vs design local, et évalue 3 choix majeurs (monolithe modulaire, EDA, CQRS)
> sur portée, coût de changement, impact BNF, parties prenantes. Tableau Markdown.

**À toi de faire :** relire les chiffres et pouvoir dire d'où ils sortent.

## Étape 2 — Domaine hexagonal « Gestion des Consultations »
> Implémente le domaine consultations : entité Consultation, objets valeurs (CreneauHoraire, Motif,
> PatientId, PraticienId), règles métier (pas de chevauchement de créneaux pour un praticien,
> transitions d'état DEMANDEE → VALIDEE → TERMINEE | ANNULEE, annulation impossible < 2 h avant).
> Ports entrants (DemanderConsultation, ValiderConsultation), ports sortants (ConsultationRepository,
> EventPublisher, Notifier). Tests unitaires du domaine sans infra. Ajoute le schéma hexagonal en
> Mermaid dans docs/phase1.md.

## Étape 3 — Adaptateurs
> Adaptateurs : REST FastAPI (inbound), repository SQLAlchemy/Postgres, Notifier SMTP et SMS
> en fakes qui écrivent dans un journal en mémoire, EventPublisher in-memory. Tests d'intégration.

## Étape 4 — Phase 2 : EDA
> Modélise le flux de validation : ConsultationValidee publié → notifications envoie le SMS/mail,
> history met à jour la projection. Utilise un transactional outbox pour ne pas perdre d'événement.
> Ajoute l'adaptateur RabbitMQ derrière le port EventPublisher, sélectionnable par config.
> Écris docs/phase2.md : diagramme de séquence Mermaid async vs REST synchrone, et comparaison
> couplage temporel / résilience (que se passe-t-il si notifications est down dans chaque cas ?).

**Démo oral :** couper le conteneur notifications, valider une consultation, le relancer → le SMS part quand même.

## Étape 5 — Phase 2 : CQRS + justification monolithe modulaire
> Module history : projection dénormalisée HistoriqueConsultationPatient (lecture rapide), alimentée
> par les événements. Endpoint GET séparé. Dans docs/phase2.md : schéma CQRS, cohérence à terme
> (eventual consistency) et ses conséquences, puis la justification monolithe modulaire d'abord +
> analyse d'images en microservice/serverless (charge GPU, scaling indépendant, cycle de release).

## Étape 6 — Phase 3 : MCP + RAG
> Crée mcp_server/ avec le SDK mcp : outils en lecture seule get_dossier_patient et
> list_consultations, qui appellent l'API REST (pas la base directement). Données synthétiques.
> Dans docs/phase3.md : pipeline RAG (ingestion → chunking → embeddings → vector store → retrieval
> → génération avec citations), rôle de MCP pour découpler l'agent des API, et garde-fous
> (lecture seule, consentement, journal d'audit, humain dans la boucle pour tout pré-diagnostic).

## Étape 7 — Phase 3 : Zero-Trust, observabilité, FinOps
> Instrumente l'app avec OpenTelemetry (traces de bout en bout jusqu'aux consommateurs d'événements,
> métriques RED, logs corrélés par trace_id, sans données patient). Dans docs/phase3.md : architecture
> Zero-Trust (IdP OIDC, mTLS service-à-service, politiques dynamiques type OPA, chiffrement au repos
> et en transit, moindre privilège), FinOps (tagging, autoscaling, serverless pour l'analyse d'images,
> rétention des logs) et Green IT (choix de région, scale-to-zero, échantillonnage des traces).

**Démo oral :** une requête de validation visible dans Jaeger, de l'API jusqu'au consommateur.

## Étape 8 — Préparation de la soutenance
> Relis tout le repo et docs/. Liste les 15 questions les plus probables d'un jury sur ces choix
> d'architecture, avec les points faibles du projet. Ne rédige pas les réponses.

Réponds toi-même, puis compare avec Claude.
