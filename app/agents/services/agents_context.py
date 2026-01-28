import platform
from datetime import datetime

from app.agents.constants import (
    ACTIVE_CONTEXT_DESCRIPTION,
    AGENT_IDENTITY,
    ASK_IDENTITY,
    CHAT_IDENTITY,
    CODER_BEHAVIOR,
    EDITING_CONSTRAINTS,
    FINAL_ANSWER_GUIDELINES,
    FRONTEND_TASK_GUIDELINES,
    GIT_WORKSPACE_HYGIENE,
    PLANNER_IDENTITY,
    PROFESSIONAL_OBJECTIVITY,
    REPO_MAP_DESCRIPTION,
    SINGLE_SHOT_IDENTITY,
    TOOL_USAGE_RULES,
)  # No PROMPT_STRUCTURE_GUIDE - we use plain markdown now
from app.context.schemas import FileStatus
from app.context.services import CodebaseService, RepoMapService, WorkspaceService
from app.core.enums import OperationalMode
from app.projects.exceptions import ActiveProjectRequiredException
from app.projects.models import Project
from app.projects.services import ProjectService
from app.prompts.services import PromptService
from app.settings.schemas import AgentSettingsSnapshot


class AgentContextService:
    """
    Service responsible for assembling the context and system prompt for the Agent.
    It orchestrates the retrieval of the Repo Map (Tier 1) and Active File Content (Tier 2).

    Prompt Format follows OpenCode's pattern:
    - Plain text with markdown headers (# Section, ## Subsection)
    - Minimal XML only for specific elements:
      - <env> for environment info
      - <example> for examples
      - <files> for file context
      - <instructions> for custom user instructions
    """

    def __init__(
        self,
        repo_map_service: RepoMapService,
        workspace_service: WorkspaceService,
        codebase_service: CodebaseService,
        project_service: ProjectService,
        prompt_service: PromptService,
    ):
        self.repo_map_service = repo_map_service
        self.workspace_service = workspace_service
        self.codebase_service = codebase_service
        self.project_service = project_service
        self.prompt_service = prompt_service

    def _build_environment_section(self, project: Project) -> str:
        """Build the environment section with minimal XML, following OpenCode's pattern."""
        import os
        is_git_repo = os.path.isdir(os.path.join(project.path, ".git"))
        return "\n".join([
            "Here is some useful information about the environment you are running in:",
            "<env>",
            f"  Working directory: {project.path}",
            f"  Is directory a git repo: {'yes' if is_git_repo else 'no'}",
            f"  Platform: {platform.system().lower()}",
            f"  Today's date: {datetime.now().strftime('%A %b %d, %Y')}",
            "</env>",
        ])

    async def build_system_prompt(
        self,
        session_id: int,
        operational_mode: OperationalMode = OperationalMode.CODING,
        *,
        settings_snapshot: AgentSettingsSnapshot,
    ) -> str:
        project = await self.project_service.get_active_project()
        if not project:
            raise ActiveProjectRequiredException(
                "Active project required to build system prompt."
            )

        # Determine Identity and Rules based on Mode
        identity = AGENT_IDENTITY
        rules = TOOL_USAGE_RULES
        guidelines = CODER_BEHAVIOR

        if operational_mode == OperationalMode.ASK:
            identity = ASK_IDENTITY
            rules = TOOL_USAGE_RULES
            guidelines = CODER_BEHAVIOR

        if operational_mode == OperationalMode.PLANNER:
            identity = PLANNER_IDENTITY
            guidelines = CODER_BEHAVIOR
        elif operational_mode == OperationalMode.SINGLE_SHOT:
            identity = SINGLE_SHOT_IDENTITY
            rules = ""  # No tools in single shot
            guidelines = CODER_BEHAVIOR

        if operational_mode == OperationalMode.CHAT:
            identity = CHAT_IDENTITY
            rules = ""
            guidelines = ""

        # CHAT mode: minimal prompt, no context
        if operational_mode == OperationalMode.CHAT:
            return identity.strip()

        # For other modes, fetch context
        custom_instructions = await self._build_instructions_section(project.id)

        # fetch repo map (semi-stable)
        repo_map = await self.repo_map_service.generate_repo_map(
            session_id=session_id,
            include_active_content=False,
            token_limit=settings_snapshot.ast_token_limit,
        )

        # fetch active context (volatile)
        active_context = await self._build_active_context_section(session_id, project)

        # Build prompt using plain text with markdown headers (OpenCode style)
        parts = [
            # Identity section (plain text, no XML wrapper)
            identity.strip(),
            # Environment info (with <env> XML tag - OpenCode pattern)
            self._build_environment_section(project),
        ]

        # Add professional objectivity (plain text)
        parts.append(f"# Professional Objectivity\n{PROFESSIONAL_OBJECTIVITY.strip()}")

        if rules:
            parts.append(f"# Tool Usage Rules\n{rules.strip()}")

        if guidelines:
            parts.append(f"# Coding Guidelines\n{guidelines.strip()}")

        # Add core behavior sections for coding modes (plain markdown headers)
        if operational_mode in [OperationalMode.CODING, OperationalMode.ASK, OperationalMode.PLANNER]:
            parts.append(f"# Git and Workspace Hygiene\n{GIT_WORKSPACE_HYGIENE.strip()}")
            parts.append(f"# Editing Constraints\n{EDITING_CONSTRAINTS.strip()}")
            parts.append(f"# Frontend Guidelines\n{FRONTEND_TASK_GUIDELINES.strip()}")
            parts.append(f"# Final Answer Guidelines\n{FINAL_ANSWER_GUIDELINES.strip()}")

        # Custom instructions (with <instructions> tag for clarity)
        if custom_instructions:
            parts.append(f"# Custom Instructions\n{custom_instructions}")

        # Active context (with <files> tag - OpenCode pattern)
        if active_context:
            parts.append(f"# Active Context\n{ACTIVE_CONTEXT_DESCRIPTION.strip()}\n{active_context}")

        # Repository map (plain text)
        if repo_map:
            parts.append(f"# Repository Map\n{REPO_MAP_DESCRIPTION.strip()}\n\n{repo_map}")

        return "\n\n".join(parts)

    async def _build_active_context_section(self, session_id: int, project: Project) -> str:
        """Build active context using OpenCode's <files> pattern with minimal XML."""
        active_files = await self.workspace_service.get_active_context(session_id)
        if not active_files:
            return ""

        file_parts: list[str] = []
        for context_file in active_files:
            result = await self.codebase_service.read_file(
                project.path, context_file.file_path
            )
            if result.status == FileStatus.SUCCESS:
                # Use simple file block format (similar to OpenCode's pattern)
                file_parts.append(
                    f"File: {context_file.file_path}\n```\n{result.content}\n```"
                )

        if not file_parts:
            return ""

        return "<files>\n" + "\n\n".join(file_parts) + "\n</files>"

    async def _build_instructions_section(self, project_id: int) -> str:
        """Build custom instructions using OpenCode's pattern."""
        # todo: later down the road we could make prompts by session no matter the project
        #       and allow user to clone current session so independent prompts but cloned
        prompts = await self.prompt_service.get_active_prompts(project_id)
        if not prompts:
            return ""

        # Use simple format with instruction headers (no heavy XML)
        instructions = []
        for p in prompts:
            instructions.append(f"## {p.name}\n{p.content}")

        return "\n\n".join(instructions)
