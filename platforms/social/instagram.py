"""
InstagramAdapter — STUB. Implement when INSTAGRAM_ENABLED=true.
"""
from uuid import UUID
from agents.schemas import SocialPost
from platforms.social.base_social import AbstractSocialAdapter


class InstagramAdapter(AbstractSocialAdapter):
    platform_name = "instagram"

    def __init__(self, access_token: str):
        self._access_token = access_token

    async def post(self, post: SocialPost) -> SocialPost:
        raise NotImplementedError("InstagramAdapter.post() not yet implemented. Set INSTAGRAM_ENABLED=false.")

    async def get_feed(self, agent_id: UUID, limit: int = 20) -> list[SocialPost]:
        raise NotImplementedError("InstagramAdapter.get_feed() not yet implemented.")
