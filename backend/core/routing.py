"""
routing.py — Cheap, dependency-free message routing.

Kept separate from agent.py and main.py so it can be unit tested without
loading LLM clients, ChromaDB or the web server.
"""
from __future__ import annotations

import re
from typing import Optional

# ---------------------------------------------------------------------------
# Fast path: plain desktop commands that skip the LLM entirely.
# Only messages that START with one of these verbs match, so a question like
# "how do I start a project" still goes to the LLM.
# ---------------------------------------------------------------------------
FAST_ROUTES: dict[str, str] = {
    "open":       "app_launcher",
    "launch":     "app_launcher",
    "start":      "app_launcher",
    "volume":     "media_control",
    "mute":       "media_control",
    "unmute":     "media_control",
    "screenshot": "screenshot",
}

_FAST_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(rf"^\s*(?:please\s+)?{re.escape(kw)}\b", re.IGNORECASE), plugin)
    for kw, plugin in sorted(FAST_ROUTES.items(), key=lambda kv: len(kv[0]), reverse=True)
]


def get_semantic_route(text: str) -> Optional[str]:
    """Returns the plugin for a fast-path command, or None to use the LLM."""
    for pattern, plugin_name in _FAST_PATTERNS:
        if pattern.search(text or ""):
            return plugin_name
    return None


# ---------------------------------------------------------------------------
# Task type: which agent flow handles a message.
# ---------------------------------------------------------------------------
_CODE_PATTERN = re.compile(
    r"\b(code|python|script|debug|compile|javascript|typescript|react|html|css|java|"
    r"rust|golang|sql|git|bash|powershell|exception|traceback|refactor|"
    r"algorithm|bug|function|regex)\b|c\+\+|c#",
    re.IGNORECASE,
)

# Only explicit research asks get the research flow. Questions like
# "what is the weather" stay GENERAL so they can use tools and the cache.
_RESEARCH_PATTERN = re.compile(
    r"\b(research|investigate|write (?:me )?a report|deep dive|literature review|compare)\b",
    re.IGNORECASE,
)


def is_code_request(text: str) -> bool:
    """Word-boundary match, so "digital" no longer counts as "git"."""
    return bool(_CODE_PATTERN.search(text or ""))


def classify_task(text: str) -> str:
    if is_code_request(text):
        return "CODE"
    if _RESEARCH_PATTERN.search(text or ""):
        return "RESEARCH"
    return "GENERAL"
