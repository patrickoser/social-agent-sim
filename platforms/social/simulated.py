"""
SimulatedSocialAdapter — writes posts to DB and prints them to the console.

This is the default adapter for all platforms until real API tokens are configured.
It never calls any external service.
"""
from __future__ import annotations
from uuid import UUID, uuid4

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from agents.schemas import SocialPost
from persistence.repositories import PostRepository
from platforms.social.base_social import AbstractSocialAdapter

console = Console()

PLATFORM_COLORS = {
    "instagram": "magenta",
    "twitter": "cyan",
    "youtube": "red",
    "simulated": "green",
}

PLATFORM_EMOJI = {
    "instagram": "📸",
    "twitter": "🐦",
    "youtube": "▶️",
    "simulated": "💬",
}


class SimulatedSocialAdapter(AbstractSocialAdapter):
    def __init__(self, platform_name: str, post_repo: PostRepository):
        self.platform_name = platform_name
        self._post_repo = post_repo

    async def post(self, post: SocialPost) -> SocialPost:
        post.simulated = True
        post.platform_post_id = f"sim_{uuid4().hex[:8]}"
        await self._post_repo.save(post)
        self._render(post)
        return post

    async def get_feed(self, agent_id: UUID, limit: int = 20) -> list[SocialPost]:
        return await self._post_repo.get_for_agent(agent_id, platform=self.platform_name, limit=limit)

    def _render(self, post: SocialPost) -> None:
        color = PLATFORM_COLORS.get(post.platform, "white")
        emoji = PLATFORM_EMOJI.get(post.platform, "📣")
        hashtags = " ".join(f"#{h}" for h in post.hashtags) if post.hashtags else ""

        body = Text()
        body.append(post.content, style="bold white")
        if hashtags:
            body.append(f"\n\n{hashtags}", style=f"dim {color}")
        if post.media_description:
            body.append(f"\n\n[media: {post.media_description}]", style="dim italic")

        mood_str = f"{post.mood_at_post:+.2f}"
        title = f"{emoji} [{post.platform.upper()}] {post.post_type.upper()}"
        subtitle = f"mood at post: {mood_str} · sim id: {post.platform_post_id}"

        console.print(
            Panel(
                body,
                title=title,
                subtitle=subtitle,
                border_style=color,
                padding=(1, 2),
            )
        )
