"""
Run-time social feed inspection tools.
Browse simulated posts for any agent or across all agents.
"""
from __future__ import annotations
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastmcp import FastMCP

mcp = FastMCP("simulation-social")


def _get_repos():
    from config.settings import get_settings
    from persistence.database import get_session_factory
    from persistence.repositories import AgentRepository, PostRepository
    s = get_settings()
    sf = get_session_factory(s.simulation_db_path)
    return AgentRepository(sf), PostRepository(sf)


@mcp.tool()
def get_social_feed(name: str, platform: str = "", limit: int = 10) -> str:
    """
    View recent social posts for an agent.

    Args:
        name: Agent name (e.g. 'nova')
        platform: Filter by platform: instagram, twitter, youtube, simulated (optional)
        limit: Number of posts to show (default 10)
    """
    agent_repo, post_repo = _get_repos()
    agent = asyncio.run(agent_repo.get_by_name(name))
    if not agent:
        return f"Agent '{name}' not found."

    posts = asyncio.run(
        post_repo.get_for_agent(agent.id, platform=platform or None, limit=limit)
    )
    if not posts:
        plat_str = f" on {platform}" if platform else ""
        return f"{agent.display_name} has no posts{plat_str} yet."

    plat_filter = f" [{platform.upper()}]" if platform else ""
    lines = [f"{agent.display_name}'s feed{plat_filter}:\n"]
    for p in posts:
        hashtags = " ".join(f"#{h}" for h in p.hashtags) if p.hashtags else ""
        lines.append(
            f"  ── [{p.platform.upper()} / {p.post_type}] {p.posted_at.strftime('%m/%d %H:%M')} "
            f"| mood {p.mood_at_post:+.2f}\n"
            f"  {p.content}\n"
            f"  {hashtags}\n"
        )
    return "\n".join(lines)


@mcp.tool()
def get_all_posts(limit: int = 20) -> str:
    """
    View the global post feed across all agents (most recent first).

    Args:
        limit: Number of posts to show (default 20)
    """
    agent_repo, post_repo = _get_repos()
    agents = asyncio.run(agent_repo.list_all())
    agent_names = {str(a.id): a.display_name for a in agents}

    posts = asyncio.run(post_repo.get_all(limit=limit))
    if not posts:
        return "No posts yet."

    lines = ["Global social feed (most recent first):\n"]
    for p in posts:
        author = agent_names.get(str(p.agent_id), str(p.agent_id)[:8])
        hashtags = " ".join(f"#{h}" for h in p.hashtags) if p.hashtags else ""
        lines.append(
            f"  @{author} [{p.platform.upper()}] {p.posted_at.strftime('%m/%d %H:%M')}\n"
            f"  {p.content}\n"
            f"  {hashtags}\n"
        )
    return "\n".join(lines)
