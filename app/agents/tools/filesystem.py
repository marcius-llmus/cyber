import os
import subprocess
from pathlib import Path
from typing import Annotated

from pydantic import Field

from app.commons.tools import BaseToolSet
from app.context.tools import LIST_FILES_PATH_DESCRIPTION


class FilesystemTools(BaseToolSet):
    """Tools for interacting with the filesystem."""

    spec_functions = ["list_files", "read_file", "write_file", "grep", "glob"]

    async def _assert_safe_path(self, path: Path):
        work_dir = await self._get_work_dir()
        try:
            path.resolve().relative_to(work_dir)
        except ValueError:
            root = work_dir.resolve()
            target = path.resolve()
            if not target.is_relative_to(root):
                raise ValueError(f"Access denied: {path} is outside the project root.")

    async def list_files(
            self,
            dir_path: Annotated[
                str,
                Field(description=LIST_FILES_PATH_DESCRIPTION),
            ] = ".",
    ) -> str:
        """
        Lists files and directories in the given path.

        USAGE:
        - Purpose: Use this ONLY to explore directory structure when the Repository Map is insufficient.
        - Search: Do NOT use this to search for code. Use the `grep` tool for code discovery.
        """
        try:
            if not self.session_id:
                return "Error: No active session ID."

            async with self.db.session() as session:
                fs_service = await build_filesystem_service(session)
                items = await fs_service.list_files(dir_path)
                return "\n".join(items) if items else "Directory is empty."

        except Exception as e:
            logger.error(f"FileTools.list_files failed: {e}", exc_info=True)
            return f"Error listing files: {str(e)}"

    async def read_file(
        self,
        file_path: Annotated[str, Field(description="Absolute path to file")],
        offset: Annotated[int | None, Field(description="Line offset")] = 0,
        limit: Annotated[int | None, Field(description="Line limit")] = 2000,
    ) -> str:
        path_obj = Path(file_path)
        if not path_obj.exists():
            return f"Error: File {file_path} does not exist."

        try:
            # Check for binary
            # Simplified binary check
            with open(path_obj, "rb") as f:
                chunk = f.read(1024)
                if b"\0" in chunk:
                    return f"Error: File {file_path} appears to be binary."

            with open(path_obj, encoding="utf-8", errors="replace") as f:
                lines = f.readlines()

            total_lines = len(lines)
            start = offset or 0
            end = min(start + (limit or 2000), total_lines)

            selected_lines = lines[start:end]

            # Format with line numbers: "   1| content"
            output = []
            for i, line in enumerate(selected_lines):
                line_num = start + i + 1
                output.append(f"{line_num:6}| {line.rstrip()}")

            result = "\n".join(output)
            if end < total_lines:
                result += f"\n\n(Truncated. Read {end-start} of {total_lines} lines. Use offset to read more.)"

            return result
        except Exception as e:
            return f"Error reading file: {e}"

    async def write_file(
        self,
        file_path: Annotated[str, Field(description="Absolute path to file")],
        content: Annotated[str, Field(description="Content to write")],
    ) -> str:
        path_obj = Path(file_path)
        try:
            path_obj.parent.mkdir(parents=True, exist_ok=True)
            path_obj.write_text(content, encoding="utf-8")
            return f"Successfully wrote to {file_path}"
        except Exception as e:
            return f"Error writing file: {e}"

    async def grep(
            self,
            search_pattern: Annotated[
                str | list[str],
                Field(description=GREP_PATTERN_DESCRIPTION),
            ],
            file_patterns: Annotated[
                list[str],
                Field(description=FILE_PATTERNS_DESCRIPTION),
            ] = None,
            ignore_case: Annotated[
                bool,
                Field(description=GREP_IGNORE_CASE_DESCRIPTION),
            ] = True,
    ) -> str:
        """
        Search for `search_pattern` inside files selected by `file_patterns` and return an
        AST-aware contextual excerpt around matches.

        WHAT IT DOES
        - `search_pattern` is a Python regular expression (regex) applied line-by-line.
          It may be provided as:
            - a single regex string, or
            - a list of regex strings (combined with OR by joining with '|').
        - `file_patterns` is a list of glob patterns (NOT regex) resolved relative to the active project root.
          Globs support recursive `**` and deep wildcard segments like `/**/`.
          If `file_patterns` is omitted/None, the search defaults to scanning the entire project (equivalent to ['.']).

        OUTPUT FORMAT
        The output is not limited to the exact matching line. It is produced by an AST-based context builder and
        includes surrounding code for readability and structure.
        - Lines prefixed with '█' are matching “lines of interest” (actual regex matches).
        - Lines prefixed with '│' are surrounding context.
        - '⋮' indicates omitted sections.

        Because context is included, unrelated functions/classes may appear in the output even if they did not match.
        To determine what truly matched, look for the '█' lines.

        FILE TYPE / LANGUAGE NOTE
        Context rendering relies on a language parser inferred from the file extension. Unsupported/unknown extensions
        may yield per-file errors such as “Unknown language for <file>”.

        ERROR HANDLING
        - Invalid regex patterns and per-file parsing errors do not crash the whole request. Instead, the output
          includes per-file “Error processing <file>: <error>” entries where applicable.
        - Output may be truncated if it exceeds the configured token limit.

        EXPLORATION WORKFLOW
        1. Search: Use `grep` to locate likely definitions/usages and get structured context.
        2. Locate: Extract the relevant file paths and sections from the output.
        3. Read: Use `read_files` to fetch the full file contents for detailed inspection/editing.
        """
        try:
            async with self.db.session() as session:
                search_service = await build_search_service(session)
                return await search_service.grep(
                    search_pattern,
                    file_patterns,
                    ignore_case,
                    token_limit=self.settings_snapshot.grep_token_limit,
                )
        except Exception as e:
            logger.error(f"SearchTools.grep failed: {e}", exc_info=True)
            return f"Error searching code: {str(e)}"

    async def glob(
        self,
        pattern: Annotated[str, Field(description="Glob pattern")],
        path: Annotated[str | None, Field(description="Directory to search")] = None,
    ) -> str:
        work_dir = await self._get_work_dir()
        search_path = path if path else str(work_dir)

        cmd = ["rg", "--files", "--glob", pattern, search_path]

        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode == 0:
                lines = result.stdout.strip().split("\n")
                if len(lines) > 200:
                    lines = lines[:200]
                    lines.append("...(truncated)")
                return "\n".join(lines)
            elif result.returncode == 1:
                return "No matches found."
            else:
                return f"Error running glob: {result.stderr}"
        except Exception as e:
            return f"Error: {e}"
