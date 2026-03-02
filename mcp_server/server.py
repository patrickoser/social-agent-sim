"""
Simulation MCP Server — single entry point that registers all tool groups.

This server provides both build-time scaffolding tools and run-time
simulation inspection/control tools.

To add to Claude Code's MCP config (~/.claude/settings.json):
{
  "mcpServers": {
    "simulation": {
      "command": "python",
      "args": ["c:\\\\Agents\\\\mcp_server\\\\server.py"],
      "env": {}
    }
  }
}

The server reads your .env file automatically via config/settings.py.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from fastmcp import FastMCP

# ─── Import tool groups ───────────────────────────────────────────────────────
from mcp_server.tools.scaffolding import (
    list_archetypes,
    scaffold_agent,
    validate_agent_profile,
    list_profiles,
)
from mcp_server.tools.agents import (
    list_agents,
    inspect_agent,
    get_memory_log,
)
from mcp_server.tools.social import (
    get_social_feed,
    get_all_posts,
)
from mcp_server.tools.relationships import (
    get_relationship,
    get_relationship_graph,
)
from mcp_server.tools.world import (
    get_event_log,
    inject_event,
    broadcast,
    message_agent,
    get_token_usage,
    get_simulation_status,
)
from mcp_server.tools.projects import (
    list_projects,
    inspect_project,
    assign_project,
)

# ─── Create the unified MCP server ────────────────────────────────────────────
mcp = FastMCP(
    "Agent Simulation",
    instructions=(
        "Tools for managing and inspecting the multi-agent AI social simulation. "
        "Use scaffolding tools during development, inspection tools while the sim is running. "
        "inject_event is your director's chair — push events to shape the narrative."
    ),
)

# Register all tools
mcp.add_tool(list_archetypes)
mcp.add_tool(scaffold_agent)
mcp.add_tool(validate_agent_profile)
mcp.add_tool(list_profiles)

mcp.add_tool(list_agents)
mcp.add_tool(inspect_agent)
mcp.add_tool(get_memory_log)

mcp.add_tool(get_social_feed)
mcp.add_tool(get_all_posts)

mcp.add_tool(get_relationship)
mcp.add_tool(get_relationship_graph)

mcp.add_tool(get_event_log)
mcp.add_tool(inject_event)
mcp.add_tool(broadcast)
mcp.add_tool(message_agent)
mcp.add_tool(get_token_usage)
mcp.add_tool(get_simulation_status)

mcp.add_tool(list_projects)
mcp.add_tool(inspect_project)
mcp.add_tool(assign_project)


if __name__ == "__main__":
    mcp.run()
