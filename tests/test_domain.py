"""Règles métier testées sans base, sans réseau, sans framework."""
from datetime import datetime, timedelta

import pytest

from smarthealth.consultations.domain.model import (
    Consultation,
    CreneauHoraire,
    DomainError,
    Motif,
    PatientId,
    PraticienId,
    Statut,
)

T0 = datetime(2026, 12, 10, 9, 0)


def creneau(debut: datetime, minutes: int = 30) -> CreneauHoraire:
    return CreneauHoraire(debut, debut + timedelta(minutes=minutes))


def nouvelle(debut: datetime = T0, agenda: list | None = None) -> Consultation:
    return Consultation.demander(
        PatientId("P-001"), PraticienId("DR-01"), creneau(debut), Motif("Douleur thoracique"), agenda or []
    )


def test_creneau_invalide():
    with pytest.raises(DomainError):
        CreneauHoraire(T0, T0)


def test_motif_obligatoire():
    with pytest.raises(DomainError):
        Motif("  ")


def test_chevauchement_refuse():
    existante = nouvelle(T0)
    with pytest.raises(DomainError, match="occupé"):
        nouvelle(T0 + timedelta(minutes=15), agenda=[existante])


def test_creneau_adjacent_accepte():
    existante = nouvelle(T0)
    assert nouvelle(T0 + timedelta(minutes=30), agenda=[existante]).statut == Statut.DEMANDEE


def test_creneau_libere_par_annulation():
    existante = nouvelle(T0)
    existante.annuler(maintenant=T0 - timedelta(days=1))
    assert nouvelle(T0, agenda=[existante]).statut == Statut.DEMANDEE


def test_cycle_de_vie_nominal():
    c = nouvelle()
    c.valider()
    c.terminer()
    assert c.statut == Statut.TERMINEE


def test_transition_interdite():
    c = nouvelle()
    with pytest.raises(DomainError):
        c.terminer()  # DEMANDEE -> TERMINEE interdit


def test_annulation_moins_de_2h_refusee():
    c = nouvelle()
    with pytest.raises(DomainError, match="2 h"):
        c.annuler(maintenant=T0 - timedelta(hours=1))


def test_annulation_plus_de_2h_acceptee():
    c = nouvelle()
    c.annuler(maintenant=T0 - timedelta(hours=3))
    assert c.statut == Statut.ANNULEE
