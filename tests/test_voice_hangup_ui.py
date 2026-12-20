"""在无浏览器、无麦克风和无网络的 Node 环境里复测正式网页的拨号流程。"""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_voice_hangup_ui():
    script = Path(__file__).parent / "e2e" / "voice_hangup.mjs"
    result = subprocess.run(
        ["node", str(script)], capture_output=True, encoding="utf-8", timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stdout + result.stderr
