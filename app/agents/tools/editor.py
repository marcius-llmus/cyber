from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field

from app.commons.tools import BaseToolSet


class EditOperation(BaseModel):
    old_string: str
    new_string: str
    replace_all: bool = False


class EditorTools(BaseToolSet):
    """Tools for editing files."""

    spec_functions = ["edit_file", "multi_edit_file"]

    async def edit_file(
        self,
        file_path: Annotated[str, Field(description="Absolute path to file")],
        old_string: Annotated[str, Field(description="Text to replace")],
        new_string: Annotated[str, Field(description="Replacement text")],
        replace_all: Annotated[bool, Field(description="Replace all occurrences")] = False,
    ) -> str:
        path_obj = Path(file_path)
        if not path_obj.exists():
            return f"Error: File {file_path} does not exist."

        try:
            content = path_obj.read_text(encoding="utf-8")
        except Exception as e:
            return f"Error reading file: {e}"

        if old_string not in content:
            # Attempt to handle whitespace mismatch slightly?
            # For now, strict match.
            return "Error: old_string not found in content."

        count = content.count(old_string)
        if count > 1 and not replace_all:
            return f"Error: old_string found {count} times. Provide more context or use replace_all=True."

        new_content = content.replace(old_string, new_string, -1 if replace_all else 1)

        try:
            path_obj.write_text(new_content, encoding="utf-8")
            return "Edit applied successfully."
        except Exception as e:
            return f"Error writing file: {e}"

    async def multi_edit_file(
        self,
        file_path: Annotated[str, Field(description="Absolute path to file")],
        edits: Annotated[list[EditOperation], Field(description="List of edits")],
    ) -> str:
        path_obj = Path(file_path)
        if not path_obj.exists():
            return f"Error: File {file_path} does not exist."

        try:
            content = path_obj.read_text(encoding="utf-8")
        except Exception as e:
            return f"Error reading file: {e}"

        # Apply edits sequentially in memory
        for i, edit in enumerate(edits):
            old = edit.old_string
            new = edit.new_string

            if old not in content:
                return f"Error at edit #{i+1}: old_string not found."

            if content.count(old) > 1 and not edit.replace_all:
                return f"Error at edit #{i+1}: old_string found multiple times."

            content = content.replace(old, new, -1 if edit.replace_all else 1)

        try:
            path_obj.write_text(content, encoding="utf-8")
            return f"Successfully applied {len(edits)} edits."
        except Exception as e:
            return f"Error writing file: {e}"
