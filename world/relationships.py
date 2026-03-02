"""
RelationshipGraph — manages the web of relationships between all agents.
Provides convenient access to any pair's RelationshipState.
"""
from __future__ import annotations
from uuid import UUID

from agents.schemas import RelationshipState
from persistence.repositories import RelationshipRepository


class RelationshipGraph:
    def __init__(self, relationship_repo: RelationshipRepository):
        self._repo = relationship_repo

    async def get(self, agent_a: UUID, agent_b: UUID) -> RelationshipState:
        return await self._repo.get_or_create(agent_a, agent_b)

    async def update(
        self,
        agent_a: UUID,
        agent_b: UUID,
        trust_delta: float = 0.0,
        affinity_delta: float = 0.0,
        respect_delta: float = 0.0,
    ) -> RelationshipState:
        rel = await self._repo.get_or_create(agent_a, agent_b)
        rel.apply_delta(trust_delta, affinity_delta, respect_delta)
        rel.interaction_count += 1
        await self._repo.save(rel)
        return rel

    async def get_all_for_agent(self, agent_id: UUID) -> list[RelationshipState]:
        return await self._repo.get_all_for_agent(agent_id)

    async def get_all(self) -> list[RelationshipState]:
        return await self._repo.get_all()

    async def summary(self) -> str:
        """Human-readable overview of the full relationship graph."""
        rels = await self.get_all()
        if not rels:
            return "No relationships established yet."
        lines = []
        for r in sorted(rels, key=lambda x: abs(x.affinity), reverse=True):
            lines.append(
                f"{r.agent_a_id!s:.8} ↔ {r.agent_b_id!s:.8}: "
                f"{r.relationship_label} | trust {r.trust:+.2f} affinity {r.affinity:+.2f}"
            )
        return "\n".join(lines)
