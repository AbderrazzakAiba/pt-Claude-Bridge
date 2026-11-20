import shutil
import subprocess
from pathlib import Path

import pytest

JS_DIR = Path(__file__).parent / "js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("script", sorted(p.name for p in JS_DIR.glob("*.test.js")))
def test_extension_js(script):
    r = subprocess.run(["node", str(JS_DIR / script)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
