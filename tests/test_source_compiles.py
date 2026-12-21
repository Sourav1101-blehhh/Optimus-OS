import compileall
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_every_python_file_compiles():
    assert compileall.compile_dir(os.path.join(ROOT, "backend"), quiet=1, force=True)
    for name in ("run_headless.py", "download_model.py", "download_vendor.py"):
        assert compileall.compile_file(os.path.join(ROOT, name), quiet=1, force=True)
