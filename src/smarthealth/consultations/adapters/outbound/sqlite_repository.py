"""Adaptateur sortant : modèle d'ÉCRITURE (normalisé, transactionnel) + outbox.

- Une connexion par opération et `BEGIN IMMEDIATE` : chaque écriture prend le verrou
  d'écriture SQLite dès le début, deux écritures ne s'entrelacent jamais.
- La consultation et ses événements (outbox) sont écrits dans la MÊME transaction.
- Garde anti-chevauchement côté base (triggers) : le domaine vérifie la règle sur une
  lecture de l'agenda, mais deux requêtes concurrentes peuvent lire le même agenda libre
  (check-then-act). Le trigger rejette la seconde écriture de façon atomique.
  PostgreSQL : contrainte EXCLUDE sur tstzrange (docs/adr/0004).
"""
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import datetime

from smarthealth.consultations.domain.model import (
    Consultation,
    CreneauHoraire,
    DomainError,
    Motif,
    PatientId,
    PraticienId,
    Statut,
)
from smarthealth.shared.outbox import enqueue, ensure_tables

_CHEVAUCHEMENT = """
    SELECT RAISE(ABORT, 'CRENEAU_OCCUPE')
    WHERE EXISTS (
        SELECT 1 FROM consultations c
        WHERE c.praticien_id = NEW.praticien_id
          AND c.id <> NEW.id
          AND c.statut <> 'ANNULEE'
          AND c.debut < NEW.fin AND NEW.debut < c.fin
    );
"""

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS consultations (
    id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    praticien_id TEXT NOT NULL,
    debut TEXT NOT NULL,
    fin TEXT NOT NULL,
    motif TEXT NOT NULL,
    statut TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_consult_praticien ON consultations (praticien_id, debut);
CREATE TRIGGER IF NOT EXISTS pas_de_chevauchement_insert
BEFORE INSERT ON consultations WHEN NEW.statut <> 'ANNULEE'
BEGIN {_CHEVAUCHEMENT} END;
CREATE TRIGGER IF NOT EXISTS pas_de_chevauchement_update
BEFORE UPDATE ON consultations WHEN NEW.statut <> 'ANNULEE'
BEGIN {_CHEVAUCHEMENT} END;
"""


class SqliteConsultationRepository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        with self._transaction() as conn:
            for stmt in _split(SCHEMA):
                conn.execute(stmt)
            ensure_tables(conn)

    def save(self, c: Consultation, events: Sequence[object] = ()) -> None:
        try:
            with self._transaction() as conn:
                conn.execute(
                    """INSERT INTO consultations VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET statut = excluded.statut""",
                    (c.id, c.patient_id.value, c.praticien_id.value, c.creneau.debut.isoformat(),
                     c.creneau.fin.isoformat(), c.motif.texte, c.statut.value),
                )
                for event in events:
                    enqueue(conn, event)
        except sqlite3.IntegrityError as e:
            if "CRENEAU_OCCUPE" in str(e):
                raise DomainError("Créneau déjà occupé pour ce praticien") from e
            raise

    def get(self, consultation_id: str) -> Consultation | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM consultations WHERE id = ?", (consultation_id,)
            ).fetchone()
        return self._to_entity(row) if row else None

    def list_by_praticien(self, praticien_id: PraticienId) -> list[Consultation]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM consultations WHERE praticien_id = ?", (praticien_id.value,)
            ).fetchall()
        return [self._to_entity(r) for r in rows]

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=5, isolation_level=None)

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    @staticmethod
    def _to_entity(row: tuple) -> Consultation:
        id_, patient, praticien, debut, fin, motif, statut = row
        return Consultation(
            PatientId(patient),
            PraticienId(praticien),
            CreneauHoraire(datetime.fromisoformat(debut), datetime.fromisoformat(fin)),
            Motif(motif),
            Statut(statut),
            id_,
        )


def _split(script: str) -> list[str]:
    """Découpe le schéma en instructions (les triggers contiennent des ';' internes)."""
    stmts, courant = [], []
    for ligne in script.strip().splitlines():
        courant.append(ligne)
        texte = "\n".join(courant)
        if sqlite3.complete_statement(texte):
            stmts.append(texte)
            courant = []
    return stmts
