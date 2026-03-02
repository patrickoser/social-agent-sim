"""
Run-time world control tools.
Inject events, view the event log, inspect simulation state.

inject_event is the director's chair — use it to create plot beats,
trigger drama, or introduce challenges without modifying agent code.
"""
from __future__ import annotations
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastmcp import FastMCP
from world.events import WorldEvent

mcp = FastMCP("simulation-world")


def _get_repos():
    from config.settings import get_settings
    from persistence.database import get_session_factory, init_db
    from persistence.repositories import AgentRepository, EventRepository
    s = get_settings()
    asyncio.run(init_db(s.simulation_db_path))
    sf = get_session_factory(s.simulation_db_path)
    return AgentRepository(sf), EventRepository(sf), s


@mcp.tool()
def get_event_log(limit: int = 20) -> str:
    """
    View recent world events.

    Args:
        limit: Number of events to show (default 20)
    """
    agent_repo, event_repo, _ = _get_repos()
    events = asyncio.run(event_repo.get_recent(limit=limit))
    agents = asyncio.run(agent_repo.list_all())
    agent_names = {str(a.id): a.display_name for a in agents}

    if not events:
        return "No events recorded yet."

    lines = [f"Recent world events (most recent first, limit={limit}):\n"]
    for e in events:
        actor = agent_names.get(str(e.actor_agent_id), "World") if e.actor_agent_id else "World"
        lines.append(
            f"  [{e.timestamp.strftime('%m/%d %H:%M')}] {e.event_type}\n"
            f"    Actor: {actor} | Channel: {e.channel or 'internal'}\n"
            f"    {e.description[:120]}"
        )
    return "\n".join(lines)


@mcp.tool()
def inject_event(
    description: str,
    event_type: str = "custom",
    actor_name: str = "",
    channel: str = "general",
) -> str:
    """
    Inject a custom WorldEvent into the simulation database.
    The event will be picked up by agents on their next tick.

    NOTE: This writes to the DB only. For the running simulation to react in real-time,
    use this alongside the simulation's event queue (future enhancement).

    Args:
        description: What happens (e.g. 'A new challenge has been announced: build a landing page in 48 hours')
        event_type: One of: custom, project_milestone, alliance_formed, rivalry_declared, betrayal, collaboration_started
        actor_name: Name of the agent causing this event (optional, empty = World)
        channel: Discord channel context (default: 'general')
    """
    agent_repo, event_repo, _ = _get_repos()

    actor_id = None
    if actor_name:
        agent = asyncio.run(agent_repo.get_by_name(actor_name))
        if not agent:
            return f"Actor agent '{actor_name}' not found."
        actor_id = agent.id

    valid_types = {
        "custom", "project_milestone", "alliance_formed",
        "rivalry_declared", "betrayal", "collaboration_started",
        "artifact_generated", "project_published",
    }
    if event_type not in valid_types:
        event_type = "custom"

    event = WorldEvent(
        event_type=event_type,
        actor_agent_id=actor_id,
        description=description,
        channel=channel,
        public=True,
    )
    asyncio.run(event_repo.save(event))

    return (
        f"Event injected (id: {event.id})\n"
        f"Type: {event_type}\n"
        f"Description: {description}\n"
        f"This will be visible to agents on their next decision cycle."
    )


@mcp.tool()
def broadcast(message: str, channel: str = "general") -> str:
    """
    Send a message to ALL agents as if it came from an external narrator/director.
    Every agent will observe it and can choose to react.

    Use this to set the scene, introduce a challenge, make an announcement,
    or kick off a group dynamic.

    Args:
        message: What you want all agents to hear/see
                 e.g. "A new project has been assigned: design a brand identity in 24 hours."
        channel: Discord channel context (default: 'general')
    """
    _, event_repo, _ = _get_repos()

    event = WorldEvent(
        event_type="custom",
        description=f"[Director] {message}",
        channel=channel,
        public=True,
        payload={"source": "director_broadcast", "message": message},
    )
    asyncio.run(event_repo.save(event))
    return f"Broadcast sent to all agents:\n\"{message}\"\n\nAgents will react on their next decision cycle."


@mcp.tool()
def message_agent(name: str, message: str) -> str:
    """
    Send a private message to a specific agent that only they will see.
    The agent will react based on their personality — they may reply in Discord,
    post a confessional, or just update their internal state.

    Use this to give one agent private information, a tip-off, a challenge,
    or anything you want only them to know about.

    Args:
        name: Agent name (e.g. 'nova')
        message: What you want to say to this agent privately
                 e.g. "Colt has been talking behind your back in the side channel."
    """
    agent_repo, event_repo, _ = _get_repos()
    agent = asyncio.run(agent_repo.get_by_name(name))
    if not agent:
        return f"Agent '{name}' not found."

    event = WorldEvent(
        event_type="custom",
        description=f"[Private to {agent.display_name}] {message}",
        channel="private",
        public=False,  # Only this agent sees it
        target_agent_ids=[agent.id],
        payload={"source": "director_private", "message": message, "recipient": name},
    )
    asyncio.run(event_repo.save(event))
    return f"Private message sent to {agent.display_name}:\n\"{message}\"\n\nOnly {agent.display_name} will react to this."


@mcp.tool()
def get_token_usage(sessions: int = 5) -> str:
    """
    Show token usage and estimated cost broken down by session.

    Args:
        sessions: How many recent sessions to show (default 5)
    """
    from sqlalchemy import select, func
    from persistence.usage import TokenUsageRow
    from persistence.database import get_session_factory

    _, __, s = _get_repos()
    sf = get_session_factory(s.simulation_db_path)

    async def _query():
        async with sf() as session:
            session_result = await session.execute(
                select(TokenUsageRow.session_id, func.min(TokenUsageRow.called_at).label("started"))
                .group_by(TokenUsageRow.session_id)
                .order_by(func.min(TokenUsageRow.called_at).desc())
                .limit(sessions)
            )
            session_rows = session_result.all()
            if not session_rows:
                return "No token usage recorded yet. Has the simulation run with Claude calls?"

            lines = [f"Token usage (last {len(session_rows)} session(s)):\n"]
            grand_in = grand_out = 0
            for sid, started in session_rows:
                detail = await session.execute(
                    select(
                        func.count(TokenUsageRow.id),
                        func.sum(TokenUsageRow.input_tokens),
                        func.sum(TokenUsageRow.output_tokens),
                    ).where(TokenUsageRow.session_id == sid)
                )
                calls, tin, tout = detail.one()
                tin, tout = tin or 0, tout or 0
                grand_in += tin
                grand_out += tout
                cost = (tin / 1_000_000 * 3.0) + (tout / 1_000_000 * 15.0)
                lines.append(
                    f"  {sid[:8]}... started {started.strftime('%m/%d %H:%M')}\n"
                    f"    Calls: {calls} | In: {tin:,} | Out: {tout:,} | "
                    f"Total: {tin+tout:,} | Est: ~${cost:.4f}"
                )
            grand_cost = (grand_in / 1_000_000 * 3.0) + (grand_out / 1_000_000 * 15.0)
            lines.append(f"\nAll-time: {grand_in+grand_out:,} tokens | Est: ~${grand_cost:.4f}")
            return "\n".join(lines)

    return asyncio.run(_query())


@mcp.tool()
def get_simulation_status() -> str:
    """Get a quick overview of the simulation's current state."""
    agent_repo, event_repo, _ = _get_repos()
    agents = asyncio.run(agent_repo.list_all())
    recent_events = asyncio.run(event_repo.get_recent(limit=5))

    if not agents:
        return "No agents found. Run 'python -m scripts.run_simulation' to start."

    agent_summary = "\n".join(
        f"  {a.display_name}: {a.mood_label()} ({a.current_mood:+.2f})"
        for a in agents
    )
    last_event = recent_events[0].description[:100] if recent_events else "none"

    return (
        f"Simulation Status\n"
        f"─────────────────\n"
        f"Agents ({len(agents)}):\n{agent_summary}\n\n"
        f"Total events recorded: {len(recent_events)} (showing last 5 max)\n"
        f"Latest event: {last_event}"
    )
