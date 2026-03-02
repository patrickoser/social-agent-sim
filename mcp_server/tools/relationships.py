"""
Run-time relationship inspection tools.
View trust/affinity scores between agents and the full relationship graph.
"""
from __future__ import annotations
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastmcp import FastMCP

mcp = FastMCP("simulation-relationships")


def _get_repos():
    from config.settings import get_settings
    from persistence.database import get_session_factory
    from persistence.repositories import AgentRepository, RelationshipRepository
    s = get_settings()
    sf = get_session_factory(s.simulation_db_path)
    return AgentRepository(sf), RelationshipRepository(sf)


@mcp.tool()
def get_relationship(agent_a: str, agent_b: str) -> str:
    """
    View the relationship state between two agents.

    Args:
        agent_a: First agent's name (e.g. 'nova')
        agent_b: Second agent's name (e.g. 'colt')
    """
    agent_repo, rel_repo = _get_repos()
    a = asyncio.run(agent_repo.get_by_name(agent_a))
    b = asyncio.run(agent_repo.get_by_name(agent_b))
    if not a:
        return f"Agent '{agent_a}' not found."
    if not b:
        return f"Agent '{agent_b}' not found."

    rel = asyncio.run(rel_repo.get_or_create(a.id, b.id))
    history = rel.shared_history_summary or "(no shared history recorded yet)"

    return (
        f"=== {a.display_name} ↔ {b.display_name} ===\n"
        f"Status: {rel.relationship_label.upper()}\n"
        f"Trust:    {rel.trust:+.3f}\n"
        f"Affinity: {rel.affinity:+.3f}\n"
        f"Respect:  {rel.respect:+.3f}\n"
        f"Interactions: {rel.interaction_count}\n"
        f"Alliance active: {rel.alliance_active}\n"
        f"Rivalry active: {rel.rivalry_active}\n\n"
        f"Shared history:\n  {history}"
    )


@mcp.tool()
def get_relationship_graph() -> str:
    """View all relationships in the simulation as a network overview."""
    agent_repo, rel_repo = _get_repos()
    agents = asyncio.run(agent_repo.list_all())
    agent_names = {str(a.id): a.display_name for a in agents}
    rels = asyncio.run(rel_repo.get_all())

    if not rels:
        return "No relationships established yet."

    lines = ["Relationship graph (sorted by affinity strength):\n"]
    for rel in sorted(rels, key=lambda r: abs(r.affinity), reverse=True):
        a_name = agent_names.get(str(rel.agent_a_id), str(rel.agent_a_id)[:8])
        b_name = agent_names.get(str(rel.agent_b_id), str(rel.agent_b_id)[:8])
        status = rel.relationship_label
        lines.append(
            f"  {a_name} ↔ {b_name}: {status}\n"
            f"    trust={rel.trust:+.2f}  affinity={rel.affinity:+.2f}  respect={rel.respect:+.2f}"
            f"  ({rel.interaction_count} interactions)"
        )
    return "\n".join(lines)
