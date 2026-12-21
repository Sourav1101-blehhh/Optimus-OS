"""
daemon.py — Proactive background checks (currently: urgent email every 15 min).

Jobs are added to the single shared APScheduler owned by core/scheduler.py,
and alerts go out through the broadcast function main.py registers there.
This module deliberately does not import backend.main, which caused a
circular import (and a second copy of the app) when started other ways.
"""
import logging

from backend.core.scheduler import optimus_scheduler

logger = logging.getLogger("ProactiveDaemon")

_EMAIL_CHECK_MINUTES = 15


async def proactive_email_check():
    if not optimus_scheduler.has_listeners():
        return  # Nobody is looking at the dashboard

    logger.info("Running proactive email check...")
    try:
        from backend.core.agent import OptimusAgent
        agent = OptimusAgent()
        try:
            prompt = (
                "Read my recent unread emails. If there are any urgent or highly important emails, "
                "summarize them briefly. If there are NO urgent emails, output EXACTLY the phrase 'NO_ACTION_NEEDED'."
            )
            full_response = ""
            async for token in agent.process_message_stream(prompt, internal=True, max_depth=3):
                full_response += token
        finally:
            await agent.close()

        full_response = full_response.strip()
        if full_response and "NO_ACTION_NEEDED" not in full_response:
            logger.info("Proactive email check found urgent messages. Pushing to UI.")
            await optimus_scheduler.broadcast({
                "type": "chat",
                "data": f"🔔 **Proactive Alert (Email):**\n\n{full_response}",
            })
    except Exception as e:
        logger.error(f"Proactive email check failed: {e}")


def start_daemons():
    optimus_scheduler.scheduler.add_job(
        proactive_email_check, "interval", minutes=_EMAIL_CHECK_MINUTES,
        id="proactive_email_check", replace_existing=True,
    )
    logger.info(f"Proactive email check armed (every {_EMAIL_CHECK_MINUTES} min).")
