# Phase 3 — IA agentique (RAG + MCP), Zero-Trust, observabilité & FinOps

## 1. Architecture AI-Ready : pipeline RAG de l'assistant de pré-diagnostic

Le LLM ne « connaît » pas les règles médicales de SmartHealth ni le dossier du patient. Le RAG
lui fournit, à chaque question, les passages pertinents d'une base de connaissances validée, et
l'oblige à citer ses sources.

```mermaid
flowchart LR
    subgraph ING["Ingestion (hors ligne)"]
        S["Sources validées<br/>protocoles, guides HAS,<br/>règles médicales internes"] --> CH["Découpage<br/>(chunks ~500 tokens,<br/>recouvrement)"]
        CH --> EMB["Embeddings"]
        EMB --> VS[("Base vectorielle<br/>(pgvector, hébergée HDS)")]
    end
    subgraph Q["Requête (en ligne)"]
        U["Praticien : question"] --> AG["Agent IA"]
        AG -- "outil MCP<br/>get_dossier_patient" --> MCP["Serveur MCP"]
        MCP --> API["API REST SmartHealth<br/>(lecture seule)"]
        AG --> RET["Recherche des k chunks<br/>les plus proches"]
        RET --> VS
        AG --> LLM["LLM : génération<br/>avec citations"]
        LLM --> H["Proposition de pré-diagnostic<br/>→ validée par le praticien"]
    end
```

Étapes : **ingestion** → **chunking** → **embeddings** → **base vectorielle** → **retrieval**
(similarité + filtre par spécialité) → **génération** avec citations obligatoires des sources.

**Garde-fous :**
- **Humain dans la boucle** : l'IA *propose* un pré-diagnostic, seul le praticien décide.
- **Lecture seule** : l'agent n'a aucun outil d'écriture.
- **Consentement** du patient avant toute analyse IA de son dossier (RGPD).
- **Journal d'audit** de chaque appel d'outil (qui, quel outil, quand) sans contenu médical.
- **Minimisation** : données pseudonymisées envoyées au LLM, LLM hébergé en zone HDS ou sans rétention.
- Réponse « je ne sais pas » si aucune source pertinente n'est retrouvée.

## 2. Rôle du protocole MCP (Model Context Protocol)

MCP est un protocole standard entre un agent IA (client) et des fournisseurs d'outils/données
(serveurs). Sans MCP, chaque agent code son intégration à chaque API (couplage N × M). Avec MCP,
SmartHealth expose **un** serveur, utilisable par n'importe quel agent ou LLM compatible.

| Sans MCP | Avec MCP |
|----------|----------|
| L'agent connaît les URLs, formats et l'authentification de chaque API. | L'agent découvre les outils (`list_tools`) et leur schéma. |
| Changer de LLM/framework = réécrire les intégrations. | Changer de LLM = aucun changement côté SmartHealth. |
| Les API évoluent → les agents cassent. | Le serveur MCP absorbe les changements d'API (anti-corruption). |

**Implémenté :** [mcp_server/server.py](../mcp_server/server.py) expose l'outil `get_dossier_patient`
(annoté `read_only_hint`). Il appelle l'**API REST** et non la base : l'agent passe par les mêmes
contrôles d'accès que tout autre client et ne contourne jamais les frontières des modules.

## 3. Sécurité Zero-Trust (« Never Trust, Always Verify »)

Principe : aucune confiance implicite liée au réseau. Chaque requête, même interne, est
authentifiée, autorisée et chiffrée.

```mermaid
flowchart LR
    U["Patient / Praticien / Agent IA"] -- "OIDC + MFA<br/>(jeton court)" --> IDP["IdP (Keycloak / Entra ID)"]
    U -- "HTTPS TLS 1.3 + JWT" --> GW["API Gateway<br/>(WAF, rate limiting)"]
    GW --> PDP["Moteur de politiques (OPA)<br/>rôle + relation de soin + contexte"]
    GW -- "mTLS" --> APP["Monolithe modulaire"]
    APP -- "mTLS" --> IMG["Service analyse d'images"]
    APP --> DB[("Bases chiffrées au repos<br/>clés dans KMS/HSM")]
    APP --> AUD[("Journal d'audit<br/>immuable")]
```

| Pilier | Mise en œuvre |
|--------|---------------|
| **Identité (IAM)** | IdP OIDC central, MFA pour les praticiens, jetons courts (5–15 min). Identités de service (SPIFFE/certificats) pour les appels service-à-service. |
| **Moindre privilège** | RBAC + ABAC : un praticien ne lit que les dossiers de *ses* patients ; l'agent IA ne voit que les dossiers des patients ayant consenti, en lecture seule. |
| **Politiques dynamiques** | OPA évalue à chaque requête : rôle, relation de soin, consentement, heure, appareil, niveau de risque (ex. accès hors d'habitude → MFA renforcée ou refus). |
| **Chiffrement bout-en-bout** | TLS 1.3 côté client, mTLS entre services, chiffrement au repos (AES-256) avec clés gérées par KMS/HSM et rotation. |
| **Surveillance continue** | Chaque accès au dossier est journalisé (NIS2, HDS) ; détection d'anomalies sur ces journaux. |
| **Micro-segmentation** | Les bases ne sont accessibles que depuis leur module, pas de réseau « plat ». |

## 4. Observabilité (OpenTelemetry)

| Pilier | Ce qu'on collecte | Usage |
|--------|-------------------|-------|
| **Traces** | Une trace par requête, propagée de l'API jusqu'aux consommateurs d'événements (`traceparent` dans les en-têtes des messages). | Voir où passe le temps (p95 du scénario de qualité), suivre une validation jusqu'à l'envoi du SMS. |
| **Métriques** | RED : *Rate*, *Errors*, *Duration* par endpoint ; profondeur des files ; événements en attente. | Alertes SLO (p95 > 300 ms, erreurs > 0,1 %), déclencheur d'autoscaling. |
| **Logs** | Logs structurés JSON corrélés par `trace_id`, **sans donnée de santé** (identifiants techniques uniquement). | Diagnostic d'un incident à partir d'une trace. |

Chaîne : SDK OpenTelemetry dans l'app → OTel Collector (filtrage, échantillonnage, suppression des
attributs sensibles) → Jaeger/Tempo (traces), Prometheus (métriques), Loki (logs).

*Dans le code actuel :* le bus journalise les échecs avec le seul type d'événement, et le serveur MCP
journalise chaque appel d'outil sans contenu médical. L'instrumentation OTel complète reste en conception.

## 5. FinOps & Green IT

| Levier | Action | Gain |
|--------|--------|------|
| **Visibilité des coûts** | Tag obligatoire `module`, `env`, `equipe` sur chaque ressource ; tableau de coût par module et par consultation. | Savoir qui dépense quoi (showback). |
| **Dimensionnement** | Autoscaling horizontal sur les métriques RED ; right-sizing mensuel. | Payer la charge réelle, pas le pic. |
| **Serverless / scale-to-zero** | Analyse d'images sur GPU en serverless ou pool qui scale à zéro la nuit. | Le GPU est le poste le plus cher : zéro coût hors usage. |
| **Engagements** | Instances réservées pour la base de charge stable, spot pour les traitements par lots. | −30 à −60 % sur ces postes. |
| **Rétention** | Logs chauds 7–30 j, archivage froid ensuite selon les obligations HDS. | Moins de stockage. |
| **Échantillonnage des traces** | 100 % des erreurs, ~10 % du trafic nominal. | Moins de données stockées et transférées. |
| **Région** | Région cloud HDS à faible intensité carbone (ex. France, électricité bas carbone). | Empreinte carbone réduite, conformité. |
| **Architecture sobre** | Monolithe modulaire (moins de réseau et de duplication), CQRS pour éviter des requêtes lourdes répétées, cache. | Moins de CPU par requête. |
