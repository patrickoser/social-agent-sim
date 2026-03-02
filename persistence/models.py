"""
SQLAlchemy ORM table definitions.
All IDs are stored as TEXT (UUID strings) for SQLite compatibility.
JSON columns store serialized lists/dicts.
"""
from datetime import datetime
from sqlalchemy import (
    Boolean,
    Float,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from persistence.base import Base  # noqa: F401 — shared declarative base

# token_usage table is defined in persistence/usage.py and imported here
# so Base.metadata.create_all() picks it up in one place.
from persistence.usage import TokenUsageRow as _TokenUsageRow  # noqa: F401


class AgentRow(Base):
    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    platform_handles: Mapped[str] = mapped_column(Text, default="{}")   # JSON
    personality: Mapped[str] = mapped_column(Text, nullable=False)       # JSON
    backstory: Mapped[str] = mapped_column(Text, nullable=False)
    current_mood: Mapped[float] = mapped_column(Float, default=0.0)
    goals: Mapped[str] = mapped_column(Text, default="[]")               # JSON
    current_project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id"), nullable=True)
    last_active: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class MemoryRow(Base):
    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"), nullable=False)
    memory_type: Mapped[str] = mapped_column(String(32), nullable=False)  # observation/interaction/emotion/summary
    content: Mapped[str] = mapped_column(Text, nullable=False)
    emotional_valence: Mapped[float] = mapped_column(Float, default=0.0)
    importance: Mapped[float] = mapped_column(Float, default=0.5)
    related_agent_ids: Mapped[str] = mapped_column(Text, default="[]")   # JSON
    source_event_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    is_summarized: Mapped[bool] = mapped_column(Boolean, default=False)


class RelationshipRow(Base):
    __tablename__ = "relationships"
    __table_args__ = (UniqueConstraint("agent_a_id", "agent_b_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_a_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"), nullable=False)
    agent_b_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"), nullable=False)
    trust: Mapped[float] = mapped_column(Float, default=0.0)
    affinity: Mapped[float] = mapped_column(Float, default=0.0)
    respect: Mapped[float] = mapped_column(Float, default=0.0)
    alliance_active: Mapped[bool] = mapped_column(Boolean, default=False)
    rivalry_active: Mapped[bool] = mapped_column(Boolean, default=False)
    shared_history_summary: Mapped[str] = mapped_column(Text, default="")
    interaction_count: Mapped[int] = mapped_column(Integer, default=0)
    last_interaction: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class WorldEventRow(Base):
    __tablename__ = "world_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    actor_agent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    target_agent_ids: Mapped[str] = mapped_column(Text, default="[]")    # JSON
    channel: Mapped[str] = mapped_column(String(128), default="")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[str] = mapped_column(Text, default="{}")             # JSON
    public: Mapped[bool] = mapped_column(Boolean, default=True)


class SocialPostRow(Base):
    __tablename__ = "social_posts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    post_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    hashtags: Mapped[str] = mapped_column(Text, default="[]")            # JSON
    media_description: Mapped[str] = mapped_column(Text, default="")
    mood_at_post: Mapped[float] = mapped_column(Float, default=0.0)
    triggering_event_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    platform_post_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    posted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProjectRow(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    participating_agent_ids: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    agent_roles: Mapped[str] = mapped_column(Text, default="{}")              # JSON
    milestones: Mapped[str] = mapped_column(Text, default="[]")               # JSON
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    phase: Mapped[str] = mapped_column(String(32), default="proposed")
    github_repo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProjectArtifactRow(Base):
    __tablename__ = "project_artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    filename: Mapped[str] = mapped_column(String(256), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
