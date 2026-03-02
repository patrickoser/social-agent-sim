"""
YouTubeAdapter — STUB. Implement when YOUTUBE_ENABLED=true.
"""
from uuid import UUID
from agents.schemas import SocialPost
from platforms.social.base_social import AbstractSocialAdapter


class YouTubeAdapter(AbstractSocialAdapter):
    platform_name = "youtube"

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def post(self, post: SocialPost) -> SocialPost:
        raise NotImplementedError("YouTubeAdapter.post() not yet implemented. Set YOUTUBE_ENABLED=false.")

    async def get_feed(self, agent_id: UUID, limit: int = 20) -> list[SocialPost]:
        raise NotImplementedError("YouTubeAdapter.get_feed() not yet implemented.")
