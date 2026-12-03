"""Serveur MCP minimal : expose le dossier patient (lecture seule) à un agent IA.

L'agent ne voit jamais la base : il passe par l'API REST (même contrôle d'accès que les
autres clients). Changer de LLM ou d'agent ne touche pas aux API médicales.
Lancement : python mcp_server/server.py   (API attendue sur SMARTHEALTH_API)
"""
import logging
import os

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

API = os.environ.get("SMARTHEALTH_API", "http://127.0.0.1:8000")
log = logging.getLogger("mcp.audit")
mcp = MCPServer("smarthealth-dossiers")


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def get_dossier_patient(patient_id: str) -> list[dict]:
    """Historique des consultations d'un patient (lecture seule, données synthétiques)."""
    log.info("audit: outil=get_dossier_patient")  # journal d'audit, sans donnée de santé
    r = httpx.get(f"{API}/patients/{patient_id}/historique", timeout=5)
    r.raise_for_status()
    return r.json()


if __name__ == "__main__":
    mcp.run()
