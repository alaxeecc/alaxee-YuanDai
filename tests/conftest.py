"""所有测试共用：后台的 mind 线程（她自己想下一件事、要不要主动说）不自动跑，免得抢走测试给假模型准备的回答。
要测它的地方手动调 think_once / share_once / mind_once。"""
import os
import sys
import tempfile
from pathlib import Path

# 测试绝不碰他真的数据（Windows 上默认在 %LOCALAPPDATA%\YuanDai\data，见 paths.py）：放到临时文件夹，也不搬家
os.environ["YUANDAI_HOME"] = tempfile.mkdtemp(prefix="yuandai-test-home-")
# 备份（keepsafe.py）也一样：不然空的临时 data 会把 %LOCALAPPDATA%\YuanDai\backup 里他真正的设置、
# 聊天记录和 .env 拷进测试目录（2026-12-03 实测发生过）
os.environ["YUANDAI_BACKUP_DIR"] = tempfile.mkdtemp(prefix="yuandai-test-backup-")
# 工作台（workbench.py）不往跑测试的这个 Python 里放 .pth（那是给远黛自己的 Python 用的）
os.environ["YUANDAI_NO_PY_HOOK"] = "1"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if os.environ.get("YD_TEST_OFFLINE_VOICE") == "1":
    from fixture_voice import install
    install()

from yuandai import skills  # noqa: E402
from yuandai.server import AppState  # noqa: E402

AppState.MIND_EVERY = None
AppState.POOL_AUTO = False      # 免费模型池不自己连网拉列表（test_free_pool 直接调 pool_refresh）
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

# 喊名字叫醒她：听名字的小模型（约 5 MB）测试里也不真下（要测的地方用 wake.real_prepare）
from yuandai import wake as _wake  # noqa: E402

WAKE_PREPARED: list = []
if not hasattr(_wake, "real_prepare"):
    _wake.real_prepare = _wake.prepare


def _fake_wake_prepare(data_dir, *a, **k):
    WAKE_PREPARED.append(str(data_dir))
    return _wake.job()


_wake.prepare = _fake_wake_prepare


# 本机朗读：测试里不真下 5 GB 的模型、不开朗读引擎（要测的地方自己调 LocalTTS.real_prepare 并给假的）
from yuandai import local_tts  # noqa: E402

TTS_PREPARED: list = []
if not hasattr(local_tts.LocalTTS, "real_prepare"):
    local_tts.LocalTTS.real_prepare = local_tts.LocalTTS.prepare


def _fake_tts_prepare(self, *a, **k):
    TTS_PREPARED.append(str(self.root))
    return dict(self.job)


local_tts.LocalTTS.prepare = _fake_tts_prepare


# 开发者找的赚钱路子（money/routes.yaml）：测试里不自动开成项目（要测的地方自己传 routes）
from yuandai import ventures as _ventures  # noqa: E402

_ventures.ROUTES_FILE = None


# 语音、摄像头这些是可选组件（requirements-voice.txt / requirements-camera.txt），只装核心依赖时用不了。
# 以前每个测试各自 importorskip，漏了一个（loguru、aioice）就报失败、混在真失败里分不清。
# 这里统一：测试因为“可选组件没装”而导入失败 → 算跳过，并写明缺的是哪个；别的导入错误照样算失败。
OPTIONAL_MODULES = {"loguru", "aioice", "aiortc", "pipecat", "av", "numpy", "sherpa_onnx", "onnxruntime",
                    "edge_tts", "cv2", "winrt", "soundfile"}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when != "call" or not rep.failed or call.excinfo is None:
        return
    err = call.excinfo.value
    name = (getattr(err, "name", "") or "").split(".")[0] if isinstance(err, ModuleNotFoundError) else ""
    if name in OPTIONAL_MODULES:
        rep.outcome = "skipped"
        rep.longrepr = (str(item.path), item.location[1] or 0, f"Skipped: 没装可选组件 {name}")

# 记忆考试自己考（exam_auto.py）：测试里不在后台开考
from yuandai import exam_auto as _exam_auto  # noqa: E402

_exam_auto.AUTO = False
