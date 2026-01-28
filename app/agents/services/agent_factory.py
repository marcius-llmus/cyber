from llama_index.core.tools import BaseTool

from app.agents.services.agents_context import (
    AgentContextService,  # here we call directly as it is a local
)
from app.agents.tools.editor import EditorTools
from app.agents.tools.filesystem import FilesystemTools
from app.agents.tools.misc import MiscTools
from app.agents.tools.patch import PatcherTools
from app.coder.agent import CoderAgent
from app.core.db import sessionmanager
from app.core.enums import OperationalMode
from app.llms.enums import LLMModel
from app.llms.services import LLMService
from app.sessions.services import SessionService
from app.settings.schemas import AgentSettingsSnapshot


class AgentFactoryService:
    def __init__(
        self,
        llm_service: LLMService,
        session_service: SessionService,
        agent_context_service: AgentContextService,
    ):
        self.llm_service = llm_service
        self.session_service = session_service
        self.agent_context_service = agent_context_service

    async def build_agent(
        self,
        session_id: int,
        *,
        turn_id: str | None = None,
        settings_snapshot: AgentSettingsSnapshot,
    ) -> CoderAgent:

        # todo: same here.. this should be a snapshot.. I (((we))) have great plans for settings scopes \o/
        coder_settings = await self.llm_service.get_coding_llm()

        llm = await self.llm_service.get_client(
            model_name=LLMModel(coder_settings.model_name),
            temperature=settings_snapshot.coding_llm_temperature,
        )

        # todo: we shall refact to have per session project or what ever configs, which means that we must centralize
        #       configs. so later we can easily attach a setting snapshot for a flux to a project, or session or global.
        #       so we will keep it here, but AFTER WE START WORKING on scoped settings, this shall be moved
        #       -- also, it is safe to keep it as non snapshot for now as it is only set once and wont change in between
        operational_mode = await self.session_service.get_operational_mode(session_id)
        tools: list[BaseTool] = []

        # Read-only tools: CODING, ASK, PLANNER
        if operational_mode in [
            OperationalMode.CODING,
            OperationalMode.ASK,
            OperationalMode.PLANNER,
        ]:
            fs_tools = FilesystemTools(
                db=sessionmanager,
                settings_snapshot=settings_snapshot,
                session_id=session_id,
                turn_id=turn_id,
            )
            tools.extend(fs_tools.to_tool_list())

            misc_tools = MiscTools(
                db=sessionmanager,
                settings_snapshot=settings_snapshot,
                session_id=session_id,
                turn_id=turn_id,
            )
            tools.extend(misc_tools.to_tool_list())

        # Write/Edit tools: CODING only
        if operational_mode == OperationalMode.CODING:
            editor_tools = EditorTools(
                db=sessionmanager,
                settings_snapshot=settings_snapshot,
                session_id=session_id,
                turn_id=turn_id,
            )
            tools.extend(editor_tools.to_tool_list())

            patch_tools = PatchTools(
                db=sessionmanager,
                settings_snapshot=settings_snapshot,
                session_id=session_id,
                turn_id=turn_id,
            )
            tools.extend(patch_tools.to_tool_list())

        system_prompt = await self.agent_context_service.build_system_prompt(
            session_id,
            operational_mode=operational_mode,
            settings_snapshot=settings_snapshot,
        )

        return CoderAgent(tools=tools, llm=llm, system_prompt=system_prompt)
