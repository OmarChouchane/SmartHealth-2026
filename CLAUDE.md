# SmartHealth 2026 — Projet Architecture Logicielle (INSAT)

## Contexte
Projet académique du module « Architectures Modernes ». Plateforme de télé-médecine :
patients, praticiens, capteurs IoT (cardio, glycémie), assistant IA de pré-diagnostic.
Montée en charge visée : 1 000 → 1 000 000 utilisateurs actifs. Contraintes : RGPD, NIS2, HDS.
Le livrable est évalué à l'oral : l'étudiant doit pouvoir expliquer chaque décision.
Toujours justifier un choix en une ligne (quel BNF il sert, quel compromis il accepte).

## Périmètre implémenté (le reste est en conception, dans /docs)
- Sous-système « Gestion des Consultations » en architecture hexagonale.
- Monolithe modulaire : modules `consultations`, `notifications`, `history` (lecture CQRS).
- Flux de validation de consultation via un bus d'événements (EDA).
- CQRS : écriture PostgreSQL normalisée, lecture = table/projection dénormalisée.
- Serveur MCP minimal exposant la lecture du dossier médical (données synthétiques).
- OpenTelemetry, Zero-Trust, RAG, FinOps : en conception dans docs/phase3.md.
L'analyse d'images médicales, le RAG complet, l'IAM Zero-Trust et le FinOps restent
en conception (schémas + justification), sauf demande explicite.

## Stack (version simple, sans Docker)
- Python 3.11+, FastAPI, sqlite3 (stdlib), pytest.
- `import-linter` pour imposer les règles de dépendance (hexagonal + frontières de modules).
- Transactional outbox SQLite + relais en processus (`shared/outbox.py`) ; RabbitMQ en conception seulement.
- Handlers d'événements idempotents (clé `event_id`) : la livraison est « au moins une fois ».
- Non-chevauchement garanti côté base (triggers SQLite, `BEGIN IMMEDIATE`) ; PostgreSQL : ADR 0004.
- SDK Python officiel `mcp` (v2, `MCPServer`) pour le serveur MCP.
- PostgreSQL, RabbitMQ, OpenTelemetry : décrits dans /docs, non implémentés.
- Diagrammes en Mermaid dans les fichiers Markdown de /docs (versionnés, rendus par GitHub).

## Structure
```
src/smarthealth/
  consultations/
    domain/        # entités, objets valeurs, règles métier — AUCUN import framework/infra
    application/   # cas d'usage + ports (entrants = interfaces de use cases, sortants = repo, bus, notifier)
    adapters/
      inbound/     # API REST FastAPI
      outbound/    # Postgres, bus d'événements, SMTP/SMS (fakes)
  notifications/ history/   # modules consommateurs d'événements
  shared/          # kernel minimal : types d'événements, ids. Rien de métier.
mcp_server/
docs/              # phase1.md, phase2.md, phase3.md, adr/
tests/
```

## Règles non négociables
1. `domain/` n'importe jamais `application/`, `adapters/`, FastAPI, SQLAlchemy. Vérifié par import-linter.
2. Un module ne touche jamais aux tables ni aux classes internes d'un autre module :
   uniquement son API publique ou ses événements.
3. Données 100 % synthétiques. Aucune donnée de santé réelle, aucun secret dans le repo
   (`.env.example` seulement), aucune donnée patient dans les logs.
4. Chaque décision structurante → un ADR court dans `docs/adr/` (contexte, décision, conséquences).
5. Tests : règles métier du domaine testées sans base ni réseau ; adaptateurs testés par tests d'intégration.
6. Pas de sur-ingénierie : si une brique n'est pas exigée par l'énoncé, la proposer avant de la coder.

## Commandes
- `pip install -e ".[dev,mcp]"` : installation
- `pytest` : tests
- `lint-imports` : règles d'architecture
- `uvicorn smarthealth.main:create_app --factory --reload` : lancer l'API
