"""
WorldEvent — the core unit of information in the simulation.
Everything that happens is an event: messages, milestones, confessionals, ticks.
Agents observe events and decide how to respond.
"""
from __future__ import annotations
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4
from pydantic import BaseModel, Field

EventType = Literal[
    "agent_joined",
    "agent_message_sent",
    "agent_reacted",
    "project_milestone",
    "alliance_formed",
    "rivalry_declared",
    "betrayal",
    "collaboration_started",
    "artifact_generated",
    "project_published",
    "confessional_posted",
    "world_tick",
    "custom",
]


class WorldEvent(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    event_type: EventType
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    actor_agent_id: UUID | None = None
    target_agent_ids: list[UUID] = Field(default_factory=list)
    channel: str = ""
    description: str
    payload: dict[str, Any] = Field(default_factory=dict)
    public: bool = True

    def involves_agent(self, agent_id: UUID) -> bool:
        return self.actor_agent_id == agent_id or agent_id in self.target_agent_ids
