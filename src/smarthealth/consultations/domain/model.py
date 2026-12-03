"""Domaine « Gestion des Consultations » : aucune dépendance framework ni infra."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

DELAI_MIN_ANNULATION = timedelta(hours=2)


class DomainError(Exception):
    """Violation d'une règle métier."""


# --- Objets valeurs (immuables, égalité par valeur) ---

@dataclass(frozen=True)
class PatientId:
    value: str


@dataclass(frozen=True)
class PraticienId:
    value: str


@dataclass(frozen=True)
class Motif:
    texte: str

    def __post_init__(self) -> None:
        if not self.texte.strip():
            raise DomainError("Le motif est obligatoire")
        if len(self.texte) > 500:
            raise DomainError("Motif trop long (500 caractères max)")


@dataclass(frozen=True)
class CreneauHoraire:
    debut: datetime
    fin: datetime

    def __post_init__(self) -> None:
        if self.fin <= self.debut:
            raise DomainError("La fin du créneau doit être après le début")

    def chevauche(self, autre: CreneauHoraire) -> bool:
        return self.debut < autre.fin and autre.debut < self.fin


class Statut(str, Enum):
    DEMANDEE = "DEMANDEE"
    VALIDEE = "VALIDEE"
    TERMINEE = "TERMINEE"
    ANNULEE = "ANNULEE"


# --- Entité (identité stable, cycle de vie) ---

@dataclass
class Consultation:
    patient_id: PatientId
    praticien_id: PraticienId
    creneau: CreneauHoraire
    motif: Motif
    statut: Statut = Statut.DEMANDEE
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def demander(
        cls,
        patient_id: PatientId,
        praticien_id: PraticienId,
        creneau: CreneauHoraire,
        motif: Motif,
        agenda_praticien: list[Consultation],
    ) -> Consultation:
        """Règle : un praticien ne peut pas avoir deux consultations qui se chevauchent."""
        for c in agenda_praticien:
            if c.statut != Statut.ANNULEE and c.creneau.chevauche(creneau):
                raise DomainError("Créneau déjà occupé pour ce praticien")
        return cls(patient_id, praticien_id, creneau, motif)

    def valider(self) -> None:
        self._exiger(Statut.DEMANDEE, "valider")
        self.statut = Statut.VALIDEE

    def terminer(self) -> None:
        self._exiger(Statut.VALIDEE, "terminer")
        self.statut = Statut.TERMINEE

    def annuler(self, maintenant: datetime) -> None:
        if self.statut not in (Statut.DEMANDEE, Statut.VALIDEE):
            raise DomainError(f"Impossible d'annuler une consultation {self.statut.value}")
        if self.creneau.debut - maintenant < DELAI_MIN_ANNULATION:
            raise DomainError("Annulation impossible moins de 2 h avant le début")
        self.statut = Statut.ANNULEE

    def _exiger(self, attendu: Statut, action: str) -> None:
        if self.statut != attendu:
            raise DomainError(f"Impossible de {action} une consultation {self.statut.value}")
