import pytest

from backend.plugins import code_runner


def test_normal_code_with_own_functions_passes():
    code = "def square(x):\n    return x * x\n\nprint(square(4))\n"
    assert code_runner._static_scan(code) == []


@pytest.mark.parametrize("code", [
    "import os",
    "from subprocess import run",
    "open('x.txt', 'w')",
    "eval('1+1')",
    "getattr(int, '__subclasses__')",
    "().__class__",
])
def test_dangerous_code_is_flagged(code):
    assert code_runner._static_scan(code)


async def test_running_code_needs_approval():
    result = await code_runner.execute({"code": "print(1)"})
    assert result.startswith("__APPROVAL_REQUIRED__")
