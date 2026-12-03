# Phase 1 — Analyse des exigences & architecture

## 1. Besoins fonctionnels prioritaires (BF)

| # | Besoin | Pourquoi prioritaire |
|---|--------|----------------------|
| BF1 | **Gérer les consultations** : un patient demande une téléconsultation sur un créneau, le praticien la valide, le patient est notifié (email/SMS). | Cœur du métier : sans consultation, pas de télé-médecine. |
| BF2 | **Consulter le dossier / historique médical** du patient (praticien et patient). | Le praticien doit voir l'historique avant/pendant la consultation. |
| BF3 | **Collecter les mesures IoT** (cardio, glycémie) en temps réel et lever une alerte au-delà d'un seuil. | Différenciateur de la plateforme, enjeu vital (alerte). |

L'assistant IA de pré-diagnostic (Phase 3) s'appuie sur BF2 et BF3.

## 2. Besoins non fonctionnels (BNF / attributs de qualité)

| # | Attribut | Exigence mesurable |
|---|----------|--------------------|
| BNF1 | **Performance** | p95 < 300 ms sur les lectures d'historique sous charge nominale. |
| BNF2 | **Disponibilité** | 99,95 % / mois (≈ 22 min d'arrêt max) ; une panne du canal SMS ne bloque pas la validation. |
| BNF3 | **Sécurité / confidentialité** | Données chiffrées en transit (TLS 1.3) et au repos, accès authentifié et autorisé à chaque requête, aucune donnée de santé dans les logs. |
| BNF4 | **Scalabilité** | Passer de 1 000 à 1 000 000 d'utilisateurs actifs par mise à l'échelle horizontale, sans réécriture. |
| BNF5 | **Auditabilité / conformité** (RGPD, NIS2, HDS) | 100 % des accès au dossier médical tracés (qui, quoi, quand), hébergement certifié HDS, rétention définie. |

## 3. Scénario de qualité — performance sous charge

| Élément | Valeur |
|---------|--------|
| **Source** | Patients et praticiens connectés (pic du lundi matin, 9 h). |
| **Stimulus** | 10 000 requêtes/s de consultation d'historique et de demandes de consultation. |
| **Environnement** | Production, charge de pic, 1 000 000 d'utilisateurs actifs, un nœud applicatif en maintenance. |
| **Artefact** | API « Gestion des Consultations » + modèle de lecture (historique). |
| **Réponse** | Les requêtes sont traitées sans erreur ; la charge est répartie et de nouvelles instances démarrent automatiquement. |
| **Mesure** | p95 < 300 ms, p99 < 800 ms, taux d'erreur < 0,1 %, autoscaling effectif en < 2 min. |

D'où viennent les chiffres : 300 ms est le seuil où un utilisateur perçoit l'interface comme « fluide » ;
10 000 req/s ≈ 1 M d'utilisateurs actifs × ~1 % présents simultanément au pic × ~1 req/s chacun.

## 4. Grille d'arbitrage architectural

**Architecture vs design local.** Une décision d'*architecture* est structurante : elle touche plusieurs
modules ou équipes, impacte les BNF et coûte cher à changer (ex. : découpage en modules, style de
communication, modèle de données). Une décision de *design local* reste dans un module et se change
en une PR (ex. : nom d'une classe, choix d'un algorithme de tri, format d'un DTO interne).

| Choix majeur | Portée | Coût de changement | Impact sur les BNF | Parties prenantes |
|--------------|--------|--------------------|--------------------|-------------------|
| **Monolithe modulaire** (vs microservices dès le départ) | Globale : tout le système, déploiement, équipes. | Moyen : les frontières étanches (vérifiées par `import-linter`) permettent d'extraire un module en service plus tard. | + Performance (appels en mémoire), + simplicité d'exploitation ; − scalabilité fine limitée (tout scale ensemble). | Équipe dev, ops, direction (time-to-market, coût). |
| **Architecture événementielle (EDA)** pour la validation | Inter-modules : consultations → notifications, history. | Élevé : change le mode de communication et la gestion des erreurs. | + Disponibilité/résilience (un consommateur en panne ne bloque pas), + scalabilité ; − cohérence à terme, débogage plus difficile. | Dev, ops (bus à exploiter), praticiens/patients (délai de notification). |
| **CQRS** (écriture normalisée / lecture dénormalisée) | Modules consultations + history. | Moyen : la projection se reconstruit en rejouant les événements. | + Performance en lecture (BNF1), + scalabilité indépendante lecture/écriture ; − cohérence à terme, plus de stockage. | Dev, DBA, praticiens (historique rapide), DPO (deux copies de données à protéger). |

ADR correspondants : [docs/adr/](adr/).

## 5. Conception hexagonale — « Gestion des Consultations »

```mermaid
flowchart LR
    subgraph IN["Adaptateurs entrants"]
        REST["API REST FastAPI<br/>rest_api.py"]
        MCPA["Serveur MCP (agent IA)<br/>via l'API REST"]
    end

    subgraph HEX["Hexagone"]
        subgraph PIN["Ports entrants (cas d'usage)"]
            UC1["DemanderConsultation"]
            UC2["ValiderConsultation"]
        end
        subgraph DOM["Domaine métier"]
            E["Entité : Consultation<br/>(DEMANDEE → VALIDEE → TERMINEE | ANNULEE)"]
            VO["Objets valeurs : CreneauHoraire, Motif,<br/>PatientId, PraticienId"]
            R["Règles : pas de chevauchement de créneaux,<br/>transitions d'état, annulation ≥ 2 h avant"]
        end
        subgraph POUT["Ports sortants"]
            P1["ConsultationRepository"]
            P2["Outbox<br/>(même transaction que le repository)"]
            P3["Notifier"]
        end
    end

    subgraph OUT["Adaptateurs sortants"]
        DB[("Base de données<br/>SQLite / PostgreSQL")]
        BUS["Relais outbox<br/>(SQLite → RabbitMQ en prod)"]
        SMTP["Client SMTP (fake)"]
        SMS["Passerelle SMS (fake)"]
    end

    REST --> UC1 & UC2
    MCPA -.lecture.-> REST
    UC1 & UC2 --> DOM
    UC1 & UC2 --> P1
    P1 -. même transaction .- P2
    P1 --> DB
    P2 --> BUS
    BUS -.ConsultationValidee.-> P3
    P3 --> SMTP & SMS
```

| Élément | Où dans le code |
|---------|-----------------|
| Domaine (entités, objets valeurs, règles) | [consultations/domain/model.py](../src/smarthealth/consultations/domain/model.py) |
| Ports entrants (cas d'usage) | [consultations/application/use_cases.py](../src/smarthealth/consultations/application/use_cases.py) |
| Ports sortants | [consultations/application/ports.py](../src/smarthealth/consultations/application/ports.py), `Notifier` dans [notifications/service.py](../src/smarthealth/notifications/service.py) |
| Adaptateur REST | [consultations/adapters/inbound/rest_api.py](../src/smarthealth/consultations/adapters/inbound/rest_api.py) |
| Adaptateur BDD | [consultations/adapters/outbound/sqlite_repository.py](../src/smarthealth/consultations/adapters/outbound/sqlite_repository.py) |
| Adaptateurs SMTP/SMS | `FakeSmtpNotifier`, `FakeSmsNotifier` dans [notifications/service.py](../src/smarthealth/notifications/service.py) |

**Choix assumé :** le port `Notifier` est consommé par le module *notifications* (déclenché par
l'événement `ConsultationValidee`) plutôt qu'appelé directement par le cas d'usage. La validation
ne dépend donc pas de la disponibilité du SMS (BNF2).

**Règle de non-chevauchement et concurrence :** le domaine vérifie la règle sur l'agenda lu, mais
deux demandes simultanées peuvent lire le même agenda libre (*check-then-act*). La base porte donc
une garde au moment de l'écriture : triggers SQLite (implémentés), contrainte `EXCLUDE` sur
`tstzrange` en PostgreSQL ([ADR 0004](adr/0004-garde-chevauchement-concurrence.md)).

**Règle appliquée par l'outillage :** `lint-imports` échoue si `domain/` importe FastAPI, pydantic ou
une autre couche, ou si un module importe directement un autre module.
