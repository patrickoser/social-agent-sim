"""
DiscordAdapter — translates between discord.py events and WorldEvents.

Receives Discord messages → converts to WorldEvent → emits to WorldState.
Receives send_discord_message actions from agents → posts to Discord channels.

MVP: All agents share one bot account, messages are prefixed with [AgentName].
Path to one-bot-per-agent: manage multiple DISCORD_BOT_TOKEN_<name> in .env.
"""
from __future__ import annotations
import logging
from typing import Callable, Awaitable

import discord

from agents.schemas import AgentState
from world.events import WorldEvent

logger = logging.getLogger(__name__)


class DiscordAdapter(discord.Client):
    def __init__(
        self,
        on_discord_event: Callable[[WorldEvent], Awaitable[None]],
        guild_id: int,
    ):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.guilds = True
        super().__init__(intents=intents)

        self._on_discord_event = on_discord_event
        self._guild_id = guild_id

    async def on_ready(self) -> None:
        logger.info(f"[Discord] Connected as {self.user} (guild_id={self._guild_id})")
        # Emit an internal event so agents know the simulation is live
        event = WorldEvent(
            event_type="agent_joined",
            description="The simulation has started. All agents are now active.",
            channel="system",
            payload={"bot_name": str(self.user)},
        )
        await self._on_discord_event(event)

    async def on_message(self, message: discord.Message) -> None:
        # Ignore messages from the bot itself to prevent loops
        if message.author == self.user:
            return
        # Only process messages from the configured guild
        if not message.guild or message.guild.id != self._guild_id:
            return

        event = WorldEvent(
            event_type="agent_message_sent",
            description=f"{message.author.display_name} said: {message.content}",
            channel=message.channel.name,
            payload={
                "discord_message_id": str(message.id),
                "author_name": message.author.display_name,
                "author_id": str(message.author.id),
                "content": message.content,
            },
        )
        await self._on_discord_event(event)

    async def send_agent_message(self, channel_name: str, content: str, agent: AgentState) -> None:
        """Send a message on behalf of an agent."""
        guild = self.get_guild(self._guild_id)
        if not guild:
            logger.warning(f"[Discord] Guild {self._guild_id} not found")
            return

        channel = discord.utils.get(guild.text_channels, name=channel_name)
        if not channel:
            # Fall back to first available text channel
            channel = guild.text_channels[0] if guild.text_channels else None
        if not channel:
            logger.warning(f"[Discord] No channel named '{channel_name}' found")
            return

        formatted = f"**[{agent.display_name}]** {content}"
        try:
            await channel.send(formatted)
        except discord.Forbidden:
            logger.error(f"[Discord] Missing permission to send to #{channel_name}")
        except Exception as e:
            logger.error(f"[Discord] Failed to send message: {e}")
