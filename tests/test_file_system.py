import pytest

from backend.plugins import file_system


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    ws = tmp_path / "workspace"
    ws.mkdir()
    monkeypatch.setattr(file_system, "WORKSPACE_ROOT", ws.resolve())
    return ws


async def test_relative_paths_resolve_inside_workspace(workspace):
    result = await file_system.execute({"action": "write", "filepath": "notes.txt", "content": "hi", "_approved": True})
    assert "Wrote" in result
    assert (workspace / "notes.txt").read_text() == "hi"


async def test_write_needs_approval(workspace):
    result = await file_system.execute({"action": "write", "filepath": "notes.txt", "content": "hi"})
    assert result.startswith("__APPROVAL_REQUIRED__")
    assert not (workspace / "notes.txt").exists()


async def test_delete_needs_approval(workspace):
    (workspace / "keep.txt").write_text("x")
    result = await file_system.execute({"action": "delete", "filepath": "keep.txt"})
    assert result.startswith("__APPROVAL_REQUIRED__")
    assert (workspace / "keep.txt").exists()


async def test_reading_does_not_need_approval(workspace):
    (workspace / "a.txt").write_text("hello")
    result = await file_system.execute({"action": "read", "filepath": "a.txt"})
    assert "hello" in result


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd"])
async def test_paths_outside_workspace_are_refused(workspace, path):
    result = await file_system.execute({"action": "read", "filepath": path})
    assert result.startswith("Permission denied")


async def test_sibling_folder_with_same_prefix_is_refused(workspace):
    sibling = workspace.parent / "workspace-evil"
    sibling.mkdir()
    (sibling / "x.txt").write_text("secret")
    result = await file_system.execute({"action": "read", "filepath": str(sibling / "x.txt")})
    assert result.startswith("Permission denied")
