"""Adaptateur sortant : modèle d'ÉCRITURE (normalisé, transactionnel).

SQLite pour rester simple à lancer ; PostgreSQL en production derrière le même port.
"""
import sqlite3
from datetime import datetime

from smarthealth.consultations.domain.model import (
    Consultation,
    CreneauHoraire,
    Motif,
    PatientId,
    PraticienId,
    Statut,
)


class SqliteConsultationRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS consultations (
                id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                praticien_id TEXT NOT NULL,
                debut TEXT NOT NULL,
                fin TEXT NOT NULL,
                motif TEXT NOT NULL,
                statut TEXT NOT NULL
            )"""
        )

    def save(self, c: Consultation) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO consultations VALUES (?, ?, ?, ?, ?, ?, ?)",
                (c.id, c.patient_id.value, c.praticien_id.value, c.creneau.debut.isoformat(),
                 c.creneau.fin.isoformat(), c.motif.texte, c.statut.value),
            )

    def get(self, consultation_id: str) -> Consultation | None:
        row = self.conn.execute(
            "SELECT * FROM consultations WHERE id = ?", (consultation_id,)
        ).fetchone()
        return self._to_entity(row) if row else None

    def list_by_praticien(self, praticien_id: PraticienId) -> list[Consultation]:
        rows = self.conn.execute(
            "SELECT * FROM consultations WHERE praticien_id = ?", (praticien_id.value,)
        ).fetchall()
        return [self._to_entity(r) for r in rows]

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
