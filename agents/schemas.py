"""
Pydantic in-memory data models for the simulation.
These are the working objects — all business logic uses these.
The ORM models in persistence/models.py are the DB representation.
"""
from __future__ import annotations
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4
from pydantic import BaseModel, Field

# ─── Personality ─────────────────────────────────────────────────────────────

class PersonalityTraits(BaseModel):
    # Big Five
    openness: float = Field(0.5, ge=0.0, le=1.0)
    conscientiousness: float = Field(0.5, ge=0.0, le=1.0)
    extraversion: float = Field(0.5, ge=0.0, le=1.0)
    agreeableness: float = Field(0.5, ge=0.0, le=1.0)
    neuroticism: float = Field(0.5, ge=0.0, le=1.0)
    # Simulation-specific
    ambition: float = Field(0.5, ge=0.0, le=1.0)
    drama_tendency: float = Field(0.5, ge=0.0, le=1.0)
    loyalty: float = Field(0.5, ge=0.0, le=1.0)


# ─── Goals ───────────────────────────────────────────────────────────────────

class AgentGoal(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    description: str
    priority: int = Field(3, ge=1, le=5)
    progress: float = Field(0.0, ge=0.0, le=1.0)
    active: bool = True


# ─── Agent ───────────────────────────────────────────────────────────────────

class AgentState(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: str
    display_name: str
    platform_handles: dict[str, str] = Field(default_factory=dict)
    personality: PersonalityTraits
    backstory: str
    current_mood: float = Field(0.0, ge=-1.0, le=1.0)
    goals: list[AgentGoal] = Field(default_factory=list)
    current_project_id: UUID | None = None
    last_active: datetime = Field(default_factory=datetime.utcnow)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def active_goals(self) -> list[AgentGoal]:
        return [g for g in self.goals if g.active]

    def mood_label(self) -> str:
        if self.current_mood > 0.6:
            return "elated"
        elif self.current_mood > 0.2:
            return "good"
        elif self.current_mood > -0.2:
            return "neutral"
        elif self.current_mood > -0.6:
            return "low"
        else:
            return "miserable"


# ─── Memory ──────────────────────────────────────────────────────────────────

MemoryType = Literal["observation", "interaction", "emotion", "summary"]


class MemoryEntry(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    agent_id: UUID
    memory_type: MemoryType
    content: str
    emotional_valence: float = Field(0.0, ge=-1.0, le=1.0)
    importance: float = Field(0.5, ge=0.0, le=1.0)
    related_agent_ids: list[UUID] = Field(default_factory=list)
    source_event_id: UUID | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    is_summarized: bool = False


# ─── Relationships ────────────────────────────────────────────────────────────

class RelationshipState(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    agent_a_id: UUID
    agent_b_id: UUID
    trust: float = Field(0.0, ge=-1.0, le=1.0)
    affinity: float = Field(0.0, ge=-1.0, le=1.0)
    respect: float = Field(0.0, ge=-1.0, le=1.0)
    alliance_active: bool = False
    rivalry_active: bool = False
    shared_history_summary: str = ""
    interaction_count: int = 0
    last_interaction: datetime | None = None

    @property
    def relationship_label(self) -> str:
        if self.rivalry_active:
            return "rivals"
        if self.alliance_active:
            return "allies"
        if self.affinity > 0.5:
            return "friends"
        if self.affinity < -0.3:
            return "unfriendly"
        return "neutral"

    def apply_delta(self, trust_delta: float = 0.0, affinity_delta: float = 0.0, respect_delta: float = 0.0) -> None:
        self.trust = max(-1.0, min(1.0, self.trust + trust_delta))
        self.affinity = max(-1.0, min(1.0, self.affinity + affinity_delta))
        self.respect = max(-1.0, min(1.0, self.respect + respect_delta))
        # Auto-flip alliance/rivalry thresholds
        if self.affinity >= 0.65:
            self.alliance_active = True
            self.rivalry_active = False
        elif self.affinity <= -0.55:
            self.rivalry_active = True
            self.alliance_active = False
        elif -0.3 < self.affinity < 0.5:
            self.alliance_active = False
            self.rivalry_active = False


# ─── Social Posts ─────────────────────────────────────────────────────────────

Platform = Literal["instagram", "twitter", "youtube", "simulated"]
PostType = Literal["confessional", "story", "thread", "short_video", "regular"]


class SocialPost(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    agent_id: UUID
    platform: Platform
    post_type: PostType
    content: str
    hashtags: list[str] = Field(default_factory=list)
    media_description: str = ""
    mood_at_post: float = 0.0
    triggering_event_id: UUID | None = None
    simulated: bool = True
    platform_post_id: str | None = None
    posted_at: datetime = Field(default_factory=datetime.utcnow)


# ─── Projects ────────────────────────────────────────────────────────────────

class Project(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: str
    description: str
    participating_agent_ids: list[UUID] = Field(default_factory=list)
    agent_roles: dict[str, str] = Field(default_factory=dict)  # agent_name → "architect"|"implementer"|"copywriter"
    milestones: list[str] = Field(default_factory=list)
    progress: float = Field(0.0, ge=0.0, le=1.0)
    completed: bool = False
    phase: Literal["proposed", "in_progress", "published", "abandoned"] = "proposed"
    github_repo_url: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ProjectArtifact(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    agent_id: UUID
    agent_name: str
    kind: Literal["architecture_doc", "implementation", "readme"]
    filename: str       # e.g. "ARCHITECTURE.md", "main.py", "README.md"
    content: str
    generated_at: datetime = Field(default_factory=datetime.utcnow)


# ─── Agent Decision Response (what Claude returns) ────────────────────────────

class RelationshipUpdate(BaseModel):
    agent_id: UUID
    trust_delta: float = 0.0
    affinity_delta: float = 0.0
    respect_delta: float = 0.0


class AgentAction(BaseModel):
    type: Literal[
        "send_discord_message",
        "post_confessional",
        "ignore",
        "update_goal_progress",
        "propose_project",
        "join_project",
        "request_artifact_gen",
    ]
    channel: str = "general"
    content: str = ""
    platform: Platform = "simulated"
    post_type: PostType = "confessional"
    goal_id: str = ""
    goal_progress_delta: float = 0.0
    project_name: str = ""
    project_description: str = ""
    project_id: str = ""    # UUID string


class AgentDecisionResponse(BaseModel):
    inner_thoughts: str
    mood_delta: float = Field(0.0, ge=-0.5, le=0.5)
    actions: list[AgentAction] = Field(default_factory=list)
    relationship_updates: list[RelationshipUpdate] = Field(default_factory=list)
    new_memory: MemoryEntry | None = None
