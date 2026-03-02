"""
AbstractSocialAdapter — the contract all social platform adapters must implement.

To add a new platform:
  1. Subclass AbstractSocialAdapter
  2. Implement post() and get_feed()
  3. Register the instance in orchestrator/simulation.py's _build_social_adapters()

The agent and world layers never import platform-specific code.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from uuid import UUID

from agents.schemas import SocialPost


class AbstractSocialAdapter(ABC):
    platform_name: str

    @abstractmethod
    async def post(self, post: SocialPost) -> SocialPost:
        """
        Publish the post. Return the post with platform_post_id filled in.
        Set post.simulated = False for real platforms.
        """
        ...

    @abstractmethod
    async def get_feed(self, agent_id: UUID, limit: int = 20) -> list[SocialPost]:
        """Return recent posts for the given agent on this platform."""
        ...
