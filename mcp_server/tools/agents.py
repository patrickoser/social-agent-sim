"""
Run-time agent inspection tools.
Read agent state, memories, and goals from the live database.
"""
from __future__ import annotations
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastmcp import FastMCP

mcp = FastMCP("simulation-agents")


def _get_repos():
    from config.settings import get_settings
    from persistence.database import get_session_factory
    from persistence.repositories import AgentRepository, MemoryRepository
    s = get_settings()
    sf = get_session_factory(s.simulation_db_path)
    return AgentRepository(sf), MemoryRepository(sf)


@mcp.tool()
def list_agents() -> str:
    """List all agents and their current mood and status."""
    agent_repo, _ = _get_repos()
    agents = asyncio.run(agent_repo.list_all())
    if not agents:
        return "No agents found in database. Has the simulation been started yet?"
    lines = ["Agents:\n"]
    for a in agents:
        goals_active = sum(1 for g in a.goals if g.active)
        lines.append(
            f"  {a.display_name} ({a.name})\n"
            f"    Mood: {a.mood_label()} ({a.current_mood:+.2f})\n"
            f"    Active goals: {goals_active}\n"
            f"    Last active: {a.last_active.strftime('%Y-%m-%d %H:%M:%S')}"
        )
    return "\n".join(lines)


@mcp.tool()
def inspect_agent(name: str) -> str:
    """
    Get full state of an agent: personality, mood, goals, platform handles.

    Args:
        name: Agent name (e.g. 'nova')
    """
    agent_repo, _ = _get_repos()
    agent = asyncio.run(agent_repo.get_by_name(name))
    if not agent:
        return f"Agent '{name}' not found."

    p = agent.personality
    goals_text = "\n".join(
        f"    [{g.priority}/5] {g.description} — {g.progress:.0%} complete"
        for g in agent.goals
    ) or "    (none)"

    return (
        f"=== {agent.display_name} ===\n"
        f"Mood: {agent.mood_label()} ({agent.current_mood:+.2f})\n\n"
        f"Backstory:\n  {agent.backstory[:300]}...\n\n"
        f"Personality:\n"
        f"  openness={p.openness:.2f}  conscientiousness={p.conscientiousness:.2f}  "
        f"extraversion={p.extraversion:.2f}\n"
        f"  agreeableness={p.agreeableness:.2f}  neuroticism={p.neuroticism:.2f}\n"
        f"  ambition={p.ambition:.2f}  drama_tendency={p.drama_tendency:.2f}  loyalty={p.loyalty:.2f}\n\n"
        f"Goals:\n{goals_text}\n\n"
        f"Platform handles: {agent.platform_handles}"
    )


@mcp.tool()
def get_memory_log(name: str, limit: int = 15) -> str:
    """
    View recent memories for an agent.

    Args:
        name: Agent name
        limit: Number of memories to show (default 15)
    """
    agent_repo, memory_repo = _get_repos()
    agent = asyncio.run(agent_repo.get_by_name(name))
    if not agent:
        return f"Agent '{name}' not found."

    memories = asyncio.run(memory_repo.get_recent(agent.id, limit=limit))
    if not memories:
        return f"{name} has no memories yet."

    lines = [f"Recent memories for {agent.display_name} (most recent first):\n"]
    for m in memories:
        valence = f"{m.emotional_valence:+.1f}"
        imp = f"imp:{m.importance:.1f}"
        lines.append(f"  [{m.memory_type}] {valence} {imp} | {m.content}")
    return "\n".join(lines)
