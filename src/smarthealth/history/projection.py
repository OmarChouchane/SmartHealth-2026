"""Module history : modèle de LECTURE CQRS (table dénormalisée, une ligne = tout ce qu'on affiche).

Alimenté uniquement par les événements : ne lit jamais les tables du module consultations.
Cohérence à terme : la projection peut avoir un léger retard sur l'écriture.
Idempotente : rejouer un événement ne change pas le résultat (INSERT OR IGNORE, UPDATE
vers un état fixe). L'ordre par abonné est garanti par le relais de l'outbox.
"""
import sqlite3

from smarthealth.shared.events import ConsultationDemandee, ConsultationValidee


class HistoriqueProjection:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS historique_patient (
                consultation_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                praticien_id TEXT NOT NULL,
                debut TEXT NOT NULL,
                fin TEXT NOT NULL,
                motif TEXT NOT NULL,
                statut TEXT NOT NULL
            )"""
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_hist_patient ON historique_patient (patient_id, debut)"
        )

    # --- côté événements (mise à jour de la projection) ---
    def on_demandee(self, e: ConsultationDemandee) -> None:
        # OR IGNORE (et non OR REPLACE) : une relivraison ne doit pas ramener une
        # consultation déjà VALIDEE à DEMANDEE.
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO historique_patient VALUES (?, ?, ?, ?, ?, ?, 'DEMANDEE')",
                (e.consultation_id, e.patient_id, e.praticien_id,
                 e.debut.isoformat(), e.fin.isoformat(), e.motif),
            )

    def on_validee(self, e: ConsultationValidee) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE historique_patient SET statut = 'VALIDEE' WHERE consultation_id = ?",
                (e.consultation_id,),
            )

    # --- côté requêtes (lecture rapide, aucune jointure) ---
    def historique(self, patient_id: str) -> list[dict]:
        cur = self.conn.execute(
            "SELECT * FROM historique_patient WHERE patient_id = ? ORDER BY debut DESC",
            (patient_id,),
        )
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
