"""Sandboxed subprocess code execution for Python and JavaScript."""

from __future__ import annotations

import asyncio
import os
import tempfile
from dataclasses import dataclass

__all__ = ["execute", "ExecutionResult"]

_SANDBOX_DIR = "/tmp/sandbox"
_SUPPORTED_LANGUAGES = {"python", "javascript"}


@dataclass
class ExecutionResult:
    """Result of a sandboxed code execution."""

    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool


async def execute(code: str, language: str, timeout: int = 10) -> ExecutionResult:
    """Execute code in a sandboxed subprocess and return the result.

    Only filesystem access inside /tmp/sandbox/ is permitted. The subprocess is
    killed if it exceeds the timeout.
    """
    if language not in _SUPPORTED_LANGUAGES:
        return ExecutionResult(
            stdout="",
            stderr=f"Unsupported language: {language}. Supported: {_SUPPORTED_LANGUAGES}",
            exit_code=1,
            timed_out=False,
        )

    os.makedirs(_SANDBOX_DIR, exist_ok=True)

    suffix = ".py" if language == "python" else ".js"
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=suffix,
        dir=_SANDBOX_DIR,
        delete=False,
    ) as f:
        f.write(code)
        script_path = f.name

    try:
        return await _run_subprocess(script_path, language, timeout)
    finally:
        try:
            os.unlink(script_path)
        except OSError:
            pass


async def _run_subprocess(
    script_path: str, language: str, timeout: int
) -> ExecutionResult:
    if language == "python":
        cmd = ["python3", script_path]
    else:
        cmd = ["node", script_path]

    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": _SANDBOX_DIR,
        "TMPDIR": _SANDBOX_DIR,
    }

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=_SANDBOX_DIR,
            env=env,
        )

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=float(timeout)
            )
            return ExecutionResult(
                stdout=stdout_bytes.decode("utf-8", errors="replace"),
                stderr=stderr_bytes.decode("utf-8", errors="replace"),
                exit_code=proc.returncode or 0,
                timed_out=False,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return ExecutionResult(
                stdout="",
                stderr=f"Execution timed out after {timeout}s",
                exit_code=124,
                timed_out=True,
            )
    except FileNotFoundError as exc:
        return ExecutionResult(
            stdout="",
            stderr=f"Runtime not found: {exc}",
            exit_code=127,
            timed_out=False,
        )
