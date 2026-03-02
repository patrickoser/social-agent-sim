"""
SimulationOrchestrator — wires all components together and manages the asyncio event loop.

Responsibilities:
  - Initialize DB, load agent profiles, create AgentCore instances
  - Connect Discord adapter
  - Register social adapters (simulated by default, real if enabled in config)
  - Run world ticks and memory compression as plain asyncio tasks (no APScheduler)
  - Route confessional requests from agents to the ConfessionalGenerator + SocialAdapter
  - Handle clean shutdown
"""
from __future__ import annotations
import asyncio
import logging
from pathlib import Path

import anthropic

from agents.base_agent import AgentCore
from agents.loader import load_agent_profile, list_available_profiles
from agents.schemas import AgentState, Platform
from config.settings import Settings
from persistence.database import init_db, get_session_factory, close_db
from persistence.repositories import (
    AgentRepository,
    EventRepository,
    MemoryRepository,
    PostRepository,
    ProjectRepository,
    RelationshipRepository,
)
from persistence.usage_tracker import UsageTracker
from platforms.confessional import ConfessionalGenerator
from platforms.discord_adapter import DiscordAdapter
from platforms.project_publisher import (
    AbstractGitHubAdapter,
    ArtifactGenerator,
    GitHubAdapter,
    SimulatedGitHubAdapter,
)
from platforms.social.base_social import AbstractSocialAdapter
from platforms.social.simulated import SimulatedSocialAdapter
from world.environment import WorldState
from world.events import WorldEvent
from world.relationships import RelationshipGraph

logger = logging.getLogger(__name__)


class SimulationOrchestrator:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._agents: dict[str, AgentCore] = {}       # name -> AgentCore
        self._social_adapters: dict[str, AbstractSocialAdapter] = {}
        self._discord: DiscordAdapter | None = None
        self._world: WorldState | None = None
        self._confessional_gen: ConfessionalGenerator | None = None

        # Repositories (set in initialize())
        self._agent_repo: AgentRepository | None = None
        self._memory_repo: MemoryRepository | None = None
        self._rel_repo: RelationshipRepository | None = None
        self._event_repo: EventRepository | None = None
        self._post_repo: PostRepository | None = None
        self._project_repo: ProjectRepository | None = None
        self._usage: UsageTracker | None = None
        self._artifact_gen: ArtifactGenerator | None = None
        self._github_adapter: AbstractGitHubAdapter | None = None

    # ─── Initialization ───────────────────────────────────────────────────────

    async def initialize(self) -> None:
        """Set up DB, repositories, world state, agents, and social adapters."""
        await init_db(self._settings.simulation_db_path)
        sf = get_session_factory(self._settings.simulation_db_path)

        self._agent_repo = AgentRepository(sf)
        self._memory_repo = MemoryRepository(sf)
        self._rel_repo = RelationshipRepository(sf)
        self._event_repo = EventRepository(sf)
        self._post_repo = PostRepository(sf)
        self._project_repo = ProjectRepository(sf)

        rel_graph = RelationshipGraph(self._rel_repo)
        self._world = WorldState(self._event_repo, rel_graph)

        claude_client = anthropic.AsyncAnthropic(api_key=self._settings.anthropic_api_key)

        import uuid as _uuid
        session_id = str(_uuid.uuid4())
        self._usage = UsageTracker(sf, session_id, self._settings.max_tokens_per_session)
        if self._settings.max_tokens_per_session > 0:
            logger.info(
                f"[Orchestrator] Token budget: {self._settings.max_tokens_per_session:,} tokens this session"
            )

        self._confessional_gen = ConfessionalGenerator(
            claude_client, self._settings.claude_model, self._usage
        )
        self._artifact_gen = ArtifactGenerator(
            claude_client, self._settings.artifact_model, self._usage
        )
        self._github_adapter = self._build_github_adapter()

        await self._build_agents(claude_client)
        self._build_social_adapters()
        self._wire_agent_callbacks()

        # Register agents with the world
        for agent_core in self._agents.values():
            self._world.register_agent(agent_core.state.id, agent_core.observe_event)

        logger.info(f"[Orchestrator] Initialized with {len(self._agents)} agent(s)")

    async def _build_agents(self, claude_client: anthropic.AsyncAnthropic) -> None:
        """Load all available agent profiles and create AgentCore instances."""
        profile_names = list_available_profiles()
        for name in profile_names:
            try:
                # Check if agent already exists in DB (preserves state across restarts)
                existing = await self._agent_repo.get_by_name(name)
                if existing:
                    state = existing
                    logger.info(f"[Orchestrator] Loaded existing agent '{name}' from DB")
                else:
                    state = load_agent_profile(name)
                    await self._agent_repo.save(state)
                    logger.info(f"[Orchestrator] Created new agent '{name}'")

                core = AgentCore(
                    state=state,
                    claude_client=claude_client,
                    claude_model=self._settings.claude_model,
                    agent_repo=self._agent_repo,
                    memory_repo=self._memory_repo,
                    relationship_repo=self._rel_repo,
                    usage_tracker=self._usage,
                    project_repo=self._project_repo,
                )
                self._agents[name] = core
            except Exception as e:
                logger.error(f"[Orchestrator] Failed to load agent '{name}': {e}")

        # Give each agent a reference to its peers (for relationship context)
        all_cores = {core.state.id: core for core in self._agents.values()}
        for core in self._agents.values():
            peers = {k: v for k, v in all_cores.items() if k != core.state.id}
            core._peers = peers

    def _build_social_adapters(self) -> None:
        """Build social adapters based on config. Simulated by default."""
        s = self._settings

        for platform in ["instagram", "twitter", "youtube", "simulated"]:
            self._social_adapters[platform] = SimulatedSocialAdapter(platform, self._post_repo)

        # Swap to real adapters when enabled
        if s.instagram_enabled and s.instagram_access_token:
            from platforms.social.instagram import InstagramAdapter
            self._social_adapters["instagram"] = InstagramAdapter(s.instagram_access_token)
            logger.info("[Orchestrator] Instagram: REAL adapter enabled")

        if s.twitter_enabled and s.twitter_api_key:
            from platforms.social.twitter import TwitterAdapter
            self._social_adapters["twitter"] = TwitterAdapter(
                s.twitter_api_key, s.twitter_api_secret,
                s.twitter_access_token, s.twitter_access_secret,
            )
            logger.info("[Orchestrator] Twitter: REAL adapter enabled")

        if s.youtube_enabled and s.youtube_api_key:
            from platforms.social.youtube import YouTubeAdapter
            self._social_adapters["youtube"] = YouTubeAdapter(s.youtube_api_key)
            logger.info("[Orchestrator] YouTube: REAL adapter enabled")

    def _build_github_adapter(self) -> AbstractGitHubAdapter:
        s = self._settings
        if s.github_enabled and s.github_token:
            logger.info("[Orchestrator] GitHub: REAL adapter enabled")
            return GitHubAdapter(s.github_token, s.github_org)
        logger.info("[Orchestrator] GitHub: SIMULATED adapter (set GITHUB_ENABLED=true to publish real repos)")
        return SimulatedGitHubAdapter()

    def _wire_agent_callbacks(self) -> None:
        """Inject callbacks into each agent so they can trigger side effects."""
        for core in self._agents.values():
            core.on_discord_message = self._handle_agent_discord_message
            core.on_confessional_requested = self._handle_confessional_request
            core.on_propose_project = self._handle_propose_project
            core.on_join_project = self._handle_join_project
            core.on_artifact_requested = self._handle_artifact_requested

    # ─── Agent Callbacks ──────────────────────────────────────────────────────

    async def _handle_agent_discord_message(
        self, channel: str, content: str, agent: AgentState
    ) -> None:
        if self._discord:
            await self._discord.send_agent_message(channel, content, agent)
        # Also emit as a WorldEvent so other agents observe it
        event = WorldEvent(
            event_type="agent_message_sent",
            actor_agent_id=agent.id,
            description=f"{agent.display_name} said in #{channel}: {content}",
            channel=channel,
            payload={"content": content, "author_name": agent.display_name},
        )
        await self._world.emit(event)

    async def _handle_confessional_request(
        self,
        agent: AgentState,
        triggering_event: WorldEvent,
        platform: str,
        post_type: str,
    ) -> None:
        core = self._agents.get(agent.name)
        if not core:
            return

        post = await self._confessional_gen.generate(
            agent=agent,
            triggering_event=triggering_event,
            memory_manager=core.memory,
            platform=platform,
            post_type=post_type,
        )
        if not post:
            return

        adapter = self._social_adapters.get(platform, self._social_adapters["simulated"])
        await adapter.post(post)

        # Emit a world event so other agents can react to the post
        post_event = WorldEvent(
            event_type="confessional_posted",
            actor_agent_id=agent.id,
            description=f"{agent.display_name} posted on {platform}: \"{post.content[:100]}...\"",
            payload={
                "platform": platform,
                "post_type": post_type,
                "content_preview": post.content[:200],
            },
        )
        await self._world.emit(post_event)

    # ─── Project Callbacks ────────────────────────────────────────────────────

    def _infer_role(self, agent: AgentState) -> str:
        """Determine an agent's project role from their dominant personality trait."""
        p = agent.personality
        if p.conscientiousness > p.openness and p.conscientiousness > p.agreeableness:
            return "implementer"
        if p.agreeableness > p.openness and p.agreeableness > p.conscientiousness:
            return "copywriter"
        return "architect"

    async def _handle_propose_project(
        self,
        agent: AgentState,
        project_name: str,
        project_description: str,
    ) -> None:
        """Called when an agent proposes a new project."""
        from agents.schemas import Project
        if not project_name.strip():
            return

        role = self._infer_role(agent)
        project = Project(
            name=project_name,
            description=project_description,
            participating_agent_ids=[agent.id],
            agent_roles={agent.name: role},
            phase="proposed",
        )
        await self._project_repo.save_project(project)
        self._world.add_project(project)

        # Persist the agent's current_project_id
        core = self._agents.get(agent.name)
        if core:
            core.state.current_project_id = project.id
            await self._agent_repo.save(core.state)

        event = WorldEvent(
            event_type="collaboration_started",
            actor_agent_id=agent.id,
            description=(
                f"{agent.display_name} proposed a new project: \"{project_name}\" — "
                f"{project_description[:120]}"
            ),
            channel="projects",
            payload={
                "project_id": str(project.id),
                "project_name": project_name,
                "proposer": agent.name,
                "role": role,
            },
        )
        await self._world.emit(event)

        if self._discord:
            await self._discord.send_agent_message(
                "projects",
                f"I want to build something: **{project_name}** — {project_description}",
                agent,
            )

        logger.info(f"[Orchestrator] Project proposed: '{project_name}' by {agent.name} (role: {role})")

    async def _handle_join_project(
        self,
        agent: AgentState,
        project_id,
    ) -> None:
        """Called when an agent joins an existing project."""
        project = await self._project_repo.get_project(project_id)
        if not project or project.completed:
            return
        if agent.id in project.participating_agent_ids:
            return

        role = self._infer_role(agent)
        project.participating_agent_ids.append(agent.id)
        project.agent_roles[agent.name] = role
        project.phase = "in_progress"
        await self._project_repo.save_project(project)
        self._world.projects[project.id] = project

        core = self._agents.get(agent.name)
        if core:
            core.state.current_project_id = project.id
            await self._agent_repo.save(core.state)

        event = WorldEvent(
            event_type="collaboration_started",
            actor_agent_id=agent.id,
            description=f"{agent.display_name} joined the project \"{project.name}\" as {role}",
            channel="projects",
            payload={
                "project_id": str(project_id),
                "project_name": project.name,
                "new_member": agent.name,
                "role": role,
            },
        )
        await self._world.emit(event)
        logger.info(f"[Orchestrator] {agent.name} joined project '{project.name}' as {role}")

    async def _handle_artifact_requested(
        self,
        agent: AgentState,
        project_id,
    ) -> None:
        """Generate an artifact for the agent's role; check if project is complete."""
        project = await self._project_repo.get_project(project_id)
        if not project or project.completed:
            return

        role = project.agent_roles.get(agent.name)
        if not role:
            logger.warning(f"[{agent.name}] No role on project {project_id} — skipping artifact gen")
            return

        # Provide architecture doc to implementer/copywriter
        architecture_content = ""
        if role != "architect":
            existing = await self._project_repo.get_artifacts_for_project(project_id)
            arch = next((a for a in existing if a.kind == "architecture_doc"), None)
            if arch:
                architecture_content = arch.content

        artifact = await self._artifact_gen.generate_for_agent(
            agent=agent,
            project=project,
            role=role,
            architecture_content=architecture_content,
        )
        if not artifact:
            return

        await self._project_repo.save_artifact(artifact)

        event = WorldEvent(
            event_type="artifact_generated",
            actor_agent_id=agent.id,
            description=(
                f"{agent.display_name} completed {artifact.filename} "
                f"for project \"{project.name}\""
            ),
            channel="projects",
            payload={
                "project_id": str(project_id),
                "filename": artifact.filename,
                "kind": artifact.kind,
                "agent": agent.name,
            },
        )
        await self._world.emit(event)

        # Check if all roles have contributed — if so, auto-publish
        all_artifacts = await self._project_repo.get_artifacts_for_project(project_id)
        agents_contributed = {a.agent_name for a in all_artifacts}
        agents_needed = set(project.agent_roles.keys())
        if agents_needed and agents_needed.issubset(agents_contributed):
            await self._publish_project(project, all_artifacts)

    async def _publish_project(self, project, artifacts) -> None:
        """Push all artifacts to GitHub (real or simulated) and mark project complete."""
        enable_pages = self._settings.github_pages_enabled
        try:
            repo_url = await self._github_adapter.publish_project(project, artifacts, enable_pages)
        except Exception as e:
            logger.error(f"[Orchestrator] GitHub publish failed for '{project.name}': {e}")
            return

        project.github_repo_url = repo_url
        project.phase = "published"
        project.completed = True
        project.progress = 1.0
        await self._project_repo.save_project(project)

        event = WorldEvent(
            event_type="project_published",
            description=(
                f"Project \"{project.name}\" is LIVE! "
                f"Built by {', '.join(project.agent_roles.keys())}. "
                f"Repo: {repo_url}"
            ),
            channel="projects",
            payload={
                "project_id": str(project.id),
                "repo_url": repo_url,
                "collaborators": list(project.agent_roles.keys()),
            },
        )
        await self._world.emit(event)
        logger.info(f"[Orchestrator] Project '{project.name}' published: {repo_url}")

    # ─── Background loops (replaces APScheduler) ──────────────────────────────

    async def _tick_loop(self) -> None:
        """Fire world_tick every SIMULATION_TICK_SECONDS. Cancels cleanly on shutdown."""
        logger.info(
            f"[Orchestrator] Tick loop started (every {self._settings.simulation_tick_seconds}s)"
        )
        while True:
            await asyncio.sleep(self._settings.simulation_tick_seconds)
            try:
                await self._world.world_tick()
            except Exception as e:
                logger.error(f"[Orchestrator] World tick error: {e}", exc_info=True)

    async def _memory_compression_loop(self) -> None:
        """Compress old memories every 6 hours. Cancels cleanly on shutdown."""
        while True:
            await asyncio.sleep(6 * 3600)
            try:
                await self._compress_all_memories()
            except Exception as e:
                logger.error(f"[Orchestrator] Memory compression error: {e}", exc_info=True)

    # ─── Run ──────────────────────────────────────────────────────────────────

    async def run(self) -> None:
        """Start all agents, background loops, and the Discord bot."""
        # Start agent loops
        agent_tasks: list[asyncio.Task] = []
        for core in self._agents.values():
            await core.start()
            agent_tasks.append(asyncio.create_task(core.run(), name=f"agent_{core.state.name}"))

        # Start tick and memory compression as plain asyncio tasks
        agent_tasks.append(asyncio.create_task(self._tick_loop(), name="world_tick"))
        agent_tasks.append(asyncio.create_task(self._memory_compression_loop(), name="memory_compression"))

        # Start Discord bot (this blocks until the bot is stopped)
        self._discord = DiscordAdapter(
            on_discord_event=self._world.emit,
            guild_id=self._settings.discord_guild_id,
        )

        # Auto-shutdown timer (if configured)
        shutdown_task: asyncio.Task | None = None
        duration = self._settings.simulation_duration_minutes
        if duration > 0:
            logger.info(f"[Orchestrator] Auto-shutdown scheduled in {duration} minute(s)")

            async def _auto_shutdown():
                await asyncio.sleep(duration * 60)
                logger.info(f"[Orchestrator] {duration}m duration reached — shutting down")
                await self._discord.close()

            shutdown_task = asyncio.create_task(_auto_shutdown(), name="auto_shutdown")

        try:
            await self._discord.start(self._settings.discord_bot_token)
        except asyncio.CancelledError:
            pass  # expected when close() is called during auto-shutdown
        except Exception as e:
            logger.error(f"[Orchestrator] Discord bot error: {e}")
        finally:
            if shutdown_task and not shutdown_task.done():
                shutdown_task.cancel()
            await self.shutdown(agent_tasks)

    async def _compress_all_memories(self) -> None:
        for core in self._agents.values():
            await core.compress_memories()

    # ─── Shutdown ─────────────────────────────────────────────────────────────

    async def shutdown(self, agent_tasks: list[asyncio.Task]) -> None:
        logger.info("[Orchestrator] Shutting down...")
        for core in self._agents.values():
            await core.stop()
        for task in agent_tasks:
            task.cancel()
        await close_db()
        logger.info("[Orchestrator] Shutdown complete")
