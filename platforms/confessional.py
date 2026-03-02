"""
ConfessionalGenerator — transforms an agent's experience into platform-appropriate social content.

Called when an agent decides to post (via AgentCore._execute_action with type="post_confessional").
Calls Claude with the agent's personality + event + platform style guide.
Returns a SocialPost ready for the adapter to publish.
"""
from __future__ import annotations
import json
import logging
from uuid import UUID

import anthropic

from agents.schemas import AgentState, MemoryEntry, SocialPost, Platform, PostType
from agents.prompts import CONFESSIONAL_PROMPT, CONFESSIONAL_SYSTEM, PLATFORM_STYLE_GUIDES
from agents.memory import MemoryManager
from persistence.usage_tracker import UsageTracker, BudgetExceededError
from world.events import WorldEvent

logger = logging.getLogger(__name__)


class ConfessionalGenerator:
    def __init__(
        self,
        claude_client: anthropic.AsyncAnthropic,
        claude_model: str,
        usage_tracker: UsageTracker | None = None,
    ):
        self._claude = claude_client
        self._model = claude_model
        self._usage = usage_tracker

    async def generate(
        self,
        agent: AgentState,
        triggering_event: WorldEvent,
        memory_manager: MemoryManager,
        platform: Platform,
        post_type: PostType,
    ) -> SocialPost | None:
        """Generate a social post. Returns None if generation fails."""
        recent_memories = memory_manager.get_recent_working(limit=5)
        recent_context = "\n".join(
            f"- {m.content}" for m in recent_memories
        ) or "(nothing notable recently)"

        style_guide = PLATFORM_STYLE_GUIDES.get(platform, PLATFORM_STYLE_GUIDES["simulated"])
        p = agent.personality

        system = CONFESSIONAL_SYSTEM.format(
            agent_name=agent.name,
            platform=platform,
        )
        prompt = CONFESSIONAL_PROMPT.format(
            agent_name=agent.name,
            display_name=agent.display_name,
            backstory=agent.backstory,
            drama_tendency=p.drama_tendency,
            loyalty=p.loyalty,
            extraversion=p.extraversion,
            neuroticism=p.neuroticism,
            openness=p.openness,
            mood_label=agent.mood_label(),
            current_mood=agent.current_mood,
            triggering_event_description=triggering_event.description,
            recent_context=recent_context,
            platform=platform,
            style_guide=style_guide,
            post_type=post_type,
        )

        if self._usage and self._usage.is_over_budget():
            return None

        try:
            response = await self._claude.messages.create(
                model=self._model,
                max_tokens=800,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = response.content[0].text.strip()
            parsed = self._parse_response(raw)
            if self._usage:
                try:
                    await self._usage.log(
                        agent.name, "confessional",
                        response.usage.input_tokens, response.usage.output_tokens,
                    )
                except BudgetExceededError:
                    logger.warning(f"[{agent.name}] Session budget hit during confessional")
        except BudgetExceededError:
            return None
        except Exception as e:
            logger.error(f"[ConfessionalGenerator] Claude call failed for {agent.name}: {e}")
            return None

        return SocialPost(
            agent_id=agent.id,
            platform=platform,
            post_type=post_type,
            content=parsed["content"],
            hashtags=parsed.get("hashtags", []),
            media_description=parsed.get("media_description", ""),
            mood_at_post=agent.current_mood,
            triggering_event_id=triggering_event.id,
        )

    def _parse_response(self, raw: str) -> dict:
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw.strip())
