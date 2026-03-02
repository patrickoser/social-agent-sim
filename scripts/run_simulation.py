"""
Entry point for the simulation.

Usage:
    python -m scripts.run_simulation

Requires a .env file at c:\\Agents\\.env (copy from .env.example and fill in your keys).
"""
import asyncio
import logging
import sys
from pathlib import Path

# Ensure project root is on the path when running as __main__
sys.path.insert(0, str(Path(__file__).parent.parent))

from rich.logging import RichHandler
from rich.console import Console

from config.settings import get_settings
from orchestrator.simulation import SimulationOrchestrator

console = Console()


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )
    # Quiet noisy libraries
    logging.getLogger("discord").setLevel(logging.WARNING)
    logging.getLogger("anthropic").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.simulation_log_level)

    logger = logging.getLogger(__name__)
    logger.info("[bold green]Starting simulation...[/bold green]", extra={"markup": True})

    orchestrator = SimulationOrchestrator(settings)
    await orchestrator.initialize()
    await orchestrator.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]Simulation stopped by user.[/yellow]")
