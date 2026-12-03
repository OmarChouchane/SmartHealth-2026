"""Kernel partagé : contrats d'événements entre modules. Rien de métier ici.

Chaque événement porte un `event_id` unique : c'est la clé d'idempotence des consommateurs
(une livraison « au moins une fois » peut livrer deux fois le même événement).
"""
import json
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime


def _nouvel_id() -> str:
    return str(uuid.uuid4())


@dataclass(frozen=True)
class ConsultationDemandee:
    consultation_id: str
    patient_id: str
    praticien_id: str
    debut: datetime
    fin: datetime
    motif: str
    event_id: str = field(default_factory=_nouvel_id)


@dataclass(frozen=True)
class ConsultationValidee:
    consultation_id: str
    patient_id: str
    praticien_id: str
    debut: datetime
    event_id: str = field(default_factory=_nouvel_id)


EVENT_TYPES: dict[str, type] = {c.__name__: c for c in (ConsultationDemandee, ConsultationValidee)}


def serialize(event: object) -> tuple[str, str]:
    """-> (nom du type, JSON). Refuse les types inconnus."""
    nom = type(event).__name__
    if EVENT_TYPES.get(nom) is not type(event):
        raise TypeError(f"Événement inconnu : {nom}")
    return nom, json.dumps(asdict(event), default=lambda v: v.isoformat())


def deserialize(nom: str, payload: str) -> object:
    cls = EVENT_TYPES[nom]
    data = json.loads(payload)
    for f in fields(cls):
        if f.type is datetime:
            data[f.name] = datetime.fromisoformat(data[f.name])
    return cls(**data)
