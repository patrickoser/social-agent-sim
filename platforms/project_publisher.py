"""
ArtifactGenerator — uses claude-haiku for cost-effective project file generation.
GitHubAdapter — publishes finished project artifacts to a GitHub repository.

Simulated by default. Set GITHUB_ENABLED=true + GITHUB_TOKEN to publish for real.
"""
from __future__ import annotations
import logging
from abc import ABC, abstractmethod
from uuid import UUID

import anthropic

from agents.prompts import (
    ARCHITECT_ARTIFACT_PROMPT,
    ARTIFACT_SYSTEM,
    COPYWRITER_ARTIFACT_PROMPT,
    IMPLEMENTER_ARTIFACT_PROMPT,
)
from agents.schemas import AgentState, Project, ProjectArtifact
from persistence.usage_tracker import BudgetExceededError, UsageTracker

logger = logging.getLogger(__name__)

# Role → artifact metadata
ROLE_KIND = {
    "architect":    "architecture_doc",
    "implementer":  "implementation",
    "copywriter":   "readme",
}
ROLE_FILENAME = {
    "architect":    "ARCHITECTURE.md",
    "implementer":  "main.py",
    "copywriter":   "README.md",
}


# ─── ArtifactGenerator ────────────────────────────────────────────────────────

class ArtifactGenerator:
    """Generates project files using Haiku (7x cheaper than Sonnet)."""

    def __init__(
        self,
        claude_client: anthropic.AsyncAnthropic,
        haiku_model: str,
        usage_tracker: UsageTracker | None = None,
    ):
        self._claude = claude_client
        self._model = haiku_model
        self._usage = usage_tracker

    async def generate_for_agent(
        self,
        agent: AgentState,
        project: Project,
        role: str,
        architecture_content: str = "",
    ) -> ProjectArtifact | None:
        """Generate one artifact for an agent's role on a project. Returns None on failure."""
        if self._usage and self._usage.is_over_budget():
            logger.debug(f"[ArtifactGenerator] Over budget — skipping for {agent.name}")
            return None

        kind = ROLE_KIND.get(role, "implementation")
        filename = ROLE_FILENAME.get(role, "main.py")
        system = ARTIFACT_SYSTEM.format(agent_name=agent.name)
        prompt = self._build_prompt(role, project, architecture_content, filename)

        try:
            response = await self._claude.messages.create(
                model=self._model,
                max_tokens=2048,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
            content = response.content[0].text.strip()

            if self._usage:
                try:
                    await self._usage.log(
                        agent.name, f"artifact_{kind}",
                        response.usage.input_tokens, response.usage.output_tokens,
                    )
                except BudgetExceededError:
                    logger.warning(f"[ArtifactGenerator] Budget hit for {agent.name}")
        except BudgetExceededError:
            return None
        except Exception as e:
            logger.error(f"[ArtifactGenerator] Failed for {agent.name}/{role}: {e}")
            return None

        logger.info(f"[ArtifactGenerator] {agent.name} generated {filename} for '{project.name}'")
        return ProjectArtifact(
            project_id=project.id,
            agent_id=agent.id,
            agent_name=agent.name,
            kind=kind,
            filename=filename,
            content=content,
        )

    def _build_prompt(self, role: str, project: Project, architecture_content: str, filename: str) -> str:
        if role == "architect":
            return ARCHITECT_ARTIFACT_PROMPT.format(
                project_name=project.name,
                project_description=project.description,
            )
        elif role == "implementer":
            return IMPLEMENTER_ARTIFACT_PROMPT.format(
                project_name=project.name,
                project_description=project.description,
                architecture_content=architecture_content or "(no architecture doc available yet)",
                filename=filename,
            )
        else:  # copywriter
            return COPYWRITER_ARTIFACT_PROMPT.format(
                project_name=project.name,
                project_description=project.description,
                architecture_content=architecture_content or "(no architecture doc available yet)",
            )


# ─── GitHub Adapters ──────────────────────────────────────────────────────────

class AbstractGitHubAdapter(ABC):
    @abstractmethod
    async def publish_project(
        self,
        project: Project,
        artifacts: list[ProjectArtifact],
        enable_pages: bool = False,
    ) -> str:
        """
        Publish all artifacts to a GitHub repository.
        Returns the repo URL (real or simulated).
        """
        ...


class SimulatedGitHubAdapter(AbstractGitHubAdapter):
    """Logs what would be published. No real API calls."""

    async def publish_project(
        self,
        project: Project,
        artifacts: list[ProjectArtifact],
        enable_pages: bool = False,
    ) -> str:
        from rich.console import Console
        from rich.panel import Panel

        console = Console()
        lines = [f"[bold]Project:[/bold] {project.name}", ""]
        for a in artifacts:
            lines.append(f"  [cyan]{a.filename}[/cyan] ({a.kind}) — {len(a.content)} chars  [dim]by {a.agent_name}[/dim]")
        if enable_pages:
            lines.append("\n  [yellow]GitHub Pages: would be enabled[/yellow]")

        console.print(Panel("\n".join(lines), title="[yellow]SIMULATED GitHub Publish[/yellow]", border_style="yellow"))

        slug = project.name.lower().replace(" ", "-").replace("_", "-")[:80]
        return f"https://github.com/simulated-org/{slug}"


class GitHubAdapter(AbstractGitHubAdapter):
    """Real GitHub adapter using PyGitHub. Wraps sync calls in asyncio.to_thread."""

    def __init__(self, github_token: str, github_org: str):
        self._token = github_token
        self._org = github_org

    async def publish_project(
        self,
        project: Project,
        artifacts: list[ProjectArtifact],
        enable_pages: bool = False,
    ) -> str:
        import asyncio
        return await asyncio.to_thread(self._publish_sync, project, artifacts, enable_pages)

    def _publish_sync(
        self,
        project: Project,
        artifacts: list[ProjectArtifact],
        enable_pages: bool,
    ) -> str:
        from github import Github, GithubException

        g = Github(self._token)
        slug = project.name.lower().replace(" ", "-").replace("_", "-")[:100]

        # Get or create the repo
        try:
            org = g.get_organization(self._org)
            repo = org.create_repo(
                name=slug,
                description=project.description[:255],
                private=False,
                auto_init=False,
            )
            logger.info(f"[GitHub] Created repo: {repo.html_url}")
        except GithubException:
            try:
                repo = g.get_organization(self._org).get_repo(slug)
                logger.info(f"[GitHub] Using existing repo: {repo.html_url}")
            except GithubException as e:
                # Fall back to user repo if org not found
                try:
                    user = g.get_user()
                    repo = user.create_repo(name=slug, description=project.description[:255], private=False)
                except GithubException as e2:
                    logger.error(f"[GitHub] Could not create repo: {e2}")
                    raise

        # Push each artifact
        for artifact in artifacts:
            try:
                repo.create_file(
                    path=artifact.filename,
                    message=f"Add {artifact.filename} [{artifact.agent_name}]",
                    content=artifact.content,
                )
                logger.info(f"[GitHub] Pushed {artifact.filename}")
            except GithubException as e:
                logger.warning(f"[GitHub] Could not push {artifact.filename}: {e}")

        # Enable GitHub Pages if requested and index.html exists
        if enable_pages:
            try:
                repo.enable_pages(source={"branch": "main", "path": "/"})
                logger.info(f"[GitHub] Pages enabled for {repo.html_url}")
            except GithubException as e:
                logger.warning(f"[GitHub] Could not enable Pages: {e}")

        return repo.html_url
