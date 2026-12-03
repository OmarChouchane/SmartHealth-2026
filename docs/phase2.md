# Phase 2 — Distribution, découplage & CQRS

## 1. Monolithe modulaire d'abord, microservice pour l'analyse d'images

**Pourquoi démarrer en monolithe modulaire :**
- **Équipe et domaine encore jeunes** : les frontières métier vont bouger ; les déplacer dans un
  monolithe coûte une PR, entre microservices cela coûte une migration d'API et de données.
- **Coût d'exploitation faible** : un seul déploiement, une seule base, pas de réseau entre modules,
  pas de transactions distribuées. Le monitoring et la sécurité sont plus simples (moins de surface d'attaque, NIS2).
- **Performance** : appels en mémoire au lieu d'appels réseau (BNF1).
- **Suffisant pour monter en charge** : un monolithe sans état se réplique horizontalement derrière
  un load balancer ; 1 M d'utilisateurs ne nécessite pas des microservices en soi.

**Pourquoi « modulaire » et « étanche » :** chaque module (`consultations`, `notifications`,
`history`) a ses propres tables et ne communique que par événements ou par API publique. C'est vérifié
par `import-linter` (contrat d'indépendance). Un module peut donc être extrait en service le jour où
c'est justifié, sans réécriture.

**Pourquoi isoler l'analyse d'images médicales** (microservice dédié ou fonction serverless) :

| Critère | Analyse d'images | Reste de la plateforme |
|---------|------------------|------------------------|
| Ressources | GPU, beaucoup de mémoire, traitements de plusieurs secondes | CPU, requêtes courtes |
| Charge | Par pics (lots d'examens) | Continue, suit les heures de consultation |
| Mise à l'échelle | Indépendante, scale-to-zero possible | Horizontale classique |
| Cycle de release | Versions de modèles IA, validation clinique séparée | Releases fonctionnelles fréquentes |
| Panne | Ne doit pas faire tomber les consultations | — |

→ Un service séparé, appelé de façon **asynchrone** (événement `ImageDeposee` → résultat
`AnalyseTerminee`), sur des nœuds GPU qui scalent à zéro hors charge (FinOps/Green IT).

## 2. Architecture événementielle (EDA) — validation de consultation

Flux : le praticien valide → `consultations` enregistre et publie `ConsultationValidee` →
`notifications` envoie email + SMS, `history` met à jour la projection de lecture.

### Version asynchrone (bus d'événements)

```mermaid
sequenceDiagram
    actor Praticien
    participant API as consultations (API)
    participant DB as Base écriture
    participant Bus as Bus d'événements
    participant Notif as notifications
    participant Hist as history (projection)

    Praticien->>API: POST /consultations/{id}/validation
    API->>DB: statut = VALIDEE (+ outbox)
    API->>Bus: publish(ConsultationValidee)
    API-->>Praticien: 200 VALIDEE (n'attend personne)
    par Consommateurs indépendants
        Bus-)Notif: ConsultationValidee
        Notif-)Notif: email + SMS
    and
        Bus-)Hist: ConsultationValidee
        Hist-)Hist: UPDATE historique_patient
    end
    Note over Bus,Notif: Si notifications est down,<br/>l'événement attend et est rejoué.
```

### Version synchrone (REST/gRPC) — pour comparaison

```mermaid
sequenceDiagram
    actor Praticien
    participant API as consultations
    participant Notif as notifications
    participant Hist as history

    Praticien->>API: POST /consultations/{id}/validation
    API->>Notif: POST /notifications (attente)
    Notif-->>API: 200 (ou timeout / 503)
    API->>Hist: POST /historique (attente)
    Hist-->>API: 200
    API-->>Praticien: 200 (latence = somme des appels)
```

### Comparaison

| Critère | Synchrone (REST/gRPC) | Asynchrone (EDA) |
|---------|-----------------------|------------------|
| **Couplage temporel** | Fort : tous les services doivent être disponibles *en même temps*. | Faible : l'émetteur ne dépend que du bus. |
| **Si notifications est down** | La validation échoue ou attend un timeout ; il faut un retry côté appelant. | La validation réussit ; le SMS part au redémarrage (événement rejoué). |
| **Latence perçue** | Somme des latences de la chaîne. | Seulement l'écriture locale + publication. |
| **Disponibilité globale** | Produit des disponibilités (99,9 % × 99,9 % × 99,9 % ≈ 99,7 %). | Celle du service appelé + du bus. |
| **Cohérence** | Immédiate. | À terme (quelques ms à quelques s). |
| **Ajouter un consommateur** (ex. facturation) | Modifier l'appelant. | S'abonner à l'événement, émetteur inchangé. |
| **Débogage** | Simple (une pile d'appels). | Plus dur → traces distribuées (OpenTelemetry, Phase 3). |

**Ne pas perdre d'événement (transactional outbox) :** en production, l'événement est écrit dans
une table `outbox` *dans la même transaction* que le changement de statut, puis un relais le publie
sur RabbitMQ. Sans cela, un crash entre le `COMMIT` et le `publish` perd l'événement.
Les consommateurs sont **idempotents** (l'`UPDATE` de la projection peut être rejoué sans effet de bord).

**Ce qui est implémenté :** bus in-memory ([shared/event_bus.py](../src/smarthealth/shared/event_bus.py))
derrière le port `EventPublisher`. Un abonné en échec ne bloque ni l'émetteur ni les autres ; son
événement est mis en attente puis rejoué. Démo : `POST /demo/sms/panne/true`, valider une
consultation (200), `POST /demo/sms/panne/false` → le SMS part. Test :
`test_resilience_eda_sms_en_panne_puis_rejoue`. RabbitMQ et l'outbox se branchent derrière le même
port sans toucher au domaine.

## 3. CQRS — séparation écriture / lecture

```mermaid
flowchart LR
    C["Commandes<br/>POST /consultations<br/>POST /consultations/{id}/validation"] --> UC["Cas d'usage + Domaine<br/>(règles, invariants)"]
    UC --> W[("Modèle d'ÉCRITURE<br/>table consultations<br/>normalisée, transactionnelle")]
    UC -- "ConsultationDemandee<br/>ConsultationValidee" --> BUS["Bus d'événements"]
    BUS --> P["Projecteur<br/>history/projection.py"]
    P --> R[("Modèle de LECTURE<br/>historique_patient<br/>dénormalisé, indexé par patient")]
    Q["Requêtes<br/>GET /patients/{id}/historique"] --> R
```

| | Modèle d'écriture | Modèle de lecture |
|---|---|---|
| Optimisé pour | Intégrité métier, transactions, invariants (pas de chevauchement) | Recherche rapide d'historique, aucune jointure |
| Structure | Normalisée (en production : patients, praticiens, consultations liés par clés) | Une ligne = tout ce qu'on affiche, index `(patient_id, debut)` |
| Mise à l'échelle | Base primaire unique | Répliques / cache / moteur de recherche, scale indépendamment |
| Code | [sqlite_repository.py](../src/smarthealth/consultations/adapters/outbound/sqlite_repository.py) | [projection.py](../src/smarthealth/history/projection.py) |

Dans le code, ce sont deux bases SQLite distinctes (`smarthealth_write.db` / `smarthealth_read.db`).

**Cohérence à terme et conséquences :**
- Juste après une validation, l'historique peut encore afficher « DEMANDEE » pendant un court instant.
  Acceptable pour un historique ; **pas** acceptable pour la règle de non-chevauchement → elle est
  vérifiée sur le modèle d'écriture, jamais sur la projection.
- L'UI peut renvoyer le résultat de la commande directement (« read your own writes »).
- La projection est jetable : en cas de bug, on la supprime et on rejoue les événements.
- Deux copies de données de santé → chiffrement et contrôle d'accès sur les deux (RGPD/HDS),
  et le droit à l'effacement doit se propager à la projection.
