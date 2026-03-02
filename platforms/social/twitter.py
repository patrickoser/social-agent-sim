"""
TwitterAdapter — STUB. Implement when TWITTER_ENABLED=true.
"""
from uuid import UUID
from agents.schemas import SocialPost
from platforms.social.base_social import AbstractSocialAdapter


class TwitterAdapter(AbstractSocialAdapter):
    platform_name = "twitter"

    def __init__(self, api_key: str, api_secret: str, access_token: str, access_secret: str):
        self._api_key = api_key
        self._api_secret = api_secret
        self._access_token = access_token
        self._access_secret = access_secret

    async def post(self, post: SocialPost) -> SocialPost:
        raise NotImplementedError("TwitterAdapter.post() not yet implemented. Set TWITTER_ENABLED=false.")

    async def get_feed(self, agent_id: UUID, limit: int = 20) -> list[SocialPost]:
        raise NotImplementedError("TwitterAdapter.get_feed() not yet implemented.")
