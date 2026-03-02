"""
Repository classes — all database access lives here.
Business logic in agents/ and world/ never imports SQLAlchemy directly.
"""
from __future__ import annotations
import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update, desc
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents.schemas import (
    AgentGoal,
    AgentState,
    MemoryEntry,
    PersonalityTraits,
    Project,
    ProjectArtifact,
    RelationshipState,
    SocialPost,
)
from persistence.models import (
    AgentRow,
    MemoryRow,
    ProjectArtifactRow,
    ProjectRow,
    RelationshipRow,
    SocialPostRow,
    WorldEventRow,
)
from world.events import WorldEvent


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _uuid(v) -> str:
    return str(v) if v is not None else None


def _parse_uuid(v: str | None) -> UUID | None:
    return UUID(v) if v else None


# ─── AgentRepository ─────────────────────────────────────────────────────────

class AgentRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    def _row_to_state(self, row: AgentRow) -> AgentState:
        return AgentState(
            id=UUID(row.id),
            name=row.name,
            display_name=row.display_name,
            platform_handles=json.loads(row.platform_handles),
            personality=PersonalityTraits(**json.loads(row.personality)),
            backstory=row.backstory,
            current_mood=row.current_mood,
            goals=[AgentGoal(**g) for g in json.loads(row.goals)],
            current_project_id=_parse_uuid(row.current_project_id),
            last_active=row.last_active,
            created_at=row.created_at,
        )

    async def save(self, agent: AgentState) -> None:
        async with self._sf() as session:
            existing = await session.get(AgentRow, _uuid(agent.id))
            goals_json = json.dumps([g.model_dump(mode="json") for g in agent.goals])
            if existing:
                existing.display_name = agent.display_name
                existing.platform_handles = json.dumps(agent.platform_handles)
                existing.personality = json.dumps(agent.personality.model_dump())
                existing.backstory = agent.backstory
                existing.current_mood = agent.current_mood
                existing.goals = goals_json
                existing.current_project_id = _uuid(agent.current_project_id)
                existing.last_active = datetime.utcnow()
            else:
                row = AgentRow(
                    id=_uuid(agent.id),
                    name=agent.name,
                    display_name=agent.display_name,
                    platform_handles=json.dumps(agent.platform_handles),
                    personality=json.dumps(agent.personality.model_dump()),
                    backstory=agent.backstory,
                    current_mood=agent.current_mood,
                    goals=goals_json,
                    current_project_id=_uuid(agent.current_project_id),
                    last_active=agent.last_active,
                    created_at=agent.created_at,
                )
                session.add(row)
            await session.commit()

    async def get_by_name(self, name: str) -> AgentState | None:
        async with self._sf() as session:
            result = await session.execute(select(AgentRow).where(AgentRow.name == name))
            row = result.scalar_one_or_none()
            return self._row_to_state(row) if row else None

    async def get_by_id(self, agent_id: UUID) -> AgentState | None:
        async with self._sf() as session:
            row = await session.get(AgentRow, _uuid(agent_id))
            return self._row_to_state(row) if row else None

    async def list_all(self) -> list[AgentState]:
        async with self._sf() as session:
            result = await session.execute(select(AgentRow))
            return [self._row_to_state(r) for r in result.scalars()]


# ─── MemoryRepository ─────────────────────────────────────────────────────────

class MemoryRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    def _row_to_entry(self, row: MemoryRow) -> MemoryEntry:
        return MemoryEntry(
            id=UUID(row.id),
            agent_id=UUID(row.agent_id),
            memory_type=row.memory_type,
            content=row.content,
            emotional_valence=row.emotional_valence,
            importance=row.importance,
            related_agent_ids=[UUID(x) for x in json.loads(row.related_agent_ids)],
            source_event_id=_parse_uuid(row.source_event_id),
            created_at=row.created_at,
            is_summarized=row.is_summarized,
        )

    async def save(self, memory: MemoryEntry) -> None:
        async with self._sf() as session:
            row = MemoryRow(
                id=_uuid(memory.id),
                agent_id=_uuid(memory.agent_id),
                memory_type=memory.memory_type,
                content=memory.content,
                emotional_valence=memory.emotional_valence,
                importance=memory.importance,
                related_agent_ids=json.dumps([str(x) for x in memory.related_agent_ids]),
                source_event_id=_uuid(memory.source_event_id),
                created_at=memory.created_at,
                is_summarized=memory.is_summarized,
            )
            session.add(row)
            await session.commit()

    async def get_recent(self, agent_id: UUID, limit: int = 20) -> list[MemoryEntry]:
        async with self._sf() as session:
            result = await session.execute(
                select(MemoryRow)
                .where(MemoryRow.agent_id == _uuid(agent_id))
                .order_by(desc(MemoryRow.created_at))
                .limit(limit)
            )
            return [self._row_to_entry(r) for r in result.scalars()]

    async def get_important(self, agent_id: UUID, limit: int = 10) -> list[MemoryEntry]:
        async with self._sf() as session:
            result = await session.execute(
                select(MemoryRow)
                .where(MemoryRow.agent_id == _uuid(agent_id))
                .order_by(desc(MemoryRow.importance), desc(MemoryRow.created_at))
                .limit(limit)
            )
            return [self._row_to_entry(r) for r in result.scalars()]

    async def get_unsummarized(self, agent_id: UUID, older_than_hours: int = 24) -> list[MemoryEntry]:
        cutoff = datetime.utcnow() - timedelta(hours=older_than_hours)
        async with self._sf() as session:
            result = await session.execute(
                select(MemoryRow)
                .where(
                    MemoryRow.agent_id == _uuid(agent_id),
                    MemoryRow.is_summarized == False,
                    MemoryRow.created_at < cutoff,
                    MemoryRow.memory_type != "summary",
                )
                .order_by(MemoryRow.created_at)
            )
            return [self._row_to_entry(r) for r in result.scalars()]

    async def mark_as_summarized(self, ids: list[UUID]) -> None:
        async with self._sf() as session:
            await session.execute(
                update(MemoryRow)
                .where(MemoryRow.id.in_([_uuid(i) for i in ids]))
                .values(is_summarized=True)
            )
            await session.commit()


# ─── RelationshipRepository ───────────────────────────────────────────────────

class RelationshipRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    def _row_to_state(self, row: RelationshipRow) -> RelationshipState:
        return RelationshipState(
            id=UUID(row.id),
            agent_a_id=UUID(row.agent_a_id),
            agent_b_id=UUID(row.agent_b_id),
            trust=row.trust,
            affinity=row.affinity,
            respect=row.respect,
            alliance_active=row.alliance_active,
            rivalry_active=row.rivalry_active,
            shared_history_summary=row.shared_history_summary,
            interaction_count=row.interaction_count,
            last_interaction=row.last_interaction,
        )

    async def get_or_create(self, agent_a_id: UUID, agent_b_id: UUID) -> RelationshipState:
        # Normalize order so (a,b) and (b,a) map to the same row
        a, b = sorted([_uuid(agent_a_id), _uuid(agent_b_id)])
        async with self._sf() as session:
            result = await session.execute(
                select(RelationshipRow)
                .where(RelationshipRow.agent_a_id == a, RelationshipRow.agent_b_id == b)
            )
            row = result.scalar_one_or_none()
            if not row:
                row = RelationshipRow(
                    id=str(uuid4()),
                    agent_a_id=a,
                    agent_b_id=b,
                )
                session.add(row)
                await session.commit()
            return self._row_to_state(row)

    async def save(self, rel: RelationshipState) -> None:
        a, b = sorted([_uuid(rel.agent_a_id), _uuid(rel.agent_b_id)])
        async with self._sf() as session:
            result = await session.execute(
                select(RelationshipRow).where(RelationshipRow.agent_a_id == a, RelationshipRow.agent_b_id == b)
            )
            row = result.scalar_one_or_none()
            if row:
                row.trust = rel.trust
                row.affinity = rel.affinity
                row.respect = rel.respect
                row.alliance_active = rel.alliance_active
                row.rivalry_active = rel.rivalry_active
                row.shared_history_summary = rel.shared_history_summary
                row.interaction_count = rel.interaction_count
                row.last_interaction = rel.last_interaction or datetime.utcnow()
                await session.commit()

    async def get_all_for_agent(self, agent_id: UUID) -> list[RelationshipState]:
        aid = _uuid(agent_id)
        async with self._sf() as session:
            result = await session.execute(
                select(RelationshipRow).where(
                    (RelationshipRow.agent_a_id == aid) | (RelationshipRow.agent_b_id == aid)
                )
            )
            return [self._row_to_state(r) for r in result.scalars()]

    async def get_all(self) -> list[RelationshipState]:
        async with self._sf() as session:
            result = await session.execute(select(RelationshipRow))
            return [self._row_to_state(r) for r in result.scalars()]


# ─── WorldEventRepository ─────────────────────────────────────────────────────

class EventRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    async def save(self, event: WorldEvent) -> None:
        async with self._sf() as session:
            row = WorldEventRow(
                id=_uuid(event.id),
                event_type=event.event_type,
                timestamp=event.timestamp,
                actor_agent_id=_uuid(event.actor_agent_id),
                target_agent_ids=json.dumps([str(x) for x in event.target_agent_ids]),
                channel=event.channel,
                description=event.description,
                payload=json.dumps(event.payload),
                public=event.public,
            )
            session.add(row)
            await session.commit()

    async def get_recent(self, limit: int = 50) -> list[WorldEvent]:
        async with self._sf() as session:
            result = await session.execute(
                select(WorldEventRow).order_by(desc(WorldEventRow.timestamp)).limit(limit)
            )
            rows = result.scalars().all()
            events = []
            for r in rows:
                events.append(WorldEvent(
                    id=UUID(r.id),
                    event_type=r.event_type,
                    timestamp=r.timestamp,
                    actor_agent_id=_parse_uuid(r.actor_agent_id),
                    target_agent_ids=[UUID(x) for x in json.loads(r.target_agent_ids)],
                    channel=r.channel,
                    description=r.description,
                    payload=json.loads(r.payload),
                    public=r.public,
                ))
            return events


# ─── SocialPostRepository ─────────────────────────────────────────────────────

class PostRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    def _row_to_post(self, row: SocialPostRow) -> SocialPost:
        return SocialPost(
            id=UUID(row.id),
            agent_id=UUID(row.agent_id),
            platform=row.platform,
            post_type=row.post_type,
            content=row.content,
            hashtags=json.loads(row.hashtags),
            media_description=row.media_description,
            mood_at_post=row.mood_at_post,
            triggering_event_id=_parse_uuid(row.triggering_event_id),
            simulated=row.simulated,
            platform_post_id=row.platform_post_id,
            posted_at=row.posted_at,
        )

    async def save(self, post: SocialPost) -> None:
        async with self._sf() as session:
            row = SocialPostRow(
                id=_uuid(post.id),
                agent_id=_uuid(post.agent_id),
                platform=post.platform,
                post_type=post.post_type,
                content=post.content,
                hashtags=json.dumps(post.hashtags),
                media_description=post.media_description,
                mood_at_post=post.mood_at_post,
                triggering_event_id=_uuid(post.triggering_event_id),
                simulated=post.simulated,
                platform_post_id=post.platform_post_id,
                posted_at=post.posted_at,
            )
            session.add(row)
            await session.commit()

    async def get_for_agent(self, agent_id: UUID, platform: str | None = None, limit: int = 20) -> list[SocialPost]:
        async with self._sf() as session:
            q = select(SocialPostRow).where(SocialPostRow.agent_id == _uuid(agent_id))
            if platform:
                q = q.where(SocialPostRow.platform == platform)
            q = q.order_by(desc(SocialPostRow.posted_at)).limit(limit)
            result = await session.execute(q)
            return [self._row_to_post(r) for r in result.scalars()]

    async def get_all(self, limit: int = 50) -> list[SocialPost]:
        async with self._sf() as session:
            result = await session.execute(
                select(SocialPostRow).order_by(desc(SocialPostRow.posted_at)).limit(limit)
            )
            return [self._row_to_post(r) for r in result.scalars()]


# ─── ProjectRepository ────────────────────────────────────────────────────────

class ProjectRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    def _row_to_project(self, row: ProjectRow) -> Project:
        return Project(
            id=UUID(row.id),
            name=row.name,
            description=row.description,
            participating_agent_ids=[UUID(x) for x in json.loads(row.participating_agent_ids)],
            agent_roles=json.loads(row.agent_roles),
            milestones=json.loads(row.milestones),
            progress=row.progress,
            completed=row.completed,
            phase=row.phase,
            github_repo_url=row.github_repo_url,
            created_at=row.created_at,
        )

    def _row_to_artifact(self, row: ProjectArtifactRow) -> ProjectArtifact:
        return ProjectArtifact(
            id=UUID(row.id),
            project_id=UUID(row.project_id),
            agent_id=UUID(row.agent_id),
            agent_name=row.agent_name,
            kind=row.kind,
            filename=row.filename,
            content=row.content,
            generated_at=row.generated_at,
        )

    async def save_project(self, project: Project) -> None:
        async with self._sf() as session:
            existing = await session.get(ProjectRow, _uuid(project.id))
            if existing:
                existing.name = project.name
                existing.description = project.description
                existing.participating_agent_ids = json.dumps([str(x) for x in project.participating_agent_ids])
                existing.agent_roles = json.dumps(project.agent_roles)
                existing.milestones = json.dumps(project.milestones)
                existing.progress = project.progress
                existing.completed = project.completed
                existing.phase = project.phase
                existing.github_repo_url = project.github_repo_url
            else:
                row = ProjectRow(
                    id=_uuid(project.id),
                    name=project.name,
                    description=project.description,
                    participating_agent_ids=json.dumps([str(x) for x in project.participating_agent_ids]),
                    agent_roles=json.dumps(project.agent_roles),
                    milestones=json.dumps(project.milestones),
                    progress=project.progress,
                    completed=project.completed,
                    phase=project.phase,
                    github_repo_url=project.github_repo_url,
                    created_at=project.created_at,
                )
                session.add(row)
            await session.commit()

    async def get_project(self, project_id: UUID) -> Project | None:
        async with self._sf() as session:
            row = await session.get(ProjectRow, _uuid(project_id))
            return self._row_to_project(row) if row else None

    async def list_projects(self, active_only: bool = False) -> list[Project]:
        async with self._sf() as session:
            q = select(ProjectRow).order_by(desc(ProjectRow.created_at))
            if active_only:
                q = q.where(ProjectRow.completed == False)
            result = await session.execute(q)
            return [self._row_to_project(r) for r in result.scalars()]

    async def save_artifact(self, artifact: ProjectArtifact) -> None:
        async with self._sf() as session:
            row = ProjectArtifactRow(
                id=_uuid(artifact.id),
                project_id=_uuid(artifact.project_id),
                agent_id=_uuid(artifact.agent_id),
                agent_name=artifact.agent_name,
                kind=artifact.kind,
                filename=artifact.filename,
                content=artifact.content,
                generated_at=artifact.generated_at,
            )
            session.add(row)
            await session.commit()

    async def get_artifacts_for_project(self, project_id: UUID) -> list[ProjectArtifact]:
        async with self._sf() as session:
            result = await session.execute(
                select(ProjectArtifactRow)
                .where(ProjectArtifactRow.project_id == _uuid(project_id))
                .order_by(ProjectArtifactRow.generated_at)
            )
            return [self._row_to_artifact(r) for r in result.scalars()]
