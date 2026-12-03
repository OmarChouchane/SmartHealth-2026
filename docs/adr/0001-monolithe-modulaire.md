# ADR 0001 — Monolithe modulaire

**Contexte :** domaine jeune, petite équipe, montée en charge attendue de 1 000 à 1 M d'utilisateurs, conformité HDS/NIS2.
**Décision :** un monolithe modulaire (`consultations`, `notifications`, `history`) avec des frontières étanches vérifiées par `import-linter`. L'analyse d'images sera un service séparé (GPU, serverless).
**Conséquences :** + simplicité, performance, coût d'exploitation ; − tout le monolithe scale ensemble. Un module peut être extrait plus tard sans réécriture.
