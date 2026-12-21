"""
docker_runner.py — Throwaway Docker sandbox for code_runner.

Not a plugin by itself (it has no PLUGIN_METADATA). code_runner imports
`sandbox_runner` and uses it whenever a Docker engine is reachable.

The code is passed in through an environment variable instead of being pasted
into a shell command, so quotes and newlines in the code can't break out of it.
"""
import asyncio
import logging

try:
    import docker
    DOCKER_AVAILABLE = True
except ImportError:
    docker = None
    DOCKER_AVAILABLE = False

logger = logging.getLogger("DockerRunner")

_IMAGES = {
    "python": "python:3.11-alpine",
    "js": "node:18-alpine",
    "sh": "alpine:latest",
}

_COMMANDS = {
    "python": ["python", "-c", "import os; exec(compile(os.environ['OPTIMUS_CODE'], '<optimus>', 'exec'))"],
    "js": ["node", "-e", "eval(process.env.OPTIMUS_CODE)"],
    "sh": ["sh", "-c", 'eval "$OPTIMUS_CODE"'],
}

_MAX_OUTPUT = 10000


class DockerSandbox:
    def __init__(self):
        self.available = DOCKER_AVAILABLE
        self.client = None
        if self.available:
            try:
                self.client = docker.from_env()
                self.client.ping()
            except Exception as e:
                logger.info(f"Docker engine not reachable, sandbox disabled: {e}")
                self.available = False

    def _run_sync(self, code: str, language: str, timeout: int) -> str:
        image = _IMAGES.get(language, _IMAGES["python"])
        command = _COMMANDS.get(language, _COMMANDS["python"])
        container = self.client.containers.run(
            image,
            command,
            environment={"OPTIMUS_CODE": code},
            detach=True,
            mem_limit="128m",
            cpu_quota=50000,
            network_disabled=True,
        )
        try:
            try:
                result = container.wait(timeout=timeout)
            except Exception:
                container.kill()
                return f"Error: Script timed out after {timeout} seconds."
            stdout = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8", "replace")
            exit_code = result.get("StatusCode", 0)
        finally:
            try:
                container.remove(force=True)
            except Exception:
                pass

        output = ""
        if stdout:
            output += f"STDOUT:\n{stdout[:_MAX_OUTPUT]}"
        if stderr:
            output += f"\nSTDERR:\n{stderr[:_MAX_OUTPUT]}"
        if exit_code != 0:
            output = f"Error: Container exited with code {exit_code}\n{output}"
        return output.strip() or "(Script executed successfully with no output.)"

    async def execute_code(self, code: str, language: str = "python", timeout: int = 10) -> str:
        if not self.available or not self.client:
            return "Error: Docker sandbox unavailable."
        try:
            return await asyncio.to_thread(self._run_sync, code, language, timeout)
        except Exception as e:
            return f"Error: Sandbox execution failed: {e}"


sandbox_runner = DockerSandbox()
