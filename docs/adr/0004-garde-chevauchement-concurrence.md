# ADR 0004 — Garde de non-chevauchement côté base (concurrence)

**Contexte :** le domaine refuse un créneau qui chevauche l'agenda du praticien, mais l'agenda est lu *avant* l'écriture. Deux demandes simultanées lisent le même agenda libre, passent toutes deux la règle et s'insèrent (course *check-then-act*). Mesuré sans garde : 8 demandes concurrentes sur le même créneau → 8 acceptées.

**Décision :** la base est la dernière ligne de défense, au moment de l'écriture ; le contrôle du domaine reste pour un message d'erreur clair sans aller-retour.

- **SQLite (implémenté)** : triggers `BEFORE INSERT` / `BEFORE UPDATE` qui font `RAISE(ABORT)` s'il existe une consultation non annulée du même praticien dont l'intervalle chevauche `[debut, fin)`. Chaque écriture ouvre sa propre connexion en `BEGIN IMMEDIATE` (verrou d'écriture dès le début). Le repository traduit l'erreur en `DomainError` → HTTP 409, et la transaction (consultation + outbox) est annulée.
- **PostgreSQL (cible production)** : contrainte d'exclusion déclarative, sûre en concurrence sans verrou applicatif :

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;  -- égalité sur praticien_id dans un index GiST

ALTER TABLE consultations
  ADD COLUMN creneau tstzrange
    GENERATED ALWAYS AS (tstzrange(debut, fin, '[)')) STORED,
  ADD CONSTRAINT pas_de_chevauchement
    EXCLUDE USING gist (praticien_id WITH =, creneau WITH &&)
    WHERE (statut <> 'ANNULEE');
```

`'[)'` : borne de fin exclue, donc 9h00–9h30 et 9h30–10h00 sont compatibles (comme `CreneauHoraire.chevauche`). Une violation lève `exclusion_violation` (SQLSTATE `23P01`), traduite en `DomainError` par l'adaptateur.

**Conséquences :** + l'invariant tient quel que soit le nombre d'instances de l'API ou de chemins d'écriture ; − la règle existe à deux endroits (domaine et base), à garder alignés (tests : `test_garde_base_rejette_un_agenda_perime`, `test_demandes_concurrentes_un_seul_gagnant`). Les dates doivent être stockées dans un format comparable : `timestamptz` en PostgreSQL ; en SQLite, chaînes ISO 8601 d'un même format.
