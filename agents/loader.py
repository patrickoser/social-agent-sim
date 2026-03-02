"""
Load agent profiles from YAML files into AgentState objects.
"""
from pathlib import Path
from uuid import uuid4

import yaml

from agents.schemas import AgentGoal, AgentState, PersonalityTraits

PROFILES_DIR = Path(__file__).parent / "profiles"


def load_agent_profile(name: str) -> AgentState:
    """Load an agent profile by name (e.g. 'nova' loads agents/profiles/nova.yaml)."""
    path = PROFILES_DIR / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Agent profile not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    goals = [
        AgentGoal(
            id=uuid4(),
            description=g["description"],
            priority=g.get("priority", 3),
            progress=g.get("progress", 0.0),
            active=g.get("active", True),
        )
        for g in data.get("goals", [])
    ]

    return AgentState(
        id=uuid4(),
        name=data["name"],
        display_name=data["display_name"],
        platform_handles=data.get("platform_handles", {}),
        personality=PersonalityTraits(**data["personality"]),
        backstory=data["backstory"].strip(),
        goals=goals,
    )


def list_available_profiles() -> list[str]:
    """Return names of all available agent profiles."""
    return [p.stem for p in PROFILES_DIR.glob("*.yaml")]
