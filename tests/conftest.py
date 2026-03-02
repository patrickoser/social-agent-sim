"""
Shared pytest fixtures.
"""
import pytest
import asyncio
from uuid import uuid4
from agents.schemas import AgentState, PersonalityTraits


@pytest.fixture
def sample_agent() -> AgentState:
    return AgentState(
        id=uuid4(),
        name="test_agent",
        display_name="Test Agent",
        personality=PersonalityTraits(
            openness=0.7, conscientiousness=0.6, extraversion=0.5,
            agreeableness=0.5, neuroticism=0.4,
            ambition=0.6, drama_tendency=0.5, loyalty=0.5,
        ),
        backstory="A test agent for unit testing.",
        goals=[],
    )
