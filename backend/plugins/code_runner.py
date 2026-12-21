import subprocess
import os
import sys

PLUGIN_METADATA = {
    "name": "code_runner",
    "description": (
        "Writes a Python script to a temporary file, executes it, and returns the output. "
        "Use this to run any custom code the user requests."
    ),
    "keywords": ["code", "run", "execute", "python", "script", "calculate", "compute", "program"],
}

# ---------------------------------------------------------------------------
# AST static check (used only when no Docker sandbox is available)
# ---------------------------------------------------------------------------
# This is a best-effort filter, not a real sandbox: the approval dialog is the
# real gate, and Docker is the real isolation. It blocks the obvious ways to
# touch the file system, network or interpreter internals while still letting
# normal scripts (including your own functions and classes) run.
import ast
import logging

logger = logging.getLogger(__name__)

_ALLOWED_MODULES = {
    "math", "cmath", "statistics", "decimal", "fractions", "datetime", "json", "re",
    "random", "itertools", "functools", "collections", "time", "uuid", "hashlib",
    "string", "textwrap", "heapq", "bisect", "dataclasses", "typing", "enum",
}
_BLOCKED_CALLS = {
    "eval", "exec", "compile", "open", "__import__", "getattr", "setattr", "delattr",
    "globals", "locals", "vars", "input", "breakpoint", "memoryview", "help",
}
_BLOCKED_NODES = (ast.Global, ast.Nonlocal)


def _static_scan(code: str) -> list[str]:
    """Returns a list of violation strings (empty means the code may run)."""
    violations = []
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        violations.append(f"SyntaxError: {e}")
        return violations
    
    for node in ast.walk(tree):
        if isinstance(node, _BLOCKED_NODES):
            violations.append(f"Blocked statement: {type(node).__name__}")
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
            names += [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            for name in names:
                if name.split(".")[0] not in _ALLOWED_MODULES:
                    violations.append(f"Blocked import: '{name.split('.')[0]}'")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _BLOCKED_CALLS:
                violations.append(f"Blocked call: '{node.func.id}()'")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            violations.append(f"Blocked dunder attribute: '{node.attr}'")
        elif isinstance(node, ast.Name) and node.id.startswith("__") and node.id != "__name__":
            violations.append(f"Blocked dunder name: '{node.id}'")

    if violations:
        logger.warning(f"code_runner.py blocking execution due to: {', '.join(violations)}")
        return violations
    return violations

async def execute(args: dict = None) -> str:
    if not args or "code" not in args:
        return "Error: No 'code' argument provided. Please supply the Python code to execute."

    code = args["code"]
    try:
        timeout = min(int(args.get("timeout", 10)), 60)
    except (ValueError, TypeError):
        timeout = 10
    approved = bool(args.get("_approved", False))

    # ── Gate: require explicit frontend approval ───────────────────────────
    if not approved:
        return f"__APPROVAL_REQUIRED__:{code}"

    # Route to Docker if available
    try:
        from backend.plugins.docker_runner import sandbox_runner
        if sandbox_runner.available:
            return await sandbox_runner.execute_code(code, timeout=timeout)
    except Exception as e:
        logger.warning(f"Docker sandbox failed, falling back to AST: {e}")

    # ── Gate: Static AST Analysis ──────────────────────────────────────────
    violations = _static_scan(code)
    if violations:
        v_list = ", ".join(violations)
        return (
            f"Error: Blocked by the safety check (no Docker sandbox available): {v_list}. "
            "Install and start Docker to run unrestricted code in an isolated container."
        )

    import uuid
    workspace = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scratch"))
    os.makedirs(workspace, exist_ok=True)
    script_path = os.path.join(workspace, f"_optimus_script_{uuid.uuid4().hex[:8]}.py")

    try:
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(code)

        # Map Windows path to WSL path
        drive, tail = os.path.splitdrive(script_path)
        wsl_script_path = f"/mnt/{drive[0].lower()}{tail.replace(os.sep, '/')}"

        import shutil
        creationflags = 0
        if sys.platform == "win32":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        if sys.platform == "win32" and shutil.which("wsl"):
            cmd = ["wsl", "-e", "python3", wsl_script_path]
        else:
            cmd = [sys.executable, script_path]

        # We keep the timeout which provides an execution time limit for security
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=workspace,
            creationflags=creationflags,
        )

        output = ""
        max_len = 10000
        if result.stdout:
            stdout_str = result.stdout[:max_len]
            if len(result.stdout) > max_len:
                stdout_str += "\n...[TRUNCATED]"
            output += f"STDOUT:\n{stdout_str}"
        if result.stderr:
            stderr_str = result.stderr[:max_len]
            if len(result.stderr) > max_len:
                stderr_str += "\n...[TRUNCATED]"
            output += f"\nSTDERR:\n{stderr_str}"
        if result.returncode != 0:
            output = f"Error: Script failed with exit code {result.returncode}\n{output}"

        return output.strip() or "(Script executed successfully with no output.)"

    except subprocess.TimeoutExpired:
        return f"Error: Script timed out after {timeout} seconds."
    except Exception as e:
        return f"Error running code: {e}"
    finally:
        # Cleanup the temp script
        try:
            if os.path.exists(script_path):
                os.remove(script_path)
        except Exception:
            pass
