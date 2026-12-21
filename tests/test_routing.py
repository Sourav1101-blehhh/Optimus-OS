import pytest

from backend.core.routing import classify_task, get_semantic_route, is_code_request


@pytest.mark.parametrize("text, plugin", [
    ("open notepad", "app_launcher"),
    ("  Launch spotify", "app_launcher"),
    ("please start chrome", "app_launcher"),
    ("mute", "media_control"),
    ("volume up", "media_control"),
    ("screenshot", "screenshot"),
])
def test_fast_route_matches_commands_at_the_start(text, plugin):
    assert get_semantic_route(text) == plugin


@pytest.mark.parametrize("text", [
    "how do I start a python project",
    "what does open source mean",
    "can you take a screenshot and explain it",
    "restart my pc",
    "",
])
def test_fast_route_leaves_questions_to_the_llm(text):
    assert get_semantic_route(text) is None


@pytest.mark.parametrize("text, expected", [
    ("fix this python bug", True),
    ("write a c++ function", True),
    ("my digital camera", False),
    ("decode this message", False),
    ("what is the weather", False),
])
def test_is_code_request_uses_whole_words(text, expected):
    assert is_code_request(text) is expected


@pytest.mark.parametrize("text, expected", [
    ("debug my script", "CODE"),
    ("research electric cars and compare prices", "RESEARCH"),
    ("what is the weather in Bhubaneswar", "GENERAL"),
    ("explain black holes", "GENERAL"),
])
def test_classify_task(text, expected):
    assert classify_task(text) == expected
