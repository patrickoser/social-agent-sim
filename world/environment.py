"""
WorldState — the shared environment all agents exist in.

Owns:
  - The event bus (emit events to all agents who can observe them)
  - The relationship graph
  - Active projects
  - The tick counter

The orchestrator calls world_tick() on a schedule via APScheduler.
"""
from __future__ import annotations
import asyncio
import logging
from typing import Callable, Awaitable
from uuid import UUID

from agents.schemas import Project
from persistence.repositories import EventRepository
from world.events import WorldEvent
from world.relationships import RelationshipGraph

logger = logging.getLogger(__name__)


class WorldState:
    def __init__(
        self,
        event_repo: EventRepository,
        relationship_graph: RelationshipGraph,
    ):
        self._event_repo = event_repo
        self.relationship_graph = relationship_graph
        self.projects: dict[UUID, Project] = {}
        self._tick_count: int = 0

        # Agents and subscribers registered by orchestrator
        self._agent_queues: dict[UUID, Callable[[WorldEvent], Awaitable[None]]] = {}
        self._event_subscribers: list[Callable[[WorldEvent], Awaitable[None]]] = []

    def register_agent(self, agent_id: UUID, observe_fn: Callable[[WorldEvent], Awaitable[None]]) -> None:
        """Register an agent's observe_event callback."""
        self._agent_queues[agent_id] = observe_fn

    def subscribe(self, callback: Callable[[WorldEvent], Awaitable[None]]) -> None:
        """Subscribe to all emitted events (e.g. for Discord mirroring)."""
        self._event_subscribers.append(callback)

    async def emit(self, event: WorldEvent) -> None:
        """Persist event and broadcast to all eligible observers."""
        await self._event_repo.save(event)

        # Broadcast to agents
        for agent_id, observe_fn in self._agent_queues.items():
            if event.public or agent_id == event.actor_agent_id or agent_id in event.target_agent_ids:
                try:
                    await observe_fn(event)
                except Exception as e:
                    logger.error(f"Error delivering event to agent {agent_id}: {e}")

        # Notify subscribers (e.g. the Discord adapter)
        for sub in self._event_subscribers:
            try:
                await sub(event)
            except Exception as e:
                logger.error(f"Error in event subscriber: {e}")

        logger.debug(f"[World] Event emitted: {event.event_type} — {event.description[:80]}")

    async def world_tick(self) -> None:
        """Called by APScheduler on a regular interval. Drives ambient simulation."""
        self._tick_count += 1
        tick_event = WorldEvent(
            event_type="world_tick",
            description=f"Time passes in the simulation. (tick #{self._tick_count})",
            payload={"tick_number": self._tick_count},
        )
        await self.emit(tick_event)
        logger.info(f"[World] Tick #{self._tick_count}")

    def add_project(self, project: Project) -> None:
        self.projects[project.id] = project

    def get_project(self, project_id: UUID) -> Project | None:
        return self.projects.get(project_id)
