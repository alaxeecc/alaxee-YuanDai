"""离线复测网页试听成功、播放拒绝和结果未确认状态。"""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_voice_preview_ui():
    script = Path(__file__).parent / "e2e" / "voice_preview.mjs"
    result = subprocess.run(
        ["node", str(script)], capture_output=True, encoding="utf-8", timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stdout + result.stderr
