"""
AgentCore — the heart of each agent.

Each agent runs as an independent async entity.
It observes WorldEvents via a queue, calls Claude to decide how to respond,
then executes actions (Discord message, confessional post, relationship update, etc.)

The orchestrator creates one AgentCore per agent and routes events to them.
"""
from __future__ import annotations
import asyncio
import json
import logging
import time
from uuid import UUID

import anthropic

from agents.memory import MemoryManager
from agents.prompts import (
    AGENT_DECISION_PROMPT,
    AGENT_DECISION_SYSTEM,
    MEMORY_SUMMARY_PROMPT,
    MEMORY_SUMMARY_SYSTEM,
)
from agents.schemas import (
    AgentAction,
    AgentDecisionResponse,
    AgentState,
    MemoryEntry,
    RelationshipUpdate,
)
from persistence.repositories import AgentRepository, MemoryRepository, ProjectRepository, RelationshipRepository
from persistence.usage_tracker import UsageTracker, BudgetExceededError
from world.events import WorldEvent

logger = logging.getLogger(__name__)


class AgentCore:
    # Minimum seconds between Claude calls. Prevents cascade token burn when
    # agents react to each other's messages in a tight loop.
    RESPONSE_COOLDOWN_SECONDS = 90

    def __init__(
        self,
        state: AgentState,
        claude_client: anthropic.AsyncAnthropic,
        claude_model: str,
        agent_repo: AgentRepository,
        memory_repo: MemoryRepository,
        relationship_repo: RelationshipRepository,
        usage_tracker: UsageTracker | None = None,
        project_repo: ProjectRepository | None = None,
    ):
        self.state = state
        self._claude = claude_client
        self._model = claude_model
        self._agent_repo = agent_repo
        self._relationship_repo = relationship_repo
        self._usage = usage_tracker
        self._project_repo = project_repo
        self.memory = MemoryManager(state.id, memory_repo)
        self._event_queue: asyncio.Queue[WorldEvent] = asyncio.Queue()
        self._running = False
        self._last_claude_call: float = 0.0  # unix timestamp of last Claude call

        # Injected by orchestrator after all agents are created
        # Maps agent_id -> AgentCore for other agents
        self._peers: dict[UUID, AgentCore] = {}

        # Callbacks set by orchestrator
        self.on_discord_message = None       # async (channel: str, content: str, agent: AgentState) -> None
        self.on_confessional_requested = None  # async (agent: AgentState, event: WorldEvent, platform, post_type) -> None
        self.on_propose_project = None       # async (agent: AgentState, name: str, description: str) -> None
        self.on_join_project = None          # async (agent: AgentState, project_id: UUID) -> None
        self.on_artifact_requested = None    # async (agent: AgentState, project_id: UUID) -> None

    # ─── Lifecycle ────────────────────────────────────────────────────────────

    async def start(self) -> None:
        await self.memory.load_from_db()
        self._running = True
        logger.info(f"[{self.state.name}] Agent started")

    async def run(self) -> None:
        """Main agent loop — process events from the queue."""
        self._running = True
        while self._running:
            try:
                event = await asyncio.wait_for(self._event_queue.get(), timeout=1.0)
                await self._process_event(event)
                self._event_queue.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"[{self.state.name}] Error processing event: {e}", exc_info=True)

    async def stop(self) -> None:
        self._running = False

    # ─── Event Intake ─────────────────────────────────────────────────────────

    async def observe_event(self, event: WorldEvent) -> None:
        """Called by the orchestrator when a public event occurs."""
        await self._event_queue.put(event)

    # ─── Core Decision Loop ───────────────────────────────────────────────────

    async def _process_event(self, event: WorldEvent) -> None:
        # Skip ticks unless we want ambient behavior (handled separately)
        if event.event_type == "world_tick":
            await self._on_world_tick(event)
            return

        # Skip events we ourselves caused (avoid loops)
        if event.actor_agent_id == self.state.id:
            return

        # Cooldown: prevent cascade token burn from agents reacting to each other
        elapsed = time.time() - self._last_claude_call
        if elapsed < self.RESPONSE_COOLDOWN_SECONDS:
            logger.debug(
                f"[{self.state.name}] Cooldown ({elapsed:.0f}s / {self.RESPONSE_COOLDOWN_SECONDS}s) — skipping"
            )
            return

        prompt = await self._build_decision_prompt(event)
        system = AGENT_DECISION_SYSTEM.format(agent_name=self.state.name)

        if self._usage and self._usage.is_over_budget():
            logger.debug(f"[{self.state.name}] Over budget — skipping Claude call")
            return

        try:
            response = await self._claude.messages.create(
                model=self._model,
                max_tokens=2048,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = response.content[0].text.strip()
            decision = self._parse_decision(raw)
            self._last_claude_call = time.time()
            if self._usage:
                try:
                    await self._usage.log(
                        self.state.name, "decision",
                        response.usage.input_tokens, response.usage.output_tokens,
                    )
                except BudgetExceededError:
                    logger.warning(f"[{self.state.name}] Session budget hit — going quiet")
        except BudgetExceededError:
            return
        except Exception as e:
            logger.error(f"[{self.state.name}] Claude call failed: {e}")
            return

        await self._execute_decision(decision, event)

    async def _on_world_tick(self, event: WorldEvent) -> None:
        """On each world tick, consider posting something ambient (low probability)."""
        import random
        # Only post if high drama tendency or extraversion
        post_chance = (self.state.personality.extraversion + self.state.personality.drama_tendency) / 4
        if random.random() < post_chance and self.on_confessional_requested:
            platform = random.choice(["instagram", "twitter"])
            await self.on_confessional_requested(self.state, event, platform, "regular")

    # ─── Prompt Building ──────────────────────────────────────────────────────

    async def _build_decision_prompt(self, event: WorldEvent) -> str:
        recent_memories = self.memory.get_recent_working(limit=15)
        relationships = await self._relationship_repo.get_all_for_agent(self.state.id)

        # Format goals
        goals_text = "\n".join(
            f"  [{g.priority}/5] {g.description} (progress: {g.progress:.0%})"
            for g in self.state.active_goals
        ) or "  (no active goals)"

        # Format relationships
        if relationships:
            rel_lines = []
            for rel in relationships:
                other_id = rel.agent_b_id if rel.agent_a_id == self.state.id else rel.agent_a_id
                other_agent = self._peers.get(other_id)
                other_name = other_agent.state.display_name if other_agent else str(other_id)[:8]
                rel_lines.append(
                    f"  {other_name}: {rel.relationship_label} "
                    f"(trust {rel.trust:+.2f}, affinity {rel.affinity:+.2f}, respect {rel.respect:+.2f})"
                )
                if rel.shared_history_summary:
                    rel_lines.append(f"    History: {rel.shared_history_summary[:200]}")
            relationships_text = "\n".join(rel_lines)
        else:
            relationships_text = "  (no established relationships yet)"

        # Format memories
        recent_memories_text = self.memory.format_for_prompt(recent_memories)

        # Format active projects
        active_projects_text = "  (no active projects)"
        if self._project_repo:
            try:
                all_active = await self._project_repo.list_projects(active_only=True)
                mine = [p for p in all_active if self.state.id in p.participating_agent_ids]
                if mine:
                    proj_lines = []
                    for proj in mine:
                        role = proj.agent_roles.get(self.state.name, "participant")
                        others = [
                            f"{n} ({r})" for n, r in proj.agent_roles.items()
                            if n != self.state.name
                        ]
                        proj_lines.append(
                            f'  [PROJECT] "{proj.name}" — phase: {proj.phase}, your role: {role}\n'
                            f'  Collaborators: {", ".join(others) or "none yet"}\n'
                            f'  ID: {proj.id}'
                        )
                    active_projects_text = "\n".join(proj_lines)
            except Exception as e:
                logger.debug(f"[{self.state.name}] Could not load project context: {e}")

        # Format event payload
        payload_text = ""
        if event.payload:
            payload_text = f"Details: {json.dumps(event.payload, indent=2)}"

        p = self.state.personality
        return AGENT_DECISION_PROMPT.format(
            agent_name=self.state.name,
            display_name=self.state.display_name,
            backstory=self.state.backstory,
            openness=p.openness,
            conscientiousness=p.conscientiousness,
            extraversion=p.extraversion,
            agreeableness=p.agreeableness,
            neuroticism=p.neuroticism,
            ambition=p.ambition,
            drama_tendency=p.drama_tendency,
            loyalty=p.loyalty,
            mood_label=self.state.mood_label(),
            current_mood=self.state.current_mood,
            goals_text=goals_text,
            relationships_text=relationships_text,
            recent_memories_text=recent_memories_text,
            active_projects_text=active_projects_text,
            event_type=event.event_type,
            event_description=event.description,
            channel=event.channel or "general",
            event_payload_text=payload_text,
        )

    # ─── Decision Parsing ─────────────────────────────────────────────────────

    def _parse_decision(self, raw: str) -> AgentDecisionResponse:
        """Parse Claude's JSON response into an AgentDecisionResponse."""
        # Strip markdown code fences if Claude added them
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            logger.debug(f"[{self.state.name}] Raw response (truncated): {raw[:200]}")
            raise

        actions = [
            AgentAction(**{k: v for k, v in a.items() if v is not None})
            for a in data.get("actions", [])
        ]
        relationship_updates = []
        for r in data.get("relationship_updates", []):
            try:
                relationship_updates.append(RelationshipUpdate(**r))
            except Exception:
                pass  # skip if Claude returned a Discord user ID or other non-agent ID

        new_memory = None
        if nm_data := data.get("new_memory"):
            new_memory = MemoryEntry(
                agent_id=self.state.id,
                memory_type=nm_data["memory_type"],
                content=nm_data["content"],
                emotional_valence=nm_data.get("emotional_valence", 0.0),
                importance=nm_data.get("importance", 0.5),
            )

        return AgentDecisionResponse(
            inner_thoughts=data.get("inner_thoughts", ""),
            mood_delta=max(-0.5, min(0.5, data.get("mood_delta", 0.0))),
            actions=actions,
            relationship_updates=relationship_updates,
            new_memory=new_memory,
        )

    # ─── Decision Execution ───────────────────────────────────────────────────

    async def _execute_decision(self, decision: AgentDecisionResponse, triggering_event: WorldEvent) -> None:
        # Update mood
        new_mood = max(-1.0, min(1.0, self.state.current_mood + decision.mood_delta))
        self.state.current_mood = new_mood

        # Save memory
        if decision.new_memory:
            decision.new_memory.source_event_id = triggering_event.id
            await self.memory.add(decision.new_memory)

        # Update relationships (only for known simulation agents, not external Discord users)
        for rel_update in decision.relationship_updates:
            if rel_update.agent_id not in self._peers:
                continue
            rel = await self._relationship_repo.get_or_create(self.state.id, rel_update.agent_id)
            rel.apply_delta(
                trust_delta=rel_update.trust_delta,
                affinity_delta=rel_update.affinity_delta,
                respect_delta=rel_update.respect_delta,
            )
            rel.interaction_count += 1
            await self._relationship_repo.save(rel)

        # Execute actions
        for action in decision.actions:
            await self._execute_action(action, triggering_event)

        # Persist updated mood
        await self._agent_repo.save(self.state)

        logger.debug(
            f"[{self.state.name}] Processed event '{triggering_event.event_type}' | "
            f"mood: {self.state.current_mood:+.2f} | "
            f"actions: {[a.type for a in decision.actions]}"
        )

    async def _execute_action(self, action: AgentAction, event: WorldEvent) -> None:
        if action.type == "send_discord_message" and self.on_discord_message:
            await self.on_discord_message(action.channel, action.content, self.state)

        elif action.type == "post_confessional" and self.on_confessional_requested:
            await self.on_confessional_requested(
                self.state, event, action.platform, action.post_type
            )

        elif action.type == "update_goal_progress":
            for goal in self.state.goals:
                if str(goal.id) == action.goal_id:
                    goal.progress = max(0.0, min(1.0, goal.progress + action.goal_progress_delta))
                    break

        elif action.type == "propose_project" and self.on_propose_project:
            if action.project_name.strip():
                await self.on_propose_project(self.state, action.project_name, action.project_description)

        elif action.type == "join_project" and self.on_join_project and action.project_id:
            try:
                await self.on_join_project(self.state, UUID(action.project_id))
            except ValueError:
                logger.warning(f"[{self.state.name}] Invalid project_id in join_project: {action.project_id}")

        elif action.type == "request_artifact_gen" and self.on_artifact_requested and action.project_id:
            try:
                await self.on_artifact_requested(self.state, UUID(action.project_id))
            except ValueError:
                logger.warning(f"[{self.state.name}] Invalid project_id in request_artifact_gen: {action.project_id}")

        # "ignore" requires no action

    # ─── Memory Compression ───────────────────────────────────────────────────

    async def compress_memories(self, older_than_hours: int = 24) -> None:
        """Summarize old memories into a single compressed entry."""
        old_memories = await self.memory.get_unsummarized(older_than_hours=older_than_hours)
        if len(old_memories) < 8:
            return

        memories_text = "\n".join(
            f"- [{m.memory_type}] {m.content}" for m in old_memories
        )
        p = self.state.personality
        system = MEMORY_SUMMARY_SYSTEM.format(agent_name=self.state.name)
        prompt = MEMORY_SUMMARY_PROMPT.format(
            agent_name=self.state.name,
            drama_tendency=p.drama_tendency,
            loyalty=p.loyalty,
            neuroticism=p.neuroticism,
            memories_text=memories_text,
        )

        try:
            response = await self._claude.messages.create(
                model=self._model,
                max_tokens=512,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
            summary_text = response.content[0].text.strip()
        except Exception as e:
            logger.error(f"[{self.state.name}] Memory compression failed: {e}")
            return

        avg_valence = sum(m.emotional_valence for m in old_memories) / len(old_memories)
        summary = MemoryEntry(
            agent_id=self.state.id,
            memory_type="summary",
            content=summary_text,
            emotional_valence=avg_valence,
            importance=0.7,
            is_summarized=True,
        )
        await self.memory.add(summary)
        await self.memory.mark_summarized([m.id for m in old_memories])
        logger.info(f"[{self.state.name}] Compressed {len(old_memories)} memories into summary")
