"""Plugins that act for the user must ask first."""
import pytest

from backend.plugins import smart_home, terminal


async def test_terminal_needs_approval():
    result = await terminal.execute({"command": "echo hi"})
    assert result.startswith("__APPROVAL_REQUIRED__")


async def test_smart_home_needs_approval(monkeypatch):
    monkeypatch.setenv("HASS_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("HASS_LONG_LIVED_ACCESS_TOKEN", "test")
    result = await smart_home.execute({"action": "turn_on", "entity_id": "light.desk"})
    assert result.startswith("__APPROVAL_REQUIRED__")


async def test_sending_email_needs_approval():
    google_mail = pytest.importorskip("backend.plugins.google_mail")
    result = await google_mail.execute({"action": "send", "to": "a@example.com", "body": "hi"})
    assert result.startswith("__APPROVAL_REQUIRED__")
