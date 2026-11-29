"""所有测试共用：后台的 mind 线程（她自己想下一件事、要不要主动说）不自动跑，免得抢走测试给假模型准备的回答。
要测它的地方手动调 think_once / share_once / mind_once。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import skills  # noqa: E402
from yuandai.server import AppState  # noqa: E402

AppState.MIND_EVERY = None
# 测试不读本机给其他 AI 工具装的技能（~/.agents/skills、~/.claude/skills），结果不随电脑变化
skills.default_external_dirs = lambda: []
# 测试不找本机代理（不扫 Clash 端口、不读系统代理），网络走测试自己给的假 transport
from yuandai.net import NET  # noqa: E402

NET.configure(mode="off")
NET.locked = True

# 接口用得怎么样的记录（api_health.py）：每个测试从空的开始，免得上一个测试里的“刚限流”让下一个测试跳过模型
import pytest  # noqa: E402

from yuandai import api_health  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_api_health():
    api_health.set_health(None)
    yield
    api_health.set_health(None)


# 本机语音识别：测试里不真去装 sherpa-onnx、下 240 MB 的模型（要测的地方自己调 local_stt._prepare 并给假的）
from yuandai import local_stt  # noqa: E402

PREPARED: list = []
if not hasattr(local_stt, "real_prepare"):
    local_stt.real_prepare = local_stt.prepare     # 要测真的那个时用它


def _fake_prepare(data_dir, *a, **k):
    PREPARED.append(str(data_dir))
    return local_stt.job()


local_stt.prepare = _fake_prepare
