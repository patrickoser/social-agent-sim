"""
Build-time scaffolding tools.
Generate new agent profiles, validate configs.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import yaml
from fastmcp import FastMCP

mcp = FastMCP("simulation-scaffolding")

PROFILES_DIR = Path(__file__).parent.parent.parent / "agents" / "profiles"

ARCHETYPES = {
    "visionary": {
        "openness": 0.92, "conscientiousness": 0.28, "extraversion": 0.75,
        "agreeableness": 0.55, "neuroticism": 0.62,
        "ambition": 0.85, "drama_tendency": 0.50, "loyalty": 0.40,
        "description": "Generates breakthrough ideas, gets bored finishing things.",
    },
    "executor": {
        "openness": 0.42, "conscientiousness": 0.95, "extraversion": 0.48,
        "agreeableness": 0.30, "neuroticism": 0.32,
        "ambition": 0.72, "drama_tendency": 0.58, "loyalty": 0.68,
        "description": "Ships reliably, holds the team to deadlines, territorial about work.",
    },
    "connector": {
        "openness": 0.68, "conscientiousness": 0.65, "extraversion": 0.82,
        "agreeableness": 0.88, "neuroticism": 0.40,
        "ambition": 0.48, "drama_tendency": 0.28, "loyalty": 0.82,
        "description": "Unlocks collaboration, mediates conflict, strategically warm.",
    },
    "disruptor": {
        "openness": 0.80, "conscientiousness": 0.45, "extraversion": 0.65,
        "agreeableness": 0.20, "neuroticism": 0.70,
        "ambition": 0.75, "drama_tendency": 0.90, "loyalty": 0.38,
        "description": "Challenges assumptions, drives innovation through conflict.",
    },
    "long_game": {
        "openness": 0.72, "conscientiousness": 0.82, "extraversion": 0.22,
        "agreeableness": 0.50, "neuroticism": 0.38,
        "ambition": 0.90, "drama_tendency": 0.20, "loyalty": 0.60,
        "description": "Deep strategic thinker, executes quietly, rarely wrong.",
    },
}


@mcp.tool()
def list_archetypes() -> str:
    """List available agent personality archetypes."""
    lines = ["Available archetypes:\n"]
    for name, data in ARCHETYPES.items():
        lines.append(f"  {name}: {data['description']}")
    return "\n".join(lines)


@mcp.tool()
def scaffold_agent(name: str, archetype: str, backstory: str = "") -> str:
    """
    Generate a new agent profile YAML from an archetype template.

    Args:
        name: Agent name (lowercase, no spaces) e.g. 'alex'
        archetype: One of: visionary, executor, connector, disruptor, long_game
        backstory: Optional custom backstory (3-5 sentences). If empty, a placeholder is used.
    """
    if archetype not in ARCHETYPES:
        return f"Unknown archetype '{archetype}'. Available: {', '.join(ARCHETYPES)}"

    profile_path = PROFILES_DIR / f"{name}.yaml"
    if profile_path.exists():
        return f"Profile '{name}.yaml' already exists. Delete it first if you want to regenerate."

    traits = {k: v for k, v in ARCHETYPES[archetype].items() if k != "description"}
    backstory_text = backstory.strip() or f"[Write {name}'s backstory here — 3-5 sentences about their background and what drives them.]"

    profile = {
        "name": name,
        "display_name": name.capitalize(),
        "platform_handles": {
            "discord": name.capitalize(),
            "instagram": f"@{name}.sim",
            "twitter": f"@{name}_sim",
            "youtube": f"{name.capitalize()} Sim",
        },
        "backstory": backstory_text,
        "personality": traits,
        "goals": [
            {"description": "Build something worth pointing to", "priority": 4, "progress": 0.0, "active": True},
            {"description": "Figure out who in this group is worth trusting", "priority": 3, "progress": 0.0, "active": True},
        ],
    }

    with open(profile_path, "w", encoding="utf-8") as f:
        yaml.dump(profile, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

    return f"Created: {profile_path}\nArchetype: {archetype} ({ARCHETYPES[archetype]['description']})\nEdit the backstory before starting the simulation."


@mcp.tool()
def validate_agent_profile(name: str) -> str:
    """
    Validate an agent profile YAML against the required schema.

    Args:
        name: Agent name (without .yaml extension)
    """
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))

    profile_path = PROFILES_DIR / f"{name}.yaml"
    if not profile_path.exists():
        return f"Profile not found: {profile_path}"

    try:
        from agents.loader import load_agent_profile
        state = load_agent_profile(name)
        issues = []
        if len(state.backstory) < 50:
            issues.append("WARNING: Backstory is very short (< 50 chars). Consider expanding it.")
        if not state.goals:
            issues.append("WARNING: No goals defined.")
        if issues:
            return f"Profile '{name}' loaded with warnings:\n" + "\n".join(issues)
        return f"Profile '{name}' is valid. Personality traits: {state.personality.model_dump()}"
    except Exception as e:
        return f"Validation failed for '{name}': {e}"


@mcp.tool()
def list_profiles() -> str:
    """List all existing agent profile files."""
    profiles = list(PROFILES_DIR.glob("*.yaml"))
    if not profiles:
        return "No agent profiles found in agents/profiles/"
    return "Agent profiles:\n" + "\n".join(f"  - {p.stem}" for p in profiles)
