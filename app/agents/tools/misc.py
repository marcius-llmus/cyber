from typing import Annotated

from pydantic import BaseModel, Field

from app.commons.tools import BaseToolSet


class QuestionItem(BaseModel):
    id: str
    prompt: str
    options: list[dict]  # id, label
    allow_multiple: bool = False


class MiscTools(BaseToolSet):
    """Miscellaneous tools."""

    spec_functions = ["task", "question", "code_search", "lsp"]

    async def task(
        self,
        description: Annotated[str, Field(description="Description of the task")],
        prompt: Annotated[str, Field(description="Task prompt")],
        subagent_type: Annotated[str, Field(description="Subagent type")],
    ) -> str:
        # Stub implementation
        return f"Task '{description}' scheduled for agent '{subagent_type}'."

    async def question(
        self,
        questions: Annotated[list[dict], Field(description="List of questions")],
    ) -> str:
        # Stub implementation
        return f"Questions asked: {len(questions)}"

    async def code_search(
        self,
        query: Annotated[str, Field(description="Search query")],
        tokens_num: Annotated[int, Field(description="Number of tokens")] = 5000,
    ) -> str:
        # Stub implementation
        return f"Code search for '{query}' (Stub)."

    async def lsp(
        self,
        operation: Annotated[str, Field(description="LSP operation")],
        file_path: Annotated[str, Field(description="File path")],
        line: Annotated[int, Field(description="Line number")],
        character: Annotated[int, Field(description="Character offset")],
    ) -> str:
        # Stub implementation
        return f"LSP operation '{operation}' on {file_path}:{line}:{character} (Stub)."
