"""
MemoryManager — two-tier memory for each agent.

Tier 1: Working memory (in-process deque, last MAX_WORKING_MEMORY entries)
Tier 2: Long-term (SQLite via MemoryRepository)

Working memory is consulted on every decision (no DB query needed).
Long-term entries are periodically summarized by Claude to prevent unbounded growth.
"""
from __future__ import annotations
import asyncio
from collections import deque
from uuid import UUID

from agents.schemas import MemoryEntry
from persistence.repositories import MemoryRepository


MAX_WORKING_MEMORY = 50


class MemoryManager:
    def __init__(self, agent_id: UUID, memory_repo: MemoryRepository):
        self.agent_id = agent_id
        self._repo = memory_repo
        self._working: deque[MemoryEntry] = deque(maxlen=MAX_WORKING_MEMORY)
        self._lock = asyncio.Lock()

    async def load_from_db(self) -> None:
        """Populate working memory from DB on startup."""
        async with self._lock:
            entries = await self._repo.get_recent(self.agent_id, limit=MAX_WORKING_MEMORY)
            self._working = deque(reversed(entries), maxlen=MAX_WORKING_MEMORY)

    async def add(self, memory: MemoryEntry) -> None:
        """Add a new memory to working memory and persist it."""
        async with self._lock:
            self._working.append(memory)
        await self._repo.save(memory)

    def get_recent_working(self, limit: int = 20) -> list[MemoryEntry]:
        """Get the most recent entries from working memory (no DB hit)."""
        entries = list(self._working)
        return entries[-limit:]

    async def get_important(self, limit: int = 10) -> list[MemoryEntry]:
        """Get highest-importance memories from DB."""
        return await self._repo.get_important(self.agent_id, limit=limit)

    async def get_unsummarized(self, older_than_hours: int = 24) -> list[MemoryEntry]:
        return await self._repo.get_unsummarized(self.agent_id, older_than_hours=older_than_hours)

    async def mark_summarized(self, ids: list[UUID]) -> None:
        await self._repo.mark_as_summarized(ids)

    def format_for_prompt(self, entries: list[MemoryEntry]) -> str:
        """Format memory entries as a readable string for prompt injection."""
        if not entries:
            return "(no relevant memories)"
        lines = []
        for m in entries:
            valence = "+" if m.emotional_valence >= 0 else ""
            lines.append(f"[{m.memory_type}] {m.content} (emotion: {valence}{m.emotional_valence:.1f})")
        return "\n".join(lines)
