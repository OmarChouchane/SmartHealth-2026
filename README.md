# SmartHealth 2026 — Projet Architecture Logicielle

Plateforme de télé-médecine (conception) avec un sous-système implémenté :
**Gestion des Consultations** en architecture hexagonale, dans un monolithe modulaire, avec
EDA (bus d'événements), CQRS (historique en lecture) et un serveur MCP.

## Livrables

| Phase | Document |
|-------|----------|
| 1. Exigences, scénario de qualité, grille d'arbitrage, schéma hexagonal | [docs/phase1.md](docs/phase1.md) |
| 2. Monolithe modulaire, EDA (async vs sync), CQRS | [docs/phase2.md](docs/phase2.md) |
| 3. RAG + MCP, Zero-Trust, observabilité, FinOps/Green IT | [docs/phase3.md](docs/phase3.md) |
| Décisions d'architecture | [docs/adr/](docs/adr/) |

## Lancer

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac : source .venv/bin/activate)
pip install -e ".[dev,mcp]"

pytest                          # 14 tests : domaine (sans infra) + intégration API
lint-imports                    # règles d'architecture (hexagone + modules étanches)
uvicorn smarthealth.main:create_app --factory --reload   # http://127.0.0.1:8000/docs
python mcp_server/server.py     # serveur MCP (stdio), l'API doit tourner
```

## Démo (depuis http://127.0.0.1:8000/docs)

1. `POST /consultations` → créer une consultation (patient `P-001`, praticien `DR-01`).
2. Recréer le même créneau pour le même praticien → **409** (règle de non-chevauchement).
3. `POST /demo/sms/panne/true` → la passerelle SMS tombe.
4. `POST /consultations/{id}/validation` → **200** malgré la panne (découplage EDA).
5. `GET /demo/notifications` → email envoyé, SMS `en_attente: 1`.
6. `POST /demo/sms/panne/false` → le SMS est rejoué et part.
7. `GET /patients/P-001/historique` → modèle de lecture CQRS à jour.

Démo de l'architecture appliquée par l'outillage : ajouter `import fastapi` dans
`src/smarthealth/consultations/domain/model.py` → `lint-imports` échoue.

## Structure

```
src/smarthealth/
  consultations/domain/        entité, objets valeurs, règles métier (pur Python)
  consultations/application/   cas d'usage (ports entrants) + ports sortants
  consultations/adapters/      REST (entrant), SQLite (sortant)
  notifications/               consommateur d'événements, port Notifier + fakes SMTP/SMS
  history/                     projection de lecture CQRS
  shared/                      contrats d'événements + bus in-memory
  main.py                      composition (câblage)
mcp_server/server.py           outil MCP get_dossier_patient (lecture seule, via l'API)
```

Simplifications volontaires : SQLite au lieu de PostgreSQL, bus in-memory au lieu de RabbitMQ
(mêmes ports, remplaçables sans toucher au domaine). Données 100 % synthétiques.
