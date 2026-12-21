"""
orchestrator.py — Routes a message to a specialised agent flow.

CODE      → a coder pass followed by a QA review pass
RESEARCH  → a structured research report
GENERAL   → the normal tool-using agent loop
"""
import logging
import re
from typing import AsyncIterator, Optional

from backend.core.agent import OptimusAgent, is_code_request

logger = logging.getLogger("OptimusOrchestrator")

# Only explicit research asks get the research flow. Questions like
# "what is the weather" stay GENERAL so they can use tools and the cache.
_RESEARCH_PATTERN = re.compile(
    r"\b(research|investigate|write (?:me )?a report|deep dive|literature review|compare)\b",
    re.IGNORECASE,
)


def classify_task(text: str) -> str:
    if is_code_request(text):
        return "CODE"
    if _RESEARCH_PATTERN.search(text or ""):
        return "RESEARCH"
    return "GENERAL"


class AgentOrchestrator:
    def __init__(self, base_agent: OptimusAgent):
        self.base_agent = base_agent

    async def _internal_stream(self, prompt: str, engine: str) -> AsyncIterator[str]:
        # Keyword arguments matter here: the second positional parameter of
        # process_message_stream is image_data, not engine.
        async for token in self.base_agent.process_message_stream(prompt, engine=engine, internal=True):
            yield token

    async def _llm_generate(self, prompt: str, engine: str) -> str:
        return "".join([t async for t in self._internal_stream(prompt, engine)])

    async def route_task_stream(
        self,
        user_msg: str,
        engine: str,
        image_data: Optional[str] = None,
        approved: bool = False,
    ) -> AsyncIterator[str]:
        # Images always go through the general loop, which knows how to send them.
        task_type = "GENERAL" if image_data else classify_task(user_msg)
        logger.info(f"Orchestrator routed task to: {task_type} Agent")

        if task_type == "GENERAL":
            async for token in self.base_agent.process_message_stream(
                user_msg, engine=engine, image_data=image_data, approved=approved
            ):
                yield token
            return

        runner = self._run_coder_agent_stream if task_type == "CODE" else self._run_research_agent_stream
        await self.base_agent._append_history("user", user_msg)
        full_response = ""
        async for token in runner(user_msg, engine):
            full_response += token
            yield token
        await self.base_agent._append_history("model", full_response)

    async def _run_coder_agent_stream(self, task: str, engine: str) -> AsyncIterator[str]:
        yield "**[CODER AGENT]**\n"
        code_prompt = f"Act as an expert software engineer. Write the code to solve this task: {task}"
        code = await self._llm_generate(code_prompt, engine)
        yield code + "\n\n"

        yield "**[QA AGENT]**\n"
        review_prompt = (
            "Act as a QA reviewer. Review this code for bugs or security flaws, "
            f"and give a short summary:\n\n{code}"
        )
        async for token in self._internal_stream(review_prompt, engine):
            yield token

    async def _run_research_agent_stream(self, task: str, engine: str) -> AsyncIterator[str]:
        yield "**[RESEARCH AGENT]**\n"
        research_prompt = f"Act as an expert researcher. Gather facts and structure a detailed report on: {task}"
        async for token in self._internal_stream(research_prompt, engine):
            yield token
