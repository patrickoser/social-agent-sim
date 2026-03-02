"""
Run-time project inspection and control tools.
Inspect project state, artifacts, and force-create projects as the director.
"""
from __future__ import annotations
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastmcp import FastMCP

mcp = FastMCP("simulation-projects")


def _get_repos():
    from config.settings import get_settings
    from persistence.database import get_session_factory, init_db
    from persistence.repositories import AgentRepository, EventRepository, ProjectRepository
    s = get_settings()
    asyncio.run(init_db(s.simulation_db_path))
    sf = get_session_factory(s.simulation_db_path)
    return ProjectRepository(sf), AgentRepository(sf), EventRepository(sf)


@mcp.tool()
def list_projects(active_only: bool = False) -> str:
    """
    List all projects in the simulation.

    Args:
        active_only: If true, only show incomplete projects (default false)
    """
    project_repo, _, _ = _get_repos()
    projects = asyncio.run(project_repo.list_projects(active_only=active_only))
    if not projects:
        return "No projects yet. Agents need to propose one, or use assign_project() to create one."

    lines = [f"Projects ({len(projects)} total):\n"]
    for p in projects:
        roles = ", ".join(f"{name}={role}" for name, role in p.agent_roles.items()) or "none assigned"
        lines.append(
            f"  [{p.phase.upper()}] {p.name}\n"
            f"    ID: {str(p.id)[:8]}...\n"
            f"    {p.description[:100]}\n"
            f"    Progress: {p.progress:.0%} | Roles: {roles}\n"
            f"    GitHub: {p.github_repo_url or 'not published'}\n"
        )
    return "\n".join(lines)


@mcp.tool()
def inspect_project(project_id: str) -> str:
    """
    Full detail on a project: description, agent roles, all generated artifacts.
    Supports partial UUID match (first 8 chars is sufficient).

    Args:
        project_id: UUID string or first 8 chars of the project ID
    """
    project_repo, _, _ = _get_repos()
    projects = asyncio.run(project_repo.list_projects())

    match = next((p for p in projects if str(p.id).startswith(project_id)), None)
    if not match:
        return f"No project found matching '{project_id}'. Use list_projects() to see IDs."

    artifacts = asyncio.run(project_repo.get_artifacts_for_project(match.id))

    art_lines = "\n".join(
        f"    [{a.kind}] {a.filename}  ({len(a.content):,} chars)  — by {a.agent_name}  "
        f"@ {a.generated_at.strftime('%H:%M')}"
        for a in artifacts
    ) or "    (no artifacts generated yet)"

    role_lines = "\n".join(
        f"  {name}: {role}" for name, role in match.agent_roles.items()
    ) or "  (no roles assigned)"

    return (
        f"=== {match.name} ===\n"
        f"ID: {match.id}\n"
        f"Phase: {match.phase}  |  Progress: {match.progress:.0%}  |  Complete: {match.completed}\n"
        f"Description: {match.description}\n\n"
        f"Agent roles:\n{role_lines}\n\n"
        f"Artifacts ({len(artifacts)}):\n{art_lines}\n\n"
        f"GitHub: {match.github_repo_url or 'not published yet'}"
    )


@mcp.tool()
def assign_project(
    project_name: str,
    project_description: str,
    proposer_name: str = "nova",
) -> str:
    """
    Director tool: create a project and assign all current agents to it based on personality.
    This bypasses the normal narrative proposal flow — use to jumpstart collaboration.

    Role assignment:
    - Conscientiousness-dominant agent → implementer
    - Agreeableness-dominant agent → copywriter
    - Openness-dominant agent → architect

    Args:
        project_name: Name of the project to create
        project_description: 1-3 sentences describing what to build
        proposer_name: Which agent is credited as proposer (default: nova)
    """
    project_repo, agent_repo, event_repo = _get_repos()

    async def _create():
        from agents.schemas import Project
        from world.events import WorldEvent

        agents = await agent_repo.list_all()
        if not agents:
            return "No agents found. Start the simulation first, then use this tool."

        def infer_role(agent):
            p = agent.personality
            if p.conscientiousness > p.openness and p.conscientiousness > p.agreeableness:
                return "implementer"
            if p.agreeableness > p.openness and p.agreeableness > p.conscientiousness:
                return "copywriter"
            return "architect"

        roles = {a.name: infer_role(a) for a in agents}
        agent_ids = [a.id for a in agents]

        project = Project(
            name=project_name,
            description=project_description,
            participating_agent_ids=agent_ids,
            agent_roles=roles,
            phase="in_progress",
        )
        await project_repo.save_project(project)

        # Find the proposer agent
        proposer = next((a for a in agents if a.name == proposer_name), agents[0])

        # Inject a collaboration_started event so agents notice it
        event = WorldEvent(
            event_type="collaboration_started",
            actor_agent_id=proposer.id,
            description=(
                f"[Director] New project assigned: \"{project_name}\" — "
                f"{project_description[:120]}"
            ),
            channel="projects",
            payload={
                "project_id": str(project.id),
                "project_name": project_name,
                "roles": roles,
                "source": "director",
            },
        )
        await event_repo.save(event)

        role_summary = ", ".join(f"{n}={r}" for n, r in roles.items())
        return (
            f"Project created: {project_name}\n"
            f"ID: {project.id}\n"
            f"Roles: {role_summary}\n\n"
            f"A 'collaboration_started' event has been injected into the DB.\n"
            f"Agents will react on their next decision cycle (within {60}s)."
        )

    return asyncio.run(_create())
