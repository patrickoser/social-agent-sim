"""
UsageTracker — logs every Claude API call and enforces an optional session token budget.

Usage budget: set MAX_TOKENS_PER_SESSION in .env to cap total tokens for a session.
When the budget is hit, the simulation pauses Claude calls (agents go silent)
but Discord/Discord bot stay connected so you can observe and gracefully stop.

Query usage from DB Browser or via MCP tool get_token_usage().
"""
from __future__ import annotations
import asyncio
import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from persistence.usage import TokenUsageRow

logger = logging.getLogger(__name__)


class BudgetExceededError(Exception):
    """Raised when the session token budget is hit."""
    pass


class UsageTracker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        session_id: str,
        max_tokens: int = 0,  # 0 = unlimited
    ):
        self._sf = session_factory
        self.session_id = session_id
        self.max_tokens = max_tokens
        self._session_total = 0  # in-process total, avoids DB query on every call

    async def log(
        self,
        agent_name: str,
        call_type: str,
        input_tokens: int,
        output_tokens: int,
    ) -> None:
        """Log a Claude API call. Raises BudgetExceededError if over limit."""
        total = input_tokens + output_tokens
        self._session_total += total

        async with self._sf() as session:
            row = TokenUsageRow(
                called_at=datetime.utcnow(),
                agent_name=agent_name,
                call_type=call_type,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                session_id=self.session_id,
            )
            session.add(row)
            await session.commit()

        logger.debug(
            f"[Usage] {agent_name}/{call_type}: "
            f"{input_tokens} in + {output_tokens} out = {total} tokens "
            f"(session total: {self._session_total:,})"
        )

        if self.max_tokens > 0 and self._session_total >= self.max_tokens:
            logger.warning(
                f"[Usage] Session budget of {self.max_tokens:,} tokens reached. "
                f"Agents will pause Claude calls. Stop the simulation when ready."
            )
            raise BudgetExceededError(
                f"Session token budget of {self.max_tokens:,} exceeded "
                f"(used: {self._session_total:,})"
            )

    def is_over_budget(self) -> bool:
        return self.max_tokens > 0 and self._session_total >= self.max_tokens

    async def session_summary(self) -> str:
        async with self._sf() as session:
            result = await session.execute(
                select(
                    func.count(TokenUsageRow.id),
                    func.sum(TokenUsageRow.input_tokens),
                    func.sum(TokenUsageRow.output_tokens),
                ).where(TokenUsageRow.session_id == self.session_id)
            )
            row = result.one()
            calls, total_in, total_out = row
            total_in = total_in or 0
            total_out = total_out or 0
            # Approximate cost at Sonnet 4.6 pricing
            cost = (total_in / 1_000_000 * 3.0) + (total_out / 1_000_000 * 15.0)
            return (
                f"Session {self.session_id[:8]}...\n"
                f"  API calls:     {calls}\n"
                f"  Input tokens:  {total_in:,}\n"
                f"  Output tokens: {total_out:,}\n"
                f"  Total tokens:  {total_in + total_out:,}\n"
                f"  Est. cost:     ~${cost:.4f} USD"
            )
