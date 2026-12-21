"""她自己运行本机模型（local_brain.py）+ 每句话想不想（models.thinking）。全部用假的进程、假的网络、假的模型文件。"""
from __future__ import annotations

import io
import json
import os
import struct
import subprocess
import time
import zipfile
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from tests._sparse import resize_sparse, write_sparse_bytes

from yuandai import config as cfg
from yuandai import local_brain as lb
from yuandai.agent import needs_thought
from yuandai.config import Settings
from yuandai.models import OpenAICompatibleClient, thinking

HELP = ("--fit [on|off] --fit-ctx N --fit-target MiB0,MiB1 --kv-unified --flash-attn --mmproj FILE --cache-reuse N "
        "--chat-template-kwargs STRING --spec-type [none,draft-simple,draft-mtp,ngram-mod] --lora FNAME")
DEVICES = "Available devices:\n  Vulkan0: AMD Radeon RX 9060 XT (16304 MiB, 15800 MiB free)\n"


# ---------------------------------------------------------------- 假的 GGUF
def _s(text: str) -> bytes:
    b = text.encode()
    return struct.pack("<Q", len(b)) + b


def write_gguf(path: Path, arch="qwen35moe", blocks=4, experts=8, mtp=False, big=True, name="Qwen3.6-35B-A3B"):
    kv = [("general.architecture", 8, _s(arch)), ("general.name", 8, _s(name)),
          (f"{arch}.block_count", 4, struct.pack("<I", blocks)),
          (f"{arch}.context_length", 4, struct.pack("<I", 262144)),
          (f"{arch}.expert_count", 4, struct.pack("<I", experts))]
    vocab = struct.pack("<IQ", 8, 100) + b"".join(_s(f"tok{i}") for i in range(100))   # 大数组：要能跳过
    tensors = [f"blk.{i}.attn_q.weight" for i in range(blocks)]
    if mtp:
        tensors.append(f"blk.{blocks - 1}.nextn.eh_proj.weight")
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv) + 1)
    for key, t, val in kv:
        out += _s(key) + struct.pack("<I", t) + val
    out += _s("tokenizer.ggml.tokens") + struct.pack("<I", 9) + vocab
    for t in tensors:
        out += _s(t) + struct.pack("<I", 2) + struct.pack("<QQ", 16, 16) + struct.pack("<IQ", 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    if big:
        return write_sparse_bytes(path, out, lb.MIN_GGUF + 1024)
    path.write_bytes(out)
    return path


# ---------------------------------------------------------------- 假的进程
class FakeProc:
    def __init__(self, code=None, pid=4242):
        self.code, self.pid, self.terminated = code, pid, False

    def poll(self):
        return self.code

    @property
    def returncode(self):
        return self.code

    def terminate(self):
        self.terminated, self.code = True, 0

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


class Popen:
    """记下每次启动的命令；fail(cmd) 返回要写进日志的错误（返回空 = 正常启动）。"""

    def __init__(self, fail=None):
        self.calls, self.procs = [], []
        self.fail = fail or (lambda cmd: "")

    def __call__(self, cmd, stdout=None, **kw):
        self.calls.append(cmd)
        err = self.fail(cmd)
        if err and stdout is not None:
            stdout.write(err)
            stdout.flush()
        p = FakeProc(1 if err else None)
        self.procs.append(p)
        return p


def runner(cmd):
    return DEVICES if "--list-devices" in cmd else HELP


class Heavy:
    name = ""

    def running(self):
        return self.name


QUIZ_ANSWERS = {"苹果": "apple", "17 加 25": "42", "首都": "北京", "星期": "7"}


def server_transport(speed=None, broken=None):
    """假的 llama-server：/health 正常；chat 返回 timings（speed(args) → (读, 写)）；会答自检题。
    broken(args) 为真：像 MTP 出毛病时那样，把上一次的回答又说一遍。"""
    state = {"args": [], "last": "", "quiz": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/health"):
            return httpx.Response(200, json={"status": "ok"})
        body = json.loads(req.content or b"{}")
        if speed is None:
            pp, tg = 300.0, 25.0
        elif speed.__code__.co_argcount >= 2:          # speed(args, body)：快慢还看发了多长（实战测速 vs 短测）
            pp, tg = speed(state["args"], body)
        else:
            pp, tg = speed(state["args"])
        q = str((body.get("messages") or [{}])[-1].get("content") or "")
        answer = next((v for k, v in QUIZ_ANSWERS.items() if k in q), "好")
        if answer != "好":
            state["quiz"] += 1
        if broken and broken(state["args"]) and state["last"]:
            answer = state["last"]
        state["last"] = answer
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": answer}}],
                                         "usage": {"completion_tokens": 128},
                                         "timings": {"prompt_per_second": pp, "predicted_per_second": tg}})
    return state, httpx.MockTransport(handler)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("YUANDAI_MAGNITUDE_HOME", str(tmp_path / "maghome"))   # 别找到这台电脑上真装的 Magnitude
    engine = tmp_path / "data" / "brain" / "engine" / "b12833"
    engine.mkdir(parents=True)
    (engine / lb.exe_name()).write_text("x", encoding="utf-8")
    model = write_gguf(tmp_path / "models" / "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf", mtp=True)
    (tmp_path / "models" / "mmproj-F16.gguf").write_bytes(b"GGUF")
    return {"tmp": tmp_path, "engine": engine, "model": model}


def make(env, popen=None, heavy=None, procs=None, idle=False, speed=None, hw=None, broken=None, busy=None, strata=False,
         magnitude=False, **conf):
    conf.setdefault("prefer", "speed")        # 老测试都按“他能等多久”挑；能力优先单独测
    c = lb.BrainConf(enabled=True, **conf)
    holder = {"c": c, "idle": idle, "busy": busy or False}
    state, transport = server_transport(speed, broken)
    popen = popen or Popen()

    def tracking(cmd, **kw):
        state["args"] = cmd
        return popen(cmd, **kw)
    b = lb.LocalBrain(env["tmp"] / "data", lambda: holder["c"], heavy, transport=transport, popen=tracking,
                      runner=runner, idle=lambda: holder["idle"], processes=lambda: (procs or []),
                      hardware=lambda: hw or {"gpu": "RX 9060 XT", "vram_gb": 15.9, "ram_gb": 31.9},
                      roots=lambda: [env["tmp"] / "models"], background=False, busy=lambda: holder["busy"])
    b._fake = state
    if not strata:
        b.strata_due = lambda: False          # 老测试不装 Strata（装它的测试单独测）
    if not magnitude:
        b.mag_due = lambda: False             # 也不装 Magnitude
    return b, holder, popen


# ---------------------------------------------------------------- 文件和电脑
def test_conf_load_reads_text_bools_and_clamps():
    c = lb.BrainConf.load({"enabled": "false", "mtp": "on", "ctx": 999999, "nope": 1, "port": "abc"})
    assert c.enabled is False and c.mtp is True and c.ctx == 262144 and c.port == lb.PORT
    assert lb.BrainConf.load({"ctx": -5}).ctx == 0 and lb.BrainConf.load(None) == lb.BrainConf()


def test_read_gguf_finds_moe_and_the_mtp_head(tmp_path):
    a = lb.read_gguf(write_gguf(tmp_path / "a.gguf", mtp=True, big=False))
    assert a["arch"] == "qwen35moe" and a["experts"] == 8 and a["blocks"] == 4 and a["ctx"] == 262144
    assert a["mtp"] is True and a["title"] == "Qwen3.6-35B-A3B"
    b = lb.read_gguf(write_gguf(tmp_path / "b.gguf", mtp=False, big=False))
    assert b["mtp"] is False
    (tmp_path / "bad.gguf").write_bytes(b"nope")
    assert "error" in lb.read_gguf(tmp_path / "bad.gguf")


def test_sidecars_pick_the_matching_vision_file_and_mtp_head(tmp_path):
    m = write_gguf(tmp_path / "Qwen3.6-27B-Q4_K_M.gguf", big=False)
    for n in ("mmproj-F32.gguf", "mmproj-F16.gguf", "mtp-Qwen3.6-27B-Q8_0.gguf"):
        (tmp_path / n).write_bytes(b"GGUF")
    s = lb.sidecars(m)
    assert s["mmproj"].endswith("mmproj-F16.gguf") and s["mtp"].endswith("mtp-Qwen3.6-27B-Q8_0.gguf")


def test_scan_skips_sidecars_and_later_split_parts(tmp_path):
    root = tmp_path / "LocModel" / "models"
    write_gguf(root / "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf")
    write_gguf(root / "Qwen3.6-27B-Q4_K_M-mtp.gguf")             # 带 MTP 的完整模型：要列出来
    for n in ("mmproj-F16.gguf", "mtp-Qwen3.6-Q8_0.gguf", "Big-00002-of-00002.gguf", "tiny.gguf"):
        size = lb.MIN_GGUF + 1 if n != "tiny.gguf" else 1000
        write_sparse_bytes(root / n, b"", size)
    names = [f["name"] for f in lb.scan_ggufs([tmp_path])]
    assert names == ["Qwen3.6-27B-Q4_K_M-mtp.gguf", "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf"]


def rest_parts(path: Path) -> Path:
    """名字是 -00001-of-0000N 的：把后面几卷也放上（只有文件头），不然算“分卷没下全”。"""
    for p in lb.split_parts(path)[1:]:
        if not p.exists():
            p.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 0))
    return path


def test_a_split_model_whose_first_part_is_only_the_header_is_found(tmp_path):
    """12-07 他：zephel01 的 Flash-Next 12G32G“下载了但是检测不到”。它的第一卷只有文件头（10 MB），张量在第二、三卷
    （44 GB + 19 GB）：以前按第一卷的大小算“小于 300 MB 不是对话模型”，整个跳过。现在按所有卷加起来算。"""
    d = tmp_path / "Downloads" / "L448"
    first = d / "Qwen3.8-Flash-Next-12G32G-L448-00001-of-00003.gguf"
    real_gguf(first, 0.01, arch="qwen4exp", layers=2, hidden=64, experts=4, ffn=32, name="Qwen3.8 Flash Next")
    for i, gb in ((2, 44.3), (3, 18.5)):
        real_gguf(d / f"Qwen3.8-Flash-Next-12G32G-L448-0000{i}-of-00003.gguf", gb, arch="qwen4exp", layers=40,
                  hidden=4096, experts=448, ffn=1024, qtype=21, name="Qwen3.8 Flash Next")
    st: dict = {}
    found = lb.scan_ggufs([tmp_path], stats=st)
    assert [f["name"] for f in found] == [first.name] and found[0]["gb"] == pytest.approx(62.8, abs=0.2)
    assert st["n"] == 1 and st["timed_out"] is False
    info = lb.read_gguf(first)
    assert info["arch"] == "qwen4exp" and info["parts"] == 3 and not info.get("missing") and info["gb"] == pytest.approx(62.8, abs=0.2)
    assert info["params"] > 100e9                                         # 参数在后两卷里，也数进来了


def test_a_split_model_still_downloading_says_which_parts_are_missing(tmp_path):
    first = sized(tmp_path / "Big-MoE-Q2_K-00001-of-00003.gguf", 30.0, experts=128, name="Big MoE")
    (tmp_path / "Big-MoE-Q2_K-00003-of-00003.gguf").unlink()
    found = lb.scan_ggufs([tmp_path])
    assert [f["name"] for f in found] == [first.name]                     # 列出来（不是找不到），写清楚缺哪卷
    hw = {"vram_gb": 15.9, "ram_gb": 31.8, "vram_free_gb": 13.0, "ram_free_gb": 20.0}
    row = lb.rank_models(found, hw, usable=lb.USABLE)[0]
    assert row["verdict"] == "bad" and "缺第 3 卷" in row["why"] and "一共 3 卷" in row["why"]
    rest_parts(first)                                                     # 下完了：同一个第一卷，不能用缓存里“缺卷”的结果
    row = lb.rank_models(found, hw, usable=lb.USABLE)[0]
    assert row["verdict"] != "bad"


def test_models_downloaded_while_she_runs_are_found_without_restarting(env):
    """以前只在开远黛时找一次模型：开着的时候下好的，要重开才看得到。现在隔 RESCAN_EVERY 再找一遍，找到了告诉他。"""
    b, h, popen = make(env)
    b.tick()
    assert b.found and b._scan_done
    names = {f["name"] for f in b.found}
    new = sized(env["tmp"] / "models" / "L448" / "Qwen3.8-Flash-Next-12G32G-L448-00001-of-00003.gguf", 0.01,
                experts=448, name="Qwen3.8 Flash Next")
    for i in (2, 3):
        sized(new.with_name(f"Qwen3.8-Flash-Next-12G32G-L448-0000{i}-of-00003.gguf"), 30.0, experts=448)
    b.tick()
    assert {f["name"] for f in b.found} == names                          # 还没到时间：不每次都找（整盘找很费硬盘）
    b._scan_at -= lb.RESCAN_EVERY + 1
    b.tick()
    assert new.name in {f["name"] for f in b.found}
    assert any("找到新的模型" in e["what"] and new.name in e["what"] for e in b._state["away"])
    assert str(new.parent) in b._state["model_dirs"]                       # 下次先找这些文件夹
    data, _ = b.snapshot()
    assert data["scan"]["n"] == len(b.found) and data["scan"]["timed_out"] is False


def test_folders_of_models_she_tried_are_searched_first(env, monkeypatch):
    """整盘找限时 60 秒，开着大模型读硬盘时 C 盘没找完就超时（0.23.5 起云端 models 一直是空的）：
    她开过、试过的模型所在的文件夹先找，整盘的放后面。"""
    b, h, popen = make(env)
    other = env["tmp"] / "E" / "LocModel" / "models"
    b._state["tune"] = {f"{other / 'Qwen4-35B-A3B-Q4_K_M.gguf'}|123|llama-server.exe|456": {}}
    b._state["model"] = str(other / "Qwen3.8-27B-IQ3_S.gguf")
    seen = []

    def spy(roots, deadline=8.0, depth=6, stats=None):
        seen.extend(roots)
        if stats is not None:
            stats.update(timed_out=False, secs=0.1, n=0)
        return []
    monkeypatch.setattr(lb, "scan_ggufs", spy)
    other.mkdir(parents=True)
    b._scan_now()
    assert seen[0] == other


def test_a_timed_out_scan_keeps_the_models_found_before(env, monkeypatch):
    b, h, popen = make(env)
    b.tick()
    before = {f["name"] for f in b.found}
    assert before

    def slow(roots, deadline=8.0, depth=6, stats=None):
        if stats is not None:
            stats.update(timed_out=True, secs=60.0, n=0)
        return []
    monkeypatch.setattr(lb, "scan_ggufs", slow)
    b._scan_now()
    assert {f["name"] for f in b.found} == before and b.scan_info["timed_out"]


def sized(path: Path, gb: float, **kw) -> Path:
    write_gguf(path, big=False, **kw)
    return rest_parts(resize_sparse(path, int(gb * 1024 ** 3)))


def test_pick_model_prefers_what_fits_and_runs_fast(tmp_path):
    moe = sized(tmp_path / "Qwen3-30B-A3B-Q4_K_M.gguf", 17.3, experts=128, name="Qwen3 30B A3B")
    dense = sized(tmp_path / "Llama-3.3-70B-Q4_K_M.gguf", 39.6, experts=0, name="Llama 3.3 70B")
    found = [{"path": str(dense), "name": dense.name}, {"path": str(moe), "name": moe.name}]
    best = lb.pick_model(found, {"vram_gb": 15.9, "ram_gb": 31.9})
    assert best["name"] == moe.name                                    # 放不进显卡的 70B 稠密模型太慢：选 MoE
    assert lb.pick_model(found, {"vram_gb": 0.1, "ram_gb": 6.1}) is None             # 哪个都放不下
    assert lb.recommend({"vram_gb": 16, "ram_gb": 32})["file"].endswith("Q4_K_XL.gguf")
    assert lb.recommend({"vram_gb": 8, "ram_gb": 16})["file"].endswith("IQ3_XXS.gguf")
    assert lb.recommend({"vram_gb": 4, "ram_gb": 8}) is None


def test_parsers():
    assert lb.parse_devices(DEVICES) == [{"id": "Vulkan0", "name": "AMD Radeon RX 9060 XT", "mib": 16304, "free": 15800}]
    caps = lb.parse_caps(HELP)
    assert caps["fit"] and caps["mtp"] and caps["kv_unified"] and caps["mmproj"]
    assert not lb.parse_caps("--ctx-size N")["mtp"]
    info = lb.parse_cmdline('"C:\\LocModel\\bin\\llama-server.exe" -m "D:\\models\\Qwen 3.6.gguf" --port 8686')
    assert info["model"].endswith("Qwen 3.6.gguf") and info["exe"].endswith("llama-server.exe")
    assert lb._app_name("C:\\Program Files\\LocModel\\bin\\llama-server.exe") == "LocModel"


# ---------------------------------------------------------------- 打开就能用：自己准备、自己配
def test_opening_it_prepares_everything_by_itself(env):
    b, _, popen = make(env)
    b.tick()
    assert b.status == lb.READY, (b.status, b.error)
    cmd = popen.calls[0]
    assert cmd[cmd.index("-m") + 1] == str(env["model"])
    assert "--fit-ctx" in cmd and "-c" not in cmd                        # 显存怎么分交给 llama.cpp
    assert cmd[cmd.index("--spec-type") + 1] == "draft-mtp"              # 模型里有 MTP 头：打开
    assert "--spec-draft-model" not in cmd
    assert cmd[cmd.index("--mmproj") + 1].endswith("mmproj-F16.gguf")    # 旁边有看图文件：带上
    assert '{"enable_thinking":false}' in cmd                            # 默认不想，要想的那句单独开
    info = b.info()
    assert info["vision"] and info["profile"]["mtp"] and info["model"]["source"].startswith("她在电脑上找到的")


def test_mtp_sidecar_file_is_passed_as_draft(env):
    plain = write_gguf(env["tmp"] / "m2" / "Qwen3.6-27B-Q4_K_M.gguf", mtp=False)
    (plain.parent / "mtp-Qwen3.6-27B-Q8_0.gguf").write_bytes(b"GGUF")
    b, _, popen = make(env, gguf=str(plain))
    b.tick()
    cmd = popen.calls[0]
    assert cmd[cmd.index("--spec-draft-model") + 1].endswith("mtp-Qwen3.6-27B-Q8_0.gguf")
    assert "--mmproj" not in cmd


def test_when_it_cannot_start_it_drops_one_thing_at_a_time(env):
    popen = Popen(fail=lambda cmd: "error: MTP failed\n" if "--spec-type" in cmd else "")
    b, _, _ = make(env, popen=popen)
    b.tick()
    assert b.status == lb.READY
    assert len(popen.calls) == 2
    assert popen.calls[0][popen.calls[0].index("-np") + 1] == "1"        # MTP 只开一路（多路共用缓存会互相带坏）
    assert "--kv-unified" not in popen.calls[0]
    assert "--spec-type" not in popen.calls[1]                           # 起不来就不用 MTP
    assert popen.calls[1][popen.calls[1].index("-np") + 1] == "2"
    b.stop()
    b.start()                                                            # 下次直接用能跑的那种
    assert "--spec-type" not in popen.calls[-1] and len(popen.calls) == 3


def test_no_engine_means_she_downloads_one(env, monkeypatch):
    import shutil
    shutil.rmtree(env["engine"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"build/bin/{lb.exe_name()}", "binary")
    data = buf.getvalue()
    monkeypatch.setattr(lb, "asset_patterns", lambda nvidia=None: [("bin-win-vulkan-x64.zip", "")])
    _, server = server_transport()

    def handler(req):
        if req.url.host == "api.github.com":
            return httpx.Response(200, json=[
                {"tag_name": "v1.1.0", "assets": [{"name": "nightly-tag.txt", "browser_download_url": "x", "size": 1}]},
                {"tag_name": "b12833", "assets": [
                    {"name": "llama-b12833-bin-win-vulkan-x64.zip", "browser_download_url": "https://dl.example/e.zip",
                     "size": len(data)}]}])
        if req.url.host == "dl.example":
            return httpx.Response(200, content=data, headers={"content-length": str(len(data))})
        return server.handle_request(req)
    b, _, popen = make(env)
    b.transport = httpx.MockTransport(handler)
    b.tick()
    assert b.engine_path() is not None and "b12833" in str(b.engine_path())
    assert b.status == lb.READY and popen.calls


def test_nvidia_gets_cuda_with_its_runtime(monkeypatch):
    monkeypatch.setattr(lb.sys, "platform", "win32")
    pats = lb.asset_patterns(nvidia=True)
    assert pats[0] == ("bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip")
    assert lb.asset_patterns(nvidia=False)[0][0] == "bin-win-vulkan-x64.zip"


def test_locmodel_running_means_wait_then_take_over_its_model(env):
    other = write_gguf(env["tmp"] / "LocModel" / "models" / "Qwen3.6-35B-A3B-Q4_K_M.gguf")
    procs = [{"pid": 77, "exe": "C:\\Program Files\\LocModel\\bin\\llama-server.exe",
              "cmd": f'llama-server.exe -m "{other}" --port 8686'}]
    b, _, popen = make(env, procs=procs)
    b.tick()
    assert b.status == lb.WAITING and "LocModel" in b.error and not popen.calls
    procs.clear()
    b._foreign_at = 0
    b.tick()
    assert b.status == lb.READY
    cmd = popen.calls[0]
    assert cmd[cmd.index("-m") + 1] == str(other)                       # 接着用 LocModel 下好的模型


def test_no_model_anywhere_suggests_one_to_download(env):
    env["model"].unlink()
    b, _, popen = make(env)
    b.tick()
    assert b.status == lb.FAILED and "下载推荐的模型" in b.error and not popen.calls
    assert b.info()["recommend"]["repo"] == "unsloth/Qwen3.6-35B-A3B-MTP-GGUF"
    b.tick()
    assert not popen.calls                                               # 隔一分钟才再看，不来回闪


def ranged(body: bytes, req) -> httpx.Response:
    rng = req.headers.get("range")
    if not rng:
        return httpx.Response(200, content=body, headers={"content-length": str(len(body))})
    a, _, b = rng.removeprefix("bytes=").partition("-")
    a, b = int(a), min(int(b) if b else len(body) - 1, len(body) - 1)
    return httpx.Response(206, content=body[a:b + 1], headers={"content-range": f"bytes {a}-{b}/{len(body)}",
                                                                "content-length": str(b - a + 1)})


def test_download_model_races_mirrors_and_checks_the_file(env, monkeypatch):
    import hashlib
    model, proj = bytes(range(256)) * 40, b"vision" * 500
    rec = dict(lb.RECOMMEND[1])
    monkeypatch.setitem(lb.KNOWN_FILES, rec["file"], (len(model), hashlib.sha256(model).hexdigest()))
    monkeypatch.setitem(lb.KNOWN_FILES, rec["mmproj"], (len(proj), hashlib.sha256(proj).hexdigest()))
    seen = []

    def handler(req):
        seen.append(req.url.host)
        if req.url.host == "huggingface.co":
            raise httpx.ConnectError("blocked")                         # 国外官方连不上
        if req.url.host == "hf-mirror.com":
            return httpx.Response(200, content=b"<html>error</html>")   # 镜像给了个出错网页
        assert "/resolve/master/" in str(req.url)
        return ranged(model if req.url.path.endswith(".gguf") and "mmproj" not in req.url.path else proj, req)
    b, _, _ = make(env)
    b.transport = httpx.MockTransport(handler)
    job = b.download_model(rec, wait=True)
    assert job["error"] == "", job
    assert (b.root / "models" / rec["file"]).read_bytes() == model
    assert (b.root / "models" / rec["mmproj"]).read_bytes() == proj
    assert {"modelscope.cn", "hf-mirror.com", "huggingface.co"} <= set(seen)
    assert "魔搭" in job["progress"] and b._state["model"].endswith(rec["file"])


# ---------------------------------------------------------------- 让出显卡、重开
def test_yields_to_ue_and_comes_back(env):
    heavy = Heavy()
    b, _, popen = make(env, heavy=heavy)
    b.tick()
    heavy.name = "UnrealEditor.exe"
    assert b.tick() == lb.YIELDED and popen.procs[0].terminated
    assert b.tick() == lb.YIELDED and len(popen.calls) == 1
    heavy.name = ""
    b.tick()
    assert b.status == lb.READY and len(popen.calls) == 2


def test_disabled_stops_it_and_crashes_restart_but_not_forever(env):
    b, h, popen = make(env)
    b.tick()
    for _ in range(lb.RESTART_LIMIT):
        b.proc.code = 1
        b.tick()
    n = len(popen.calls)
    assert n == 1 + lb.RESTART_LIMIT
    b.proc.code = 1
    assert b.tick() == lb.FAILED and len(popen.calls) == n and "反复" in b.error
    b.restart()
    assert len(popen.calls) == n + 1
    h["c"].enabled = False
    assert b.tick() == lb.OFF and popen.procs[-1].terminated


# ---------------------------------------------------------------- 自己试哪种最快
def test_tuning_keeps_the_fastest_setting(env):
    def speed(args):           # MTP 写得快，大批次读得快
        tg = 40.0 if "--spec-type" in args else 25.0
        pp = 600.0 if args[args.index("-ub") + 1] == "2048" else 300.0
        return pp, tg
    b, h, popen = make(env, speed=speed)
    b.tick()
    assert b.status == lb.READY and not b.tuned()
    h["idle"] = True
    b.tick()                                    # 他不在：试一遍
    assert b.tuned()
    best = b._state["tune"][b.tune_key()]["best"]
    assert best["mtp"] and best["ubatch"] == 2048
    assert b.profile == lb.Profile(**best) and b.status == lb.READY
    res = b.info()["results"]
    assert len(res) == 6                       # 4 种设置各快测一次 + MTP 开 / 关各自最快的按聊天的长度实测一次
    assert sorted(bool(r["profile"]["mtp"]) for r in res if r.get("real")) == [False, True]
    n = len(popen.calls)
    b.tick()
    assert len(popen.calls) == n                # 试过了不再试


def test_tuning_picks_by_his_real_turn_and_the_page_shows_why(env):
    """12-07 他：“最快的”批 512 写 30.3，为什么在用写 24.0 的批 2048？他们聊一句要先读约 1.9 万词：读得快的回得快。
    页面按回一句要多久（turn_work）排，读写都给；她做事时“她正在做”写出第几步、在干嘛、用了多久。"""
    def speed(args):           # MTP 批 512 写最快但读慢；批 2048 读快一倍
        tg = (30.0 if args[args.index("-ub") + 1] == "512" else 24.0) if "--spec-type" in args else 22.0
        pp = 400.0 if args[args.index("-ub") + 1] == "2048" else 200.0
        return pp, tg
    b, h, popen = make(env, speed=speed)
    b._state["work"] = {"n": 24, "read": 19269.6, "write": 388.4}
    b.tick()
    seen: list = []
    real_bench = b.bench

    def bench():
        seen.append(b.doing_info())
        return real_bench()
    b.bench = bench
    h["idle"] = True
    b.tick()
    best = b._state["tune"][b.tune_key()]["best"]
    assert best["mtp"] and best["ubatch"] == 2048          # 不是写最快的批 512
    d = seen[0]
    assert d["what"] == "试现在这个模型的几种设置" and d["i"] == 1 and d["n"] >= 3
    assert d["step"].startswith("快测“") and "1500" in d["phase"] and d["eta_s"] is not None
    assert seen[1]["i"] == 2
    i = b.info()
    assert i["doing"] is None and i["done_last"]["what"] == "试现在这个模型的几种设置"
    assert "最快的是“MTP" in i["done_last"]["result"]
    assert i["work_now"] == [19269, 388]
    by_turn = sorted(i["results"], key=lambda r: r["turn_work"])
    assert by_turn[0]["profile"]["ubatch"] == 2048 and by_turn[0]["profile"]["mtp"]
    fastest_write = max(i["results"], key=lambda r: r["write"])
    assert fastest_write["profile"]["ubatch"] == 512 and fastest_write["turn_work"] > by_turn[0]["turn_work"] + 30
    snap, _ = b.snapshot()
    assert snap["results"] and all(r["turn_work"] and r["profile"] for r in snap["results"])
    assert "doing" in snap and snap["done_last"]["what"]


def test_her_questions_to_the_model_stream_into_the_page(env):
    """12-07 他：“是把模型的思考和输出的内容显示出来滚动”。发给引擎的流式回答边收边记：读到第几个 token、想的、写的；
    收完和不流式时一样能拿到 timings / usage；页面问 /api/brain/live 看到这一问一答，做完的留在 recent。"""
    b, h, popen = make(env)
    b.tick()
    sent = []
    inner = b.transport

    def sse(req):
        if not req.url.path.endswith("/chat/completions"):
            return inner.handle_request(req)
        body = json.loads(req.content)
        sent.append(body)
        chunks = [{"choices": [], "prompt_progress": {"total": 19000, "cache": 0, "processed": 8192, "time_ms": 20000}},
                  {"choices": [{"delta": {"reasoning_content": "先看看资料"}}]},
                  {"choices": [{"delta": {"content": "这些资料"}}]},
                  {"choices": [{"delta": {"content": "在做一个助手。"}}]},
                  {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"completion_tokens": 3, "prompt_tokens": 19000},
                   "timings": {"prompt_n": 19000, "prompt_per_second": 390.0, "predicted_per_second": 24.0}}]
        text = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=text.encode())
    b.transport = httpx.MockTransport(sse)
    with b._http(30) as http:
        data = b._ask_live(http, {"model": lb.ALIAS, "messages": [{"role": "user", "content": "总结"}]}, "按聊天的长度实测", "总结一下")
    assert sent[0]["stream"] is True and sent[0]["return_progress"] is True
    msg = data["choices"][0]["message"]
    assert msg["content"] == "这些资料在做一个助手。" and msg["reasoning_content"] == "先看看资料"
    assert data["timings"]["predicted_per_second"] == 24.0 and data["usage"]["completion_tokens"] == 3
    live = b.live_info()
    assert live["feed"] is None and live["recent"][-1]["out"] == "这些资料在做一个助手。"
    assert live["recent"][-1]["think"] == "先看看资料" and live["recent"][-1]["read_total"] == 19000
    assert live["recent"][-1]["write_tps"] == 24.0 and live["recent"][-1]["ask"] == "总结一下"
    one = b.bench_real()                                  # 实测走的就是这条：速度从最后一段的 timings 来
    assert one["write"] == 24.0 and one["read"] == 390.0
    assert b.live_info()["recent"][-1]["title"].startswith("按聊天的长度实测")


def test_the_feed_shows_what_she_is_reading_while_it_streams(env):
    """读一大段时还没有字出来：feed 里是读到第几个 token；字出来以后是想的、写的（页面一秒问一次）。"""
    b, h, popen = make(env)
    b.tick()
    snaps = []

    class Lines(httpx.SyncByteStream):
        def __iter__(self):
            yield b'data: {"choices": [], "prompt_progress": {"total": 20000, "processed": 4096}}\n\n'
            snaps.append(b.live_info()["feed"])
            yield 'data: {"choices": [{"delta": {"content": "好"}}]}\n\n'.encode()
            snaps.append(b.live_info()["feed"])
            yield b"data: [DONE]\n\n"
    inner = b.transport
    b.transport = httpx.MockTransport(lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Lines())
                                      if req.url.path.endswith("/chat/completions") else inner.handle_request(req))
    with b._http(30) as http:
        b._ask_live(http, {"model": lb.ALIAS, "messages": []}, "考题 第 1/18 题", "1+1=?")
    assert snaps[0]["read"] == 4096 and snaps[0]["read_total"] == 20000 and snaps[0]["n_out"] == 0
    assert snaps[1]["out"] == "好" and snaps[1]["n_out"] == 1 and not snaps[1]["done"]
    first_id = snaps[0]["id"]
    assert first_id and snaps[1]["id"] == first_id and b.live_info()["recent"][-1]["id"] == first_id
    with b._http(30) as http:
        b._ask_live(http, {"model": lb.ALIAS, "messages": []}, "考题 第 1/18 题", "1+1=?")
    assert b.live_info()["recent"][-1]["id"] != first_id


def test_the_exam_shows_which_question_she_is_on(env):
    b, h, popen = make(env, prefer="ability")
    exam_transport(b, lambda name: 12)
    b.tick()
    h["idle"] = True
    b.tick()                                                             # 先试设置
    seen: list = []
    inner = b.transport

    def handler(req):
        if req.url.path.endswith("/chat/completions") and b.doing:
            seen.append(b.doing_info())
        return inner.handle_request(req)
    b.transport = httpx.MockTransport(handler)
    b.tick()                                                             # 考一套题
    assert seen and seen[0]["what"].startswith("给 ") and seen[0]["n"] == len(brain_exam.ITEMS)
    assert seen[0]["step"] == f"第 1/{len(brain_exam.ITEMS)} 题" and seen[-1]["i"] == len(brain_exam.ITEMS)
    assert b.doing is None and b.done_last["result"] == "对了 12/18"


def test_tuning_stops_when_he_comes_back(env):
    b, h, popen = make(env)
    b.tick()
    calls = {"n": 0}

    def idle():
        calls["n"] += 1
        return calls["n"] <= 2                  # 试第二种的时候他回来了
    b.idle = idle
    b.tune()
    assert not b.tuned() and b.status == lb.READY


# ---------------------------------------------------------------- 挑模型：能力够的里面挑够快的、可以排除
HW = {"gpu": "RX 9060 XT", "vram_gb": 15.9, "ram_gb": 31.9}


def shelf(root: Path) -> dict:
    """像他电脑上那样：一个大 MoE（带 MTP）、一个 27B 稠密、几个小模型、一个向量模型、一个放不下的。"""
    specs = {"big": ("Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf", 21.3, 256, "Qwen3.6-35B-A3B", True),
             "dense": ("Qwen3.6-27B-Q4_K_M.gguf", 16.5, 0, "Qwen3.6 27B", False),
             "small": ("Qwen3-4B-Q4_K_M.gguf", 2.4, 0, "Qwen3 4B", False),
             "tiny": ("qwen2.5-0.5b-instruct-q8_0.gguf", 0.6, 0, "Qwen2.5 0.5B Instruct", False),
             "mid": ("gemma-3-12b-it-Q4_K_M.gguf", 7.3, 0, "gemma 3 12b it", False),
             "embed": ("nomic-embed-text-v1.5.f16.gguf", 0.5, 0, "nomic-embed-text-v1.5", False),
             "huge": ("Qwen3-235B-A22B-Q4_K_M.gguf", 133.0, 128, "Qwen3 235B A22B", False)}
    out = {}
    for k, (n, gb, ex, name, mtp) in specs.items():
        out[k] = sized(root / n, gb, experts=ex, name=name, mtp=mtp)
    return out


def test_small_fast_models_are_never_picked_over_a_capable_one(tmp_path):
    m = shelf(tmp_path)
    found = [{"path": str(p), "name": p.name} for p in m.values()]
    rows = {Path(r["path"]).name: r for r in lb.rank_models(found, HW)}
    assert rows[m["big"].name]["verdict"] == "best"                      # 能力够、又快（MoE + MTP）
    for k in ("small", "tiny", "mid"):
        assert rows[m[k].name]["verdict"] == "weak" and "能力不够" in rows[m[k].name]["why"]
    assert rows[m["small"].name]["speed"] > rows[m["big"].name]["speed"]  # 小模型确实更快，但不用
    assert rows[m["embed"].name]["verdict"] == "no" and "不能对话" in rows[m["embed"].name]["why"]
    assert rows[m["huge"].name]["verdict"] == "no" and "放不下" in rows[m["huge"].name]["why"]
    assert rows[m["dense"].name]["verdict"] == "ok"                       # 27B：能力够，备选（放不进显卡，慢）
    # 只剩小模型：还是用最强的那个，但说清楚偏弱
    only = [{"path": str(m[k]), "name": m[k].name} for k in ("small", "tiny")]
    best = lb.pick_model(only, HW)
    assert best["name"] == m["small"].name


def real_gguf(path: Path, gb: float, arch="qwen3moe", label="", layers=48, hidden=2048, experts=128, used=8,
              ffn=768, qtype=12, tokenizer=True, name="Some Model", extra=()):
    """张量形状像真的（只有文件头，后面是稀疏的空白）：用来测“数出来的参数量”。"""
    kv = [("general.architecture", 8, _s(arch)), ("general.name", 8, _s(name))]
    if label:
        kv.append(("general.size_label", 8, _s(label)))
    kv += [(f"{arch}.block_count", 4, struct.pack("<I", layers)),
           (f"{arch}.expert_count", 4, struct.pack("<I", experts)),
           (f"{arch}.expert_used_count", 4, struct.pack("<I", used))]
    if tokenizer:
        kv.append(("tokenizer.ggml.model", 8, _s("gpt2")))
    tensors = [("token_embd.weight", [hidden, 151936]), ("output.weight", [hidden, 151936])]
    for i in range(layers):
        tensors += [(f"blk.{i}.attn_{x}.weight", [hidden, hidden]) for x in ("q", "k", "v", "output")]
        if experts > 1:
            tensors += [(f"blk.{i}.ffn_{x}_exps.weight", [hidden, ffn, experts]) for x in ("gate", "up", "down")]
        else:
            tensors += [(f"blk.{i}.ffn_{x}.weight", [hidden, ffn]) for x in ("gate", "up", "down")]
    tensors += list(extra)
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv))
    for k, t, v in kv:
        out += _s(k) + struct.pack("<I", t) + v
    for t, dims in tensors:
        out += _s(t) + struct.pack("<I", len(dims)) + b"".join(struct.pack("<Q", d) for d in dims) + struct.pack("<IQ", qtype, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    return rest_parts(write_sparse_bytes(path, out, int(gb * 1024 ** 3)))


def test_parameters_are_counted_from_the_tensors_not_the_name(tmp_path):
    # 元数据照抄了原模型的“196B”，名字里也没写多大：数张量才知道其实约 30B（每次用约 3B），Q4_K 量化
    p = real_gguf(tmp_path / "Inkling-2-Mini-Uncensored-AD-Q4_K.gguf", 15.4, label="196B-A3.1B")
    info = lb.read_gguf(p)
    assert info["quant"] == "Q4_K" and 29e9 < info["params"] < 32e9
    a = lb.assess({"path": str(p), "name": p.name}, HW)
    assert a["counted"] and 29 < a["total"] < 32 and 2.5 < a["active"] < 4 and 4 < a["bpw"] < 5
    assert a["ability"] < 25                                            # 不会再把别的模型都比成“能力不够”
    # 同一个模型，量化越狠能力打折越多
    q3 = lb.assess({"path": str(real_gguf(tmp_path / "x-IQ3.gguf", 11.0, qtype=21)), "name": "x-IQ3.gguf"}, HW)
    assert q3["ability"] < a["ability"]


def test_image_models_without_a_vocabulary_are_not_chat_models(tmp_path):
    flux = real_gguf(tmp_path / "flux1-schnell-Q4_K_M.gguf", 6.9, arch="flux", experts=0, tokenizer=False)
    qie = real_gguf(tmp_path / "qwen-image-edit-2511-Q4_K_M.gguf", 12.0, arch="qwen_image", experts=0, tokenizer=False)
    odd = real_gguf(tmp_path / "minimax_h3_image_pruned-Q4_K_M.gguf", 10.6, arch="minimax_h3", experts=0, tokenizer=False)
    chat = real_gguf(tmp_path / "Qwen3-30B-A3B-Q4_K_M.gguf", 17.3)
    found = [{"path": str(p), "name": p.name} for p in (flux, qie, odd, chat)]
    rows = {r["name"]: r for r in lb.rank_models(found, HW)}
    for p in (flux, qie, odd):
        assert rows[p.name]["verdict"] == "no" and "画图" in rows[p.name]["why"]
    assert rows[chat.name]["verdict"] == "best"


def test_a_name_that_does_not_match_the_file_size_is_not_trusted():
    a = lb.assess({"path": "x", "name": "Big-196B-Q4_K.gguf", "arch": "llama", "gb": 15.4, "experts": 0}, HW)
    assert 20 < a["total"] < 35 and not a["counted"]


ARCH_LOG = ("llama_model_loader: loaded meta data with 40 key-value pairs\n"
            "llama_model_load: error loading model: error loading model architecture: unknown model architecture: 'inkling2'\n"
            "llama_model_load_from_file_impl: failed to load model\n")


def test_load_errors_are_told_apart():
    assert lb.load_error(ARCH_LOG)[0] == "arch" and "inkling2" in lb.load_error(ARCH_LOG)[1]
    assert lb.load_error("ggml_vulkan: Device memory allocation of size 9000 failed.\nErrorOutOfDeviceMemory")[0] == "oom"
    assert lb.load_error("llama_model_load: error loading model: missing tensor 'blk.3.ffn_up.weight'")[0] == "corrupt"
    assert lb.load_error("clip_init: failed to load mmproj\nerror loading model")[0] == ""     # 看图文件的问题：少开一样就行
    assert lb.load_error("error: MTP failed")[0] == ""


def test_engine_knows_which_architectures_it_supports(tmp_path):
    exe = tmp_path / "e" / lb.exe_name()
    exe.parent.mkdir()
    exe.write_bytes(b"x")
    assert lb.engine_knows(exe, "inkling2") is None                    # 看不出来：照常试
    (exe.parent / "libllama.so").write_bytes(b"\0junk\0llama\0qwen2\0qwen35moe\0gemma3\0")
    assert lb.engine_knows(exe, "qwen35moe") is True and lb.engine_knows(exe, "inkling2") is False
    assert lb.engine_knows(exe, "qwen") is False                         # 要整个名字对上（到结尾）


def with_inkling(env):
    return real_gguf(env["tmp"] / "models" / "Inkling-2-Mini-Uncensored-AD-Q4_K.gguf", 16.5, arch="inkling2",
                     label="196B-A3.1B", name="Inkling 2 Mini")


def test_a_model_the_engine_cannot_load_is_skipped_for_the_next_one(env, monkeypatch):
    ink = with_inkling(env)
    popen = Popen(fail=lambda cmd: ARCH_LOG if str(ink) in cmd else "")
    b, h, _ = make(env, popen=popen)
    got = []
    monkeypatch.setattr(b, "download_engine", lambda wait=False: got.append(1) or {})
    b.tick()
    assert popen.calls[0][popen.calls[0].index("-m") + 1] == str(ink)  # 先试了能力最强的
    assert b.status == lb.READY and b.model["path"] == str(env["model"])   # 加载不了：自己换下一个
    assert len(popen.calls) == 2 and got == [1]                          # 引擎不认：顺便去下新引擎
    assert "Inkling" in b.info()["switched"] and "换用" in b.info()["switched"]
    rows = {r["name"]: r for r in b.info()["models"]}
    assert rows[ink.name]["verdict"] == "broken" and "inkling2" in rows[ink.name]["why"]
    b.restart()
    assert all(c[c.index("-m") + 1] != str(ink) for c in popen.calls[2:])   # 记住了：不再试
    # 引擎换了（更新了）：再给它一次机会
    exe = env["engine"] / lb.exe_name()
    exe.write_text("new", encoding="utf-8")
    import os
    os.utime(exe, (time.time() + 100, time.time() + 100))
    assert b.why_bad({"path": str(ink)}) == ""


def test_engine_that_does_not_know_the_architecture_is_not_even_tried(env, monkeypatch):
    ink = with_inkling(env)
    (env["engine"] / "libllama.so").write_bytes(b"\0llama\0qwen2\0qwen35moe\0")
    b, h, popen = make(env)
    monkeypatch.setattr(b, "download_engine", lambda wait=False: {})
    b.tick()
    assert b.status == lb.READY and all(c[c.index("-m") + 1] != str(ink) for c in popen.calls)
    rows = {r["name"]: r for r in b.info()["models"]}
    assert rows[ink.name]["verdict"] == "broken" and "不认" in rows[ink.name]["why"]


def test_a_pinned_model_that_cannot_load_says_so_plainly(env, monkeypatch):
    ink = with_inkling(env)
    popen = Popen(fail=lambda cmd: ARCH_LOG)
    b, h, _ = make(env, popen=popen, gguf=str(ink))
    monkeypatch.setattr(b, "download_engine", lambda wait=False: {})
    b.tick()
    assert b.status == lb.FAILED and "你指定的" in b.error and "inkling2" in b.error and len(popen.calls) == 1


def test_selftest_failing_on_every_setting_moves_to_another_model(env):
    ink = with_inkling(env)
    b, h, popen = make(env, broken=lambda args: str(ink) in args)
    b.tick()
    assert b.status == lb.READY and b.model["path"] == str(env["model"])
    assert "自检答不对" in b.why_bad({"path": str(ink)})


def test_selftest_failing_with_nothing_else_keeps_the_model(env):
    b, h, popen = make(env, broken=lambda args: True, mtp=False)
    b.tick()
    assert b.status == lb.READY and b.model["path"] == str(env["model"]) and b.info()["broken"]
    assert b.why_bad({"path": str(env["model"])}) == ""


OOM_LOG = ("ggml_vulkan: Device memory allocation of size 1802240 failed.\n"
           "ggml_vulkan: vk::Device::allocateMemory: ErrorOutOfDeviceMemory\n"
           "E srv  update_slots: decode() failed: vk::Device::allocateMemory: ErrorOutOfDeviceMemory\n")


def test_running_out_of_vram_mid_chat_restarts_with_more_room(env):
    b, h, popen = make(env)
    b.tick()
    assert b.status == lb.READY and "--fit-target" not in popen.calls[-1]
    quizzed = b._fake["quiz"]
    with open(b.log_path, "a", encoding="utf-8") as f:                # 别的程序后来占了显存：解码时分配失败
        f.write(OOM_LOG)
    b.tick()
    cmd = popen.calls[-1]
    assert b.status == lb.READY and cmd[cmd.index("--fit-target") + 1] == "2560"
    assert "显存不够" in b.info()["memory"] and b.info()["lean"] == 1
    assert b._fake["quiz"] == quizzed                                     # 只是多留显存：不用再自检
    n = len(popen.calls)
    b.tick()
    b.tick()
    assert len(popen.calls) == n                                          # 新的运行记录里没有错：不再重开
    b.stop()
    b.start()                                                             # 记住了：下次也多留
    assert "--fit-target" in popen.calls[-1]


def test_a_failed_request_waits_for_the_restart_and_asks_again(env):
    b, h, popen = make(env)
    b.tick()
    assert b.handle_trouble("http://example.com/v1", OOM_LOG) is False   # 不是她的本机大脑
    assert b.handle_trouble(b.url, "500 别的错") is False
    assert b.handle_trouble(b.url, OOM_LOG) is True and b.status == lb.READY
    assert "--fit-target" in popen.calls[-1]
    assert b.out_of_memory("again") is False                              # 同一次的错，几十秒内不重复处理


OVERFLOW_400 = ('{"error":{"code":400,"message":"request (34234 tokens) exceeds the available context size (32768 tokens), '
                'try increasing it","type":"exceed_context_size_error"}}')


def test_a_project_that_opens_the_browser_gets_a_longer_context_instead_of_failing(env):
    # 12-02：开了浏览器的 26 个工具，她一次要发 3.4 万个词，上下文只开 32K，一小时 7 件项目失败 6 件
    b, h, popen = make(env)
    b.tick()
    assert b.ctx_floor() == 0 and lb.FIT_CTX == int(popen.calls[-1][popen.calls[-1].index("--fit-ctx") + 1])
    b.note_timings({"prompt_n": 900, "cache_n": 25000})                  # 平时一句：放得下，不用开长（还给想留了位置）
    assert b.prompt_max() == 25900 and b.ctx_need() >= b.ctx_floor() and b.ctx_floor() <= lb.FIT_CTX
    assert b.handle_trouble(b.url, "模型接口返回 400: " + OVERFLOW_400) is True and b.status == lb.READY
    fit = int(popen.calls[-1][popen.calls[-1].index("--fit-ctx") + 1])
    assert fit > 34234 and fit % 4096 == 0 and fit <= lb.CTX_MAX
    assert b.prompt_max() == 34234
    assert b.handle_trouble(b.url, OVERFLOW_400) is False                 # 同一次的错，几十秒内不再重开
    b.stop()
    b.start()                                                             # 记住了：下次开也这么长
    assert int(popen.calls[-1][popen.calls[-1].index("--fit-ctx") + 1]) == fit
    assert b.snapshot()[0]["prompt_max"] == 34234
    b._state["prompt_max"]["at"] -= lb.PROMPT_KEEP + 1                     # 一周没再发这么长：回到默认
    assert b.ctx_floor() == 0


def test_a_context_he_set_himself_is_left_alone(env):
    b, h, popen = make(env)
    b.tick()
    b.conf = lambda: lb.BrainConf(ctx=16384)
    assert b.handle_trouble(b.url, OVERFLOW_400) is False and b.prompt_max() == 34234


def test_models_ask_the_brain_to_grow_its_context_before_cutting_anything(monkeypatch):
    from yuandai import models as m
    sent = []

    def handler(req):
        body = json.loads(req.content)
        sent.append(len(body["messages"]))
        if len(sent) == 1:
            return httpx.Response(400, text=OVERFLOW_400)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    grew = []
    monkeypatch.setattr(m, "local_trouble", lambda url, text: grew.append(text) or True)
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    msgs = [{"role": "system", "content": "人设"}, {"role": "user", "content": "早"}, {"role": "assistant", "content": "早呀"},
            {"role": "user", "content": "去看看价格"}]
    assert c.chat(msgs)["content"] == "好"
    assert sent == [4, 4] and len(grew) == 1                              # 原样再问，以前的对话一句没丢


def test_a_context_that_fills_up_while_she_writes_also_grows(env):
    # 12-02 18:25：发的放得下，想着想着满了（500 Context size has been exceeded）
    b, h, popen = make(env)
    b.tick()
    full = "模型接口返回错误：{'code': 500, 'message': 'Context size has been exceeded.', 'type': 'server_error'}"
    assert b.handle_trouble(b.url, full) is True and b.status == lb.READY
    assert int(popen.calls[-1][popen.calls[-1].index("--fit-ctx") + 1]) > lb.FIT_CTX


def _sse(*chunks):
    body = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)


@pytest.mark.parametrize("spoke", [False, True])
def test_models_retry_a_full_context_only_if_nothing_was_said_yet(monkeypatch, spoke):
    from yuandai import models as m
    calls = []
    err = {"error": {"code": 500, "message": "Context size has been exceeded.", "type": "server_error"}}

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            first = [{"choices": [{"delta": {"content": "我先"}}]}] if spoke else [{"choices": [{"delta": {"reasoning_content": "想"}}]}]
            return _sse(*first, err)
        return _sse({"choices": [{"delta": {"content": "好"}}]})
    grew = []
    monkeypatch.setattr(m, "local_trouble", lambda url, text: grew.append(text) or True)
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    heard = []
    if spoke:
        with pytest.raises(RuntimeError):
            c.chat([{"role": "user", "content": "hi"}], on_text=heard.append)
        assert grew == [] and len(calls) == 1                             # 说出去了：不整句重来（会重复）
    else:
        assert c.chat([{"role": "user", "content": "hi"}], on_text=heard.append)["content"] == "好"
        assert len(grew) == 1 and len(calls) == 2


def test_models_retry_once_after_the_brain_fixed_itself(monkeypatch):
    from yuandai import models as m
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(500, json={"error": {"message": "decode() failed: vk::Device::allocateMemory: ErrorOutOfDeviceMemory"}})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    fixed = []
    monkeypatch.setattr(m, "local_trouble", lambda url, text: fixed.append(url) or True)
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    assert c.chat([{"role": "user", "content": "hi"}])["content"] == "好"
    assert len(calls) == 2 and fixed == ["http://127.0.0.1:8091/v1"]
    assert "显存不够" in m.explain_error("模型接口返回 500: ErrorOutOfDeviceMemory")


def test_old_engine_without_fit_does_not_put_every_layer_on_a_too_small_card(env):
    b, h, popen = make(env)
    b.runner = lambda cmd: DEVICES if "--list-devices" in cmd else "--mmproj FILE --flash-attn"
    b._caps.clear()
    b.model = {"path": str(env["model"]), "gb": 21.3, "blocks": 40}
    assert b.gpu_layers(lb.Profile()) == int(40 * (15.9 - 1 - 1.5) / 21.3)
    assert b.gpu_layers(lb.Profile(lean=2)) < b.gpu_layers(lb.Profile())
    b.model = {"path": str(env["model"]), "gb": 9.0, "blocks": 40}
    assert b.gpu_layers(lb.Profile()) == 999                              # 整个放得下：全放


def two_models(env):
    env["model"].unlink()
    root = env["tmp"] / "models"
    dense = sized(root / "Qwen3.8-27B-Heretic_RVN-IQ3_S-multilingual-mtp.gguf", 12.0, experts=0, name="Qwen3.8 27B", mtp=True)
    moe = sized(root / "Qwen3.6-35B-A3B-Uncensored-Q4_K_M.gguf", 19.7, experts=256, name="Qwen3.6 35B A3B")
    return dense, moe


def by_model(slow: str, slow_tg=4.0, fast_tg=20.0):
    def speed(args):
        m = args[args.index("-m") + 1] if "-m" in args else ""
        return (89.0, slow_tg) if slow in m else (400.0, fast_tg)
    return speed


def test_measured_speed_beats_the_guess(env):
    dense, moe = two_models(env)
    found = [{"path": str(p), "name": p.name} for p in (dense, moe)]
    assert lb.pick_model(found, HW)["path"] == str(dense)                 # 估的：27B 整个放得进显卡，能力更强
    real = {str(dense): {"write": 4.0, "read": 89.0, "turn": 56.0}}
    best = lb.pick_model(found, HW, measured=real.get)
    assert best["path"] == str(moe)                                       # 实测每秒才 4 个字：换能力也够的 MoE


def test_when_he_is_away_she_tries_a_model_that_might_be_faster(env):
    dense, moe = two_models(env)
    b, h, popen = make(env, speed=by_model("27B"))
    b.tick()
    assert b.model["path"] == str(dense)
    h["idle"] = True
    b.tick()                                                              # 先测一下现在这个
    assert b.measured(str(dense))["write"] == 4.0 and b.too_slow()
    b.tick()                                                              # 慢得没法用：不细调了，换 MoE 试一下：快得多 → 换过去
    assert b.model["path"] == str(moe) and b.status == lb.READY
    assert "换用了" in b.info()["switched"] and "实测每秒写 20 tok" in b.info()["switched"]
    rows = {r["name"]: r for r in b.info()["models"]}
    assert rows[dense.name]["measured"] and rows[moe.name]["using"]
    b.stop()
    b.model = {}
    b.start()
    assert b.model["path"] == str(moe)                                    # 记住了


def test_a_trial_that_is_not_faster_goes_back_and_is_not_repeated(env):
    dense, moe = two_models(env)
    b, h, popen = make(env, speed=by_model("27B", slow_tg=4.0, fast_tg=3.5))
    b.tick()
    h["idle"] = True
    b.tick()
    b.tick()
    assert b.model["path"] == str(dense) and b.status == lb.READY          # 试过了，不比原来快：换回来
    assert b.trial_target() is None
    for _ in range(4):
        b.tick()                                                          # 接着细调现在这个（太慢：多试一个单路的）
    assert all(c[c.index("-m") + 1] == str(dense) for c in popen.calls[-3:])   # 不再去试 MoE
    assert b.tuned() and any(r["profile"]["parallel"] == 1 for r in b._rec()["results"])


def test_extra_vram_room_shrinks_again_after_a_quiet_day(env):
    b, h, popen = make(env)
    b.tick()
    b.out_of_memory("x")
    rec = b._rec()
    assert rec["lean"] == 1
    rec["oom_at"] = time.time() - 2 * 86400
    assert b.initial_profile().lean == 0 and rec["lean"] == 0


def test_the_page_says_how_much_vram_other_programs_use(env):
    b, h, popen = make(env)
    b.tick()
    assert b.info()["vram"]["free"] == round(15800 / 1024, 1)


def test_size_labels():
    assert lb._size_b("35B-A3B") == (35.0, 3.0)
    assert lb._size_b("Qwen2.5-0.5B-Instruct")[0] == 0.5
    assert lb._size_b("Mixtral-8x7B")[0] > 40
    assert lb._size_b("gemma-3-12b-it")[0] == 12.0
    assert lb._size_b("Q4_K_M") == (0.0, 0.0)


def test_excluded_models_are_skipped_and_the_page_lists_why(env):
    m = shelf(env["tmp"] / "models")
    b, h, popen = make(env)
    b.tick()
    using = b.model["path"]
    assert Path(using).name in (env["model"].name, m["big"].name)
    h["c"] = lb.BrainConf(enabled=True, exclude=[env["model"].as_posix(), m["big"].as_posix()])
    b.restart()
    # 两个大 MoE 都不让用：27B 估计每秒只写 4.7（不到 10），用写得到 10 的里面最强的 gemma 12B，不用 4B 小模型
    # （12-07 以前 27B 把“能力够”的线拉高，gemma 成了“能力不够”，挑了写不到 10 的 27B）
    assert b.model["path"] == str(m["mid"])
    cmd = popen.calls[-1]
    assert cmd[cmd.index("-m") + 1] == str(m["mid"])
    rows = {r["name"]: r for r in b.info()["models"]}
    assert rows[m["big"].name]["verdict"] == "excluded" and rows[m["mid"].name]["using"]
    assert rows[m["dense"].name]["verdict"] == "ok" and "不到 10" in rows[m["dense"].name]["why"]
    assert rows[m["small"].name]["verdict"] == "weak"


def test_an_old_pick_is_redone_with_the_new_rule(env):
    m = shelf(env["tmp"] / "models")
    b, h, popen = make(env)
    b._state = {"model": str(m["small"])}                               # 以前的规则挑了个小的
    b.tick()
    assert b.model["path"] != str(m["small"]) and b._state["pick_v"] == lb.PICK_V
    b.stop()
    b.model = {}
    b._state["model"] = str(m["dense"])                                  # 新规则挑过的（或他固定的）：不再改
    b.tick()
    assert b.model["path"] == str(m["dense"])


def test_a_weak_model_open_in_locmodel_is_not_taken_over(env):
    m = shelf(env["tmp"] / "models")
    procs = [{"pid": 77, "exe": "C:\\LocModel\\llama-server.exe", "cmd": f'llama-server.exe -m "{m["small"]}"'}]
    b, _, _ = make(env, procs=procs)
    assert b.choose_model()["path"] != str(m["small"])


def test_page_can_exclude_without_restarting(app_state, env):
    st, c = app_state
    m = shelf(env["tmp"] / "models")
    c.post("/api/brain", json={"enabled": True})
    deadline = time.time() + 5
    while st.brain.status != lb.READY and time.time() < deadline:
        time.sleep(0.05)
    n = len(st.brain_popen.calls)
    r = c.post("/api/brain", json={"exclude": [str(m["small"])]})
    assert r.status_code == 200 and r.json()["conf"]["exclude"] == [str(m["small"])]
    time.sleep(0.3)
    assert len(st.brain_popen.calls) == n                                 # 排除的不是她在用的：不打断


# ---------------------------------------------------------------- MTP 整合在模型里 / 回答出毛病
def write_integrated(path: Path, blocks=5, layer=None, key=True, tensor=True):
    """像 llama.cpp 转换的 Qwen3.6-MTP：block_count 含 MTP 层，写 nextn_predict_layers，张量叫 blk.N.nextn.*"""
    arch = "qwen35moe"
    kv = [("general.architecture", 8, _s(arch)), ("general.name", 8, _s("Qwen3.6-35B-A3B")),
          (f"{arch}.block_count", 4, struct.pack("<I", blocks)),
          (f"{arch}.expert_count", 4, struct.pack("<I", 8))]
    if key:
        kv.append((f"{arch}.nextn_predict_layers", 4, struct.pack("<I", 1)))
    kv.append(("tokenizer.ggml.merges", 9, struct.pack("<IQ", 9, 2) + struct.pack("<IQ", 4, 1) + struct.pack("<I", 7)
               + struct.pack("<IQ", 4, 0)))                          # 数组的数组：要能跳过
    tensors = [f"blk.{i}.attn_q.weight" for i in range(blocks - 1)]
    if tensor:
        tensors.append(f"blk.{blocks - 1 if layer is None else layer}.nextn.enorm.weight")
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv))
    for k, t, v in kv:
        out += _s(k) + struct.pack("<I", t) + v
    for t in tensors:
        out += _s(t) + struct.pack("<I", 1) + struct.pack("<Q", 16) + struct.pack("<IQ", 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    return path


def test_mtp_merged_into_the_model_file_is_found(tmp_path):
    a = lb.read_gguf(write_integrated(tmp_path / "a.gguf"))                     # 只有 enorm、不是 eh_proj
    assert a["mtp"] is True and a["mtp_layers"] == 1 and a["blocks"] == 5
    assert lb.read_gguf(write_integrated(tmp_path / "b.gguf", tensor=False))["mtp"] is True   # 只写了层数
    assert lb.read_gguf(write_integrated(tmp_path / "c.gguf", key=False, layer=2))["mtp"] is True  # 层号不一样
    assert lb.read_gguf(write_integrated(tmp_path / "d.gguf", key=False, tensor=False))["mtp"] is False


def test_mtp_head_with_another_name_but_not_a_whole_model(tmp_path):
    model = write_gguf(tmp_path / "Qwen3.6-27B-Q4_K_M.gguf", mtp=False)
    (tmp_path / "Qwen3.6-27B-MTP-head-Q8_0.gguf").write_bytes(b"GGUF" + b"0" * 100)
    assert lb.sidecars(model)["mtp"].endswith("MTP-head-Q8_0.gguf")
    (tmp_path / "Qwen3.6-27B-MTP-head-Q8_0.gguf").unlink()
    write_gguf(tmp_path / "Qwen3.6-27B-Q4_K_M-mtp.gguf", mtp=True)            # 一样大：是完整模型
    assert lb.sidecars(model)["mtp"] == ""


def test_settings_page_says_why_mtp_is_off(env):
    b, h, _ = make(env)
    b.tick()
    assert b.info()["mtp_reason"].startswith("MTP 开着（整合在模型文件里")
    old = "--fit-ctx N --mmproj FILE"                                           # LocModel 带的旧引擎：不认 draft-mtp
    b.runner = lambda cmd: DEVICES if "--list-devices" in cmd else old
    b._caps.clear()
    b.restart()
    info = b.info()
    assert info["has_mtp"] and not info["can_mtp"] and "引擎版本太老" in info["mtp_reason"]
    plain = write_gguf(env["tmp"] / "m3" / "Plain-Q4_K_M.gguf", mtp=False)
    h["c"] = lb.BrainConf(enabled=True, gguf=str(plain))
    b.restart()
    assert "没有 MTP 头" in b.info()["mtp_reason"]


def test_old_engine_with_an_mtp_model_fetches_a_new_engine_once_a_day(env, monkeypatch):
    b, h, _ = make(env)
    b.runner = lambda cmd: DEVICES if "--list-devices" in cmd else "--fit-ctx N"
    b.tick()
    got = []
    monkeypatch.setattr(b, "download_engine", lambda wait=False: got.append(1) or {})
    b.tick()
    b.tick()
    assert got == [1]


def test_selftest_catches_mtp_repeating_the_last_answer_and_turns_it_off(env):
    b, h, popen = make(env, broken=lambda args: "--spec-type" in args)       # 开着 MTP 就重复上一句
    b.tick()
    assert b.status == lb.READY
    assert "--spec-type" in popen.calls[0] and "--spec-type" not in popen.calls[-1]
    info = b.info()
    assert not info["profile"]["mtp"] and "回答会乱" in info["mtp_reason"]
    assert info["selftest"]["ok"] is True                                     # 换了以后再测：过了
    n = len(popen.calls)
    b.stop()
    b.start()                                                                 # 记住了：下次直接不开 MTP、也不再自检
    assert "--spec-type" not in popen.calls[-1] and len(popen.calls) == n + 1


def test_selftest_falls_back_to_safe_mode_then_just_tells_him(env):
    b, h, popen = make(env, broken=lambda args: True, mtp=False)
    b.tick()
    assert b.status == lb.READY
    last = popen.calls[-1]
    assert last[last.index("-np") + 1] == "1" and "-ctk" not in last and "--cache-reuse" not in last
    info = b.info()
    assert info["safe"] and info["broken"] and info["profile"]["safe"]


def test_selftest_passes_quietly_once_per_setting(env):
    b, h, popen = make(env)
    b.tick()
    assert b._fake["quiz"] == len(lb.QUIZ) and b.info()["selftest"]["ok"]
    b.stop()
    b.start()
    assert b._fake["quiz"] == len(lb.QUIZ)


def test_quiz_ok():
    assert lb.quiz_ok("<think>嗯</think>42", ("42",), "apple") is True
    assert lb.quiz_ok("apple", ("42",), "apple") is False
    assert lb.quiz_ok("", ("42",), "apple") is None


def test_glitch_in_chat_waits_until_she_is_done_then_restarts_without_mtp(env):
    b, h, popen = make(env)
    b.tick()
    assert b.profile.mtp
    h["busy"] = True
    b.glitch("echo", "上一句")
    n = len(popen.calls)
    b.tick()
    assert len(popen.calls) == n                         # 她还在说：不重开
    h["busy"] = False
    b.tick()
    assert len(popen.calls) == n + 1 and "--spec-type" not in popen.calls[-1]
    assert b.info()["glitches"] == 1


def test_repeated_glitches_without_mtp_switch_to_safe_mode(env):
    b, h, popen = make(env, mtp=False)
    b.tick()
    b.glitch("echo")
    b.tick()
    assert "-ctk" in popen.calls[-1]                     # 第一次：只是重开清掉状态
    b.glitch("echo")
    b.tick()
    assert "-ctk" not in popen.calls[-1] and b.profile.safe


def test_tuning_does_not_restart_when_he_comes_back_mid_way(env):
    b, h, popen = make(env)
    b.tick()
    calls = {"n": 0}

    def idle():
        calls["n"] += 1
        return calls["n"] <= 1                           # 试第一种的时候他就回来了
    b.idle = idle
    b.tune()
    n = len(popen.calls)
    assert b.status == lb.READY and b._fake["quiz"] >= len(lb.QUIZ)
    b.tune()
    assert len(popen.calls) == n                         # 他在：开着能用就不换


# ---------------------------------------------------------------- 每句话想不想
def capture(status_first=200, body_first=None):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        if len(seen) == 1 and status_first != 200:
            return httpx.Response(status_first, json=body_first or {})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    return seen, httpx.MockTransport(handler)


def test_local_requests_carry_the_thinking_switch_and_budget():
    seen, t = capture()
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:8091/v1", model=lb.ALIAS), transport=t)
    thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    thinking(True, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    c.chat([{"role": "user", "content": "嗨"}])
    assert seen[0]["chat_template_kwargs"] == {"enable_thinking": False} and "thinking_budget_tokens" not in seen[0]
    assert seen[1]["chat_template_kwargs"] == {"enable_thinking": True} and "thinking_budget_tokens" not in seen[1]
    assert "chat_template_kwargs" not in seen[2]


def test_cloud_requests_never_carry_it():
    seen, t = capture()
    c = OpenAICompatibleClient(Settings(base_url="https://api.deepseek.com/v1", model="deepseek-flash", api_key="k"),
                               transport=t)
    thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    assert "chat_template_kwargs" not in seen[0]


def test_a_server_that_rejects_it_gets_one_retry_without():
    seen, t = capture(400, {"error": {"message": "Unrecognized request argument: chat_template_kwargs"}})
    c = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:1234/v1", model="m"), transport=t, retry_waits=())
    r = thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    assert r["content"] == "好" and "chat_template_kwargs" not in seen[1]
    thinking(False, lambda: c.chat([{"role": "user", "content": "嗨"}]))
    assert "chat_template_kwargs" not in seen[2]


def test_needs_thought_heuristic():
    """12-07 他：先保证正确再求快——反过来判断：明摆着的闲聊不想，别的都想。"""
    for chat in ("今天好累啊", "晚安～", "你好呀", "嗯嗯", "哈哈哈哈", "谢谢宝贝", "我回来啦", "抱抱🥺", "好的！", ""):
        assert not needs_thought(chat), chat
    for hard in ("这两个方案哪个好？", "帮我算一下 128*3 是多少", "为什么我总是睡不好", "长" * 130,
                 "北京是首都吗", "1公里多少米", "明天几点的火车", "Python 的 GIL 是什么", "他说的对不对",
                 "今天上班被老板骂了，说我方案写得太烂，我是不是该换工作"):
        assert needs_thought(hard), hard


def test_agent_think_mode_follows_the_setting():
    from types import SimpleNamespace

    from yuandai.agent import Agent
    fake = SimpleNamespace(settings=SimpleNamespace(thinking="auto"))
    assert Agent._think_mode(fake, "chat") is True and Agent._think_mode(fake, False) is False
    fake.settings.thinking = "off"
    assert Agent._think_mode(fake, True) is False
    fake.settings.thinking = "on"
    assert Agent._think_mode(fake, False) is True
    fake.settings.thinking = "server"
    assert Agent._think_mode(fake, True) is None


# ---------------------------------------------------------------- 设置页：一个开关
@pytest.fixture
def app_state(env):
    from yuandai.server import AppState, create_app
    tmp = env["tmp"]
    work = tmp / "work"
    work.mkdir()
    cfg = tmp / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp / 'data'}\n", encoding="utf-8")
    s = AppState(config_path=cfg, env_path=tmp / ".env", local_path=tmp / "data" / "settings.local.yaml", environ={})
    s.mind_every = None
    s.brain_every = 0
    s.brain_popen = Popen()
    s.brain_transport = server_transport()[1]
    s.brain_runner = runner
    s.brain_processes = lambda: []
    s.brain_hardware = lambda: {"gpu": "RX 9060 XT", "vram_gb": 15.9, "ram_gb": 31.9}
    s.brain_roots = lambda: [tmp / "models"]
    s.brain = None
    s.reload()
    app = create_app(s, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        yield s, c


def test_one_switch_turns_it_on_and_switches_the_models(app_state, env):
    st, c = app_state
    info = c.get("/api/brain").json()
    assert info["status"] == lb.OFF and info["thinking"] == "auto" and info["used_by"] == []
    r = c.post("/api/brain", json={"enabled": True})
    assert r.status_code == 200, r.text
    assert st.settings.base_url == "http://127.0.0.1:8091/v1" and st.settings.model == lb.ALIAS
    assert r.json()["used_by"] == ["日常"]                       # 不再另设复杂任务 / 后台的模型（那些没有界面）
    assert "routing" not in cfg.read_local_settings(st.local_path)
    deadline = time.time() + 5
    while st.brain.status != lb.READY and time.time() < deadline:
        time.sleep(0.05)
    assert st.brain.status == lb.READY, (st.brain.status, st.brain.error)
    info = c.get("/api/brain").json()
    assert info["model"]["name"] == env["model"].name and info["vision"] and info["profile"]["mtp"]
    r = c.post("/api/brain", json={"thinking": "off"})
    assert r.status_code == 200 and st.settings.thinking == "off"
    r = c.post("/api/brain", json={"gguf": str(env["model"]) + "x"})
    assert r.status_code == 400
    r = c.post("/api/brain", json={"enabled": False})
    assert r.status_code == 200 and st.brain.status == lb.OFF


def test_concurrent_brain_settings_do_not_overwrite_each_other(app_state, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock

    st, client = app_state
    writing = Event()
    release = Event()
    second_started = Event()
    second_read = Event()
    guard = Lock()
    writes = []
    original = cfg.write_local_settings
    original_read = cfg.read_local_settings

    def watched_read(*args, **kwargs):
        if writing.is_set() and not release.is_set():
            second_read.set()
        return original_read(*args, **kwargs)

    def delayed_write(local, path):
        with guard:
            writes.append(local.get("brain", {}).copy())
            first = len(writes) == 1
        if first:
            writing.set()
            assert release.wait(5), "test did not release the first write"
        return original(local, path)

    monkeypatch.setattr(cfg, "write_local_settings", delayed_write)
    monkeypatch.setattr(cfg, "read_local_settings", watched_read)

    def submit_second():
        second_started.set()
        return client.post("/api/brain", json={"vision": False})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, "/api/brain", json={"mtp": False})
        try:
            assert writing.wait(5)
            second = pool.submit(submit_second)
            assert second_started.wait(5)
            assert not second_read.wait(0.3), "another save read stale settings during the first write"
        finally:
            release.set()
        assert first.result(timeout=10).status_code == 200
        assert second.result(timeout=10).status_code == 200
    conf = cfg.read_local_settings(st.local_path)["brain"]
    assert conf["mtp"] is False and conf["vision"] is False


@pytest.mark.parametrize("first,second", [
    (("/api/free_pool", {"enabled": False}), ("/api/model/auto-stronger", {"on": False})),
    (("/api/model/auto-stronger", {"on": False}), ("/api/brain", {"mtp": False})),
    (("/api/brain", {"mtp": False}), ("/api/free_pool", {"enabled": False})),
])
def test_model_setting_endpoints_serialize_shared_file(app_state, monkeypatch, first, second):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock

    st, client = app_state
    writing, release, second_started, second_read = Event(), Event(), Event(), Event()
    guard = Lock()
    original_write, original_read = cfg.write_local_settings, cfg.read_local_settings
    writes = 0

    def watched_read(*args, **kwargs):
        if writing.is_set() and not release.is_set():
            second_read.set()
        return original_read(*args, **kwargs)

    def delayed_write(local, path):
        nonlocal writes
        with guard:
            writes += 1
            initial = writes == 1
        if initial:
            writing.set()
            assert release.wait(5), "test did not release first save"
        return original_write(local, path)

    monkeypatch.setattr(cfg, "write_local_settings", delayed_write)
    monkeypatch.setattr(cfg, "read_local_settings", watched_read)

    def send_second():
        second_started.set()
        return client.post(second[0], json=second[1])

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(client.post, first[0], json=first[1])
        try:
            assert writing.wait(5)
            b = pool.submit(send_second)
            assert second_started.wait(5)
            assert not second_read.wait(0.3), "different endpoint read stale settings during a save"
        finally:
            release.set()
        assert a.result(timeout=10).status_code == 200
        assert b.result(timeout=10).status_code == 200
    local = original_read(st.local_path)
    for path, _ in (first, second):
        if path == "/api/free_pool":
            assert local["free_pool"]["enabled"] is False
        elif path == "/api/model/auto-stronger":
            assert local["auto_stronger"] is False
        else:
            assert local["brain"]["mtp"] is False


def test_brain_provider_is_listed(app_state):
    _, c = app_state
    assert "yuandai" in [p["id"] for p in c.get("/api/state").json()["providers"]]


# ---------------------------------------------------------------- 网络（#65）
def test_engine_comes_through_the_china_accelerator_when_github_is_blocked(env, monkeypatch):
    import hashlib
    import shutil
    shutil.rmtree(env["engine"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"build/bin/{lb.exe_name()}", "binary")
    data = buf.getvalue()
    monkeypatch.setattr(lb, "asset_patterns", lambda nvidia=None: [("bin-win-vulkan-x64.zip", "")])
    _, server = server_transport()
    url = "https://github.com/ggml-org/llama.cpp/releases/download/b12833/llama-b12833-bin-win-vulkan-x64.zip"
    releases = [{"tag_name": "b12833", "assets": [
        {"name": "llama-b12833-bin-win-vulkan-x64.zip", "browser_download_url": url, "size": len(data),
         "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]}]

    def handler(req):
        if req.url.host in ("api.github.com", "github.com"):
            raise httpx.ConnectError("blocked")                         # 国内没代理：GitHub 不通
        if req.url.host == "gh-proxy.com":
            inner = str(req.url).split("gh-proxy.com/", 1)[1]
            if "api.github.com" in inner:
                return httpx.Response(200, json=releases)
            return ranged(data, req)
        if req.url.host in ("ghfast.top", "ghproxy.net"):
            return httpx.Response(200, content=b"<html>busy</html>")
        return server.handle_request(req)
    b, _, popen = make(env)
    b.transport = httpx.MockTransport(handler)
    b.tick()
    assert b.engine_path() is not None and "b12833" in str(b.engine_path()), b.job
    assert b.status == lb.READY and popen.calls


def test_network_page_saves_and_tests(app_state, monkeypatch):
    from yuandai.net import NET
    st, c = app_state
    monkeypatch.setattr(NET, "locked", False)
    monkeypatch.setattr(NET, "probe", lambda p: p == 7897)
    monkeypatch.setattr(NET, "registry", lambda: "")
    monkeypatch.setattr(NET, "environ", {})
    try:
        r = c.post("/api/network", json={"mode": "auto"})
        assert r.status_code == 200 and r.json()["proxy"] == "http://127.0.0.1:7897"
        assert "Clash Verge" in r.json()["source"]
        assert c.post("/api/network", json={"mode": "manual", "proxy": ""}).status_code == 400
        assert c.post("/api/network", json={"mode": "manual", "proxy": "socks5://127.0.0.1:7891"}).status_code == 400
        r = c.post("/api/network", json={"mode": "manual", "proxy": "127.0.0.1:7890"})
        assert r.json()["proxy"] == "http://127.0.0.1:7890" and st.settings.network["mode"] == "manual"
        monkeypatch.setattr(NET, "check", lambda: [{"name": "GitHub", "direct": None, "proxy": 300, "route": "proxy"}])
        assert c.post("/api/network/check").json()["sites"][0]["proxy"] == 300
        assert c.get("/api/network").json()["mode"] == "manual"
    finally:
        NET.configure("off")
        NET.locked = True


LIVE_LOG = ("prompt eval time =   90000.00 ms /  8000 tokens (   11.25 ms per token,    88.90 tokens per second)\n"
            "       eval time =   40000.00 ms /   160 tokens (  250.00 ms per token,     4.00 tokens per second)\n")


def test_real_chat_speed_from_the_log_makes_her_switch_right_away(env):
    dense, moe = two_models(env)
    b, h, popen = make(env, speed=by_model("27B"))
    b.tick()
    assert b.model["path"] == str(dense) and not b.too_slow()            # 还没测过速，他也一直在
    with open(b.log_path, "a", encoding="utf-8") as f:                   # 真实聊天：一句要一分多钟
        f.write(LIVE_LOG)
    b.tick()                                                              # 记下真实速度，马上换（不等他走开）
    assert b.live(str(dense))["write"] == 4.0
    assert b.model["path"] == str(moe) and b.status == lb.READY
    assert "换用了" in b.info()["switched"] and "每秒 4.0 tok" in b.info()["switched"]


def test_slow_models_still_think_and_slowness_is_reported(env):
    """12-07 他：先保证质量和正确，再求快；能等多久不是固定的。以前写得慢的模型想的上限是 0，一句都不想。"""
    b, h, popen = make(env)
    b.tick()
    assert not hasattr(b, "think_cap") and "think_cap" not in b.info()
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": 4.0, "read": 89.0}
    assert b.too_slow() and b.info()["too_slow"]                          # 慢照样说，但不拿“不想”来省时间
    assert b._reserve() == lb.THINK_ROOM + 1536                           # 上下文里给想留够位置


def test_free_vram_is_what_counts_when_choosing(env):
    b, h, popen = make(env)
    b.tick()
    b.vram = {"total": 15.9, "free": 11.3, "at": time.time()}
    assert b.hw_now()["vram_gb"] == 12.3 and b.hardware()["vram_gb"] > 15


def test_thinking_has_no_length_cap_on_the_brain():
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    thinking(True, lambda: c.chat([{"role": "user", "content": "hi"}]))
    assert sent[-1]["chat_template_kwargs"] == {"enable_thinking": True} and "thinking_budget_tokens" not in sent[-1]


def test_prompt_reading_progress_reaches_the_caller():
    from yuandai import models as m
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        lines = [{"choices": [], "prompt_progress": {"total": 1000, "cache": 200, "processed": 600, "time_ms": 4000}},
                 {"choices": [], "prompt_progress": {"total": 1000, "cache": 200, "processed": 1000, "time_ms": 8000}},
                 {"choices": [{"delta": {"content": "好"}}]}]
        body = "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    got, text = [], []
    out = m.with_progress(lambda d, t, sec: got.append((d, t, sec)),
                          lambda: m.chat_with(c, [{"role": "user", "content": "hi"}], None, text.append))
    assert out["content"] == "好" and sent[-1]["return_progress"] is True
    assert got == [(400, 800, 4.0), (800, 800, 8.0)]


def test_a_slow_brain_runs_a_single_slot(env):
    write_gguf(env["model"], mtp=False)                                   # 带 MTP 的本来就只开一路
    b, h, popen = make(env)
    b.tick()
    cmd = popen.calls[-1]
    assert cmd[cmd.index("-np") + 1] == "2"
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": 7.0, "read": 64.0}
    assert b.too_slow() and b.trial_target() is None
    b.tick()                                                              # 太慢、也没别的可换：只开一路重开
    cmd = popen.calls[-1]
    assert cmd[cmd.index("-np") + 1] == "1" and "--kv-unified" not in cmd and b.status == lb.READY
    n = len(popen.calls)
    b.tick()
    assert len(popen.calls) == n                                          # 不再反复重开
    slow = b.info()["slow"]
    assert slow["next"] == "" and slow["write"] == 7.0 and slow["turn"] > lb.TURN_BAD
    assert b.context_chars() == 16000                                     # 读得慢：发给它的内容少一点


def test_reading_speed_limits_how_much_is_sent(env):
    from yuandai import context
    b, h, popen = make(env)
    b.tick()
    assert b.context_chars() is None
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": 30.0, "read": 200.0}
    assert b.context_chars() == int(200 * lb.TURN_BAD * 3)

    class L:
        local = True
        settings = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    old = context.local_budget
    try:
        context.local_budget = b.context_chars
        assert context.default_budget(L()) == int(200 * lb.TURN_BAD * 3)
        L.settings = Settings(base_url="http://127.0.0.1:1234/v1", model="qwen", api_key="x")
        assert context.default_budget(L()) == context.DEFAULT_LOCAL      # 别的本机程序：不管
    finally:
        context.local_budget = old


def test_long_thinking_is_not_cut_off_only_a_loop_is(monkeypatch):
    """想得长不截断（以前超了上限就把想的扔掉直接答）；同一段话一遍遍重复（原地打转）才停下改成直接答。"""
    from yuandai import models as m
    sent = []
    mode = {"loop": False}

    def handler(req):
        body = json.loads(req.content)
        sent.append(body)
        if body["chat_template_kwargs"]["enable_thinking"]:
            if mode["loop"]:
                lines = [{"choices": [{"delta": {"reasoning_content": "我再检查一下第三步的计算是否正确，然后得出结论。"}}]}
                         for _ in range(400)]
            else:
                lines = [{"choices": [{"delta": {"reasoning_content": f"第{i}步：推导新的一段内容，编号{i * 7919}。"}}]}
                         for i in range(600)]
            lines.append({"choices": [{"delta": {"content": "想完了的回答"}}]})
        else:
            lines = [{"choices": [{"delta": {"content": "直接答"}}]}]
        text = "".join(f"data: {json.dumps(x, ensure_ascii=False)}\n\n" for x in lines) + "data: [DONE]\n\n"
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    thought = []
    out = thinking(True, lambda: m.chat_with(c, [{"role": "user", "content": "hi"}], None, None,
                                             on_reasoning=thought.append))
    assert out["content"] == "想完了的回答" and len(sent) == 1
    assert sum(len(t) for t in thought) > 10000                           # 想了一万多字也让它想完
    mode["loop"], thought[:] = True, []
    out = thinking(True, lambda: m.chat_with(c, [{"role": "user", "content": "hi"}], None, None,
                                             on_reasoning=thought.append))
    assert out["content"] == "直接答" and len(sent) == 3
    assert sum(len(t) for t in thought) < 3000                            # 打转一被看出来就停


def test_loop_watch_only_flags_real_repetition():
    from yuandai.models import LoopWatch
    w = LoopWatch()
    assert not any(w.feed(f"第{i}点，换个角度看，数据是 {i * 31}。") for i in range(2000))
    w = LoopWatch()
    assert any(w.feed("嗯，让我想想这个问题应该怎么回答比较好。") for _ in range(200))
    w = LoopWatch()
    assert not any(w.feed("——") for _ in range(2000))                    # 一长串分隔线不算想的内容在打转


def test_background_requests_wait_until_she_has_answered():
    import threading
    from yuandai import models as m
    order = []

    def handler(req):
        order.append(json.loads(req.content)["messages"][0]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    started = threading.Event()

    def turn():
        started.set()
        time.sleep(0.6)
        c.chat([{"role": "user", "content": "聊天"}])                      # 同一轮里的请求：不用等
        order.append("答完")

    t = threading.Thread(target=lambda: m.foreground_turn(turn))
    t.start()
    started.wait()
    c.chat([{"role": "user", "content": "整理记忆"}])                      # 后台：等她答完再发
    t.join()
    assert order == ["聊天", "答完", "整理记忆"]


def test_work_handed_to_another_thread_during_her_turn_does_not_wait_for_itself():
    from yuandai import models as m
    from yuandai.agent import wait_for
    sent = []

    def handler(req):
        sent.append(1)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    t0 = time.monotonic()
    how, _ = m.foreground_turn(lambda: wait_for(lambda: c.chat([{"role": "user", "content": "工具里问一下"}]), 30,
                                                lambda: False))
    assert how == "ok" and sent and time.monotonic() - t0 < 5


# ---------------------------------------------------------------- 他能等多久、规则管不了时自己想办法（#74）
def test_patience_is_learned_from_how_he_reacts(tmp_path):
    from yuandai.patience import Patience, sounds_impatient
    p = Patience(tmp_path / "p.json")
    assert p.seconds("chat") == 25.0 and p.seconds("task") == 150.0
    p.observe("chat", 20, "nudged")                                       # 等了 20 秒就催了
    assert p.seconds("chat") < 25 and p.info()["chat"]["impatient"] == 1
    low = p.seconds("chat")
    for _ in range(5):
        p.observe("chat", 60, "quiet")                                    # 后来等一分钟也没说什么
    assert p.seconds("chat") > low
    assert Patience(tmp_path / "p.json").seconds("chat") == p.seconds("chat")   # 记住了
    p.observe("chat", 1, "stopped")
    assert p.seconds("chat") >= 8.0                                       # 不会低得离谱
    assert sounds_impatient("怎么这么慢") and sounds_impatient("？？") and sounds_impatient("在吗")
    assert not sounds_impatient("帮我查一下明天的天气") and not sounds_impatient("慢慢来，" + "不急" * 30)
    assert not sounds_impatient("你慢慢想") and not sounds_impatient("从北京到上海要多久")


def test_slowness_is_judged_against_his_patience(env):
    b, h, popen = make(env)
    b.tick()
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": 20.0, "read": 300.0}
    assert b.speed_now()["turn"] == 12.5 and not b.too_slow()
    b.patience_fn = lambda: 10.0                                          # 他只能等 10 秒
    assert b.too_slow()


def test_doctor_plan_parsing():
    from yuandai import brain_doctor as d
    plan = d.parse('<think>嗯</think>好的：{"diagnosis": "显存被占", "actions": [{"do": "try_settings", "vision": false}, '
                   '{"x": 1}], "tell_him": "关掉 UE"} 以上')
    assert plan["diagnosis"] == "显存被占" and plan["actions"] == [{"do": "try_settings", "vision": False}]
    assert plan["tell_him"] == "关掉 UE"
    assert d.parse("不知道")["actions"] == []


def test_when_rules_run_out_she_works_out_a_fix_and_keeps_it_only_if_faster(env):
    def speed(args):
        ub = args[args.index("-ub") + 1] if "-ub" in args else "512"
        return (900.0, 30.0) if ub == "2048" else (90.0, 7.0)
    b, h, popen = make(env, speed=speed)
    asked = []

    def advisor(prompt):
        asked.append(prompt)
        return json.dumps({"diagnosis": "读长提示慢：批太小", "tell_him": "",
                           "actions": [{"do": "try_settings", "ubatch": 2048},
                                       {"do": "switch_model", "path": "/nope.gguf"}]}, ensure_ascii=False)
    b.advisor = advisor
    b.tick()
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": 7.0, "read": 60.0}
    assert "太慢" in b.problem_now()
    b.tick()                                                              # 规则没别的办法了：自己想
    assert asked and "## 电脑" in asked[0] and "## 现在用的" in asked[0] and "他能等多久" in asked[0]
    adv = b.info()["advice"]
    assert adv["diagnosis"] == "读长提示慢：批太小"
    assert "留下了" in adv["results"][0] and "不能用" in adv["results"][1]
    assert b.profile.ubatch == 2048 and b._rec()["best"]["ubatch"] == 2048
    n = len(asked)
    b.tick()
    assert len(asked) == n                                                # 同一个问题半天内不重复想


def test_a_fix_that_does_not_help_is_undone(env):
    b, h, popen = make(env, speed=lambda args: (90.0, 7.0))
    b.advisor = lambda prompt: json.dumps({"diagnosis": "试试关看图", "tell_him": "",
                                           "actions": [{"do": "try_settings", "vision": False}]})
    b.tick()
    before = b.profile
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": 7.0, "read": 60.0}
    b.tick()
    assert "改回去了" in b.info()["advice"]["results"][0]
    assert b.profile == before and b.status == lb.READY
    assert "--mmproj" in popen.calls[-1]                                  # 看图还开着
    past = b._state["doctor"][-1]
    assert past["results"] and past["diagnosis"] == "试试关看图"           # 记下来，下次想的时候看得到


def test_the_app_learns_his_patience_from_stops_and_complaints(app_state):
    st, c = app_state
    assert st.patience is not None and st.brain.patience_fn() == 25.0
    st.turn_begin()
    st._turn["t0"] -= 20
    st.turn_stopped()                                                     # 等了 20 秒按了停止
    st.turn_end(None)
    after_stop = st.patience.seconds("chat")
    assert after_stop < 25.0

    class R:
        ok, tool_calls = True, 0
    st.turn_begin()
    st._turn["t0"] -= 15
    st.turn_end(R())
    st.heard("怎么这么慢")                                                # 刚答完就嫌慢
    assert st.patience.seconds("chat") < after_stop
    st.heard("好的谢谢")
    info = c.get("/api/brain").json()
    assert info["patience"]["chat"]["impatient"] == 2 and info["patience_s"] == round(st.patience.seconds("chat"))
    assert info["prefer"] == "ability" and info["wait_ok"] == info["patience_s"]   # 12-06：能力优先按 tok/s 挑，不再有“一句 150 秒”


# ---------------------------------------------------------------- #76 最优解：他等得起的里面最强的；按模型放的位置看该有多快
LOAD_LOG = """\
llama_model_load_from_file_impl: using device Vulkan0 (AMD Radeon RX 9060 XT) (0000:03:00.0) - 11520 MiB free
load_tensors: offloaded 41/41 layers to GPU
load_tensors:      Vulkan0 model buffer size =  9728.00 MiB
load_tensors:   CPU_Mapped model buffer size = 10752.00 MiB
llama_kv_cache:    Vulkan0 KV buffer size =   340.00 MiB
llama_context: graph (pp bs=512, tg bs=1): nodes = 3011 / 2900, splits = 82 / 41, input objects = 3, input tensors = 4
system_info: n_threads = 8 (n_threads_batch = 8) / 16 | Vulkan : 1 |
main: server is listening on http://127.0.0.1:8091
"""
MOE = {"params": 35e9, "expert_params": 33e9, "experts": 256, "experts_used": 8}


def test_load_report_reads_where_the_engine_put_the_model():
    r = lb.load_report(LOAD_LOG)
    assert r["gpu_gb"] == 9.5 and r["cpu_gb"] == 10.5 and r["layers"] == r["layers_all"] == 41
    assert r["kv_gpu_gb"] == 0.33 and r["splits"] == 41 and r["threads"] == 8
    assert r["device"] == "AMD Radeon RX 9060 XT" and r["free_gb"] == 11.2
    assert lb.load_report("llama_new_context_with_model: graph splits = 3\n")["splits"] == 3    # 旧版的写法
    assert lb.load_report("") == {}


def test_ideal_speed_counts_only_the_experts_it_uses():
    rep = lb.load_report(LOAD_LOG)
    moe = lb.ideal_speed(MOE, rep)
    dense = lb.ideal_speed({"params": 27e9}, {"gpu_gb": 13.0, "cpu_gb": 3.5, "layers": 52, "layers_all": 64})
    assert moe > 50                       # 每个字只读 8/256 个专家：一半放内存也很快
    assert 3 < dense < 15                 # 稠密模型有一块在内存：每个字都要 CPU 读一遍，慢
    assert lb.ideal_speed(MOE, {}) == 0.0


def test_the_best_is_the_strongest_he_can_wait_for(tmp_path):
    m = shelf(tmp_path)
    found = [{"path": str(m[k]), "name": m[k].name} for k in ("big", "dense", "small")]
    roomy = lb.pick_model(found, HW, wait=300)
    assert roomy["path"] == str(m["dense"]) and "能力最强" in roomy["why"]       # 等得起：27B 稠密更聪明
    hurry = lb.pick_model(found, HW, wait=25)
    assert hurry["path"] == str(m["big"])                                         # 等不了那么久：MoE
    real = {str(m["big"]): {"write": 7.0, "read": 128.0, "turn": 33.1}}           # 他电脑上实测的
    worst = lb.pick_model(found, HW, measured=real.get, wait=25)
    assert worst["path"] == str(m["big"]) and "最快" in worst["why"]              # 都等不了：挑最快的（不挑小模型）
    rows = {Path(r["path"]).name: r for r in lb.rank_models(found, HW, wait=25)}
    assert "比你能等的久" in rows[m["dense"].name]["why"]


class LogPopen(Popen):
    """像真的 llama-server：开起来时把“模型放在哪”写进运行记录。"""

    def __call__(self, cmd, stdout=None, **kw):
        self.calls.append(cmd)
        if stdout is not None:
            stdout.write(LOAD_LOG)
            stdout.flush()
        p = FakeProc(None)
        self.procs.append(p)
        return p


def test_far_below_what_the_machine_should_do_she_tries_other_settings(env):
    popen = LogPopen()
    # 压缩的缓存在这块卡上落到了 CPU：带 q8_0 的每秒 5 个字，不压缩的 20 个
    b, h, _ = make(env, popen=popen, speed=lambda args: (100.0, 5.0 if "q8_0" in args else 20.0))
    b.tick()
    assert b.status == lb.READY and b.placement["cpu_gb"] == 10.5
    b.model.update(MOE)
    h["idle"] = True
    b.tick()                                                   # 先按原来的几种设置试
    assert b.tuned() is False and b.underperforming()          # 试完了才知道：比该有的慢太多 → 还有该试的
    lag = b.lag()
    assert lag["ratio"] < lb.UNDER and lag["real"] == 5.0
    assert "缓存不压缩" in " ".join(lb.Profile(kv=k).name() for k in ("f16",))
    b.tick()
    assert b.profile.kv == "f16"                               # 不压缩快 4 倍：留下
    assert "-ctk" not in popen.calls[-1]
    assert any("off" == c[c.index("-fa") + 1] for c in popen.calls if "-fa" in c)   # flash attention 也排除过
    info = b.info()
    assert info["placement"]["gpu_gb"] == 9.5 and info["lag"]["real"] == 20.0
    assert "显卡里 9.5 GB" in b._where()


def test_settings_found_faster_stay_and_the_doctor_can_pick_them(env):
    b, h, popen = make(env, popen=LogPopen())
    b.tick()
    b._rec()["best"] = asdict(lb.Profile(parallel=1, lean=1, kv="f16", fa=False))
    b._rec()["done"] = time.time()
    assert b.initial_profile().lean == 1                       # 试出来多留显存反而快：留着
    cmd = b.command(lb.Profile(kv="f16", fa=False, mm_cpu=True))
    assert "-ctk" not in cmd and cmd[cmd.index("-fa") + 1] == "off"
    assert "--no-mmproj-offload" not in cmd                    # 引擎不认这个参数：不加
    b._caps = {k: {**v, "mmproj_offload": True} for k, v in b._caps.items()}
    assert "--no-mmproj-offload" in b.command(lb.Profile(kv="f16", fa=False, mm_cpu=True))
    from yuandai import brain_doctor
    text = brain_doctor.report(b, "比该有的慢很多")
    assert "模型实际放在哪" in text and "计算图拆成 41 段" in text and "kv" in brain_doctor.ACTIONS


# ---------------------------------------------------------------- #77 → 2026-12-14：放不放硬盘不要紧，看估的 / 实测的快不快
def test_a_model_that_spills_a_little_to_disk_is_judged_by_speed_not_by_where_it_sits(tmp_path):
    m = shelf(tmp_path)
    found = [{"path": str(m[k]), "name": m[k].name} for k in ("big", "dense", "small")]
    roomy = {**HW, "ram_free_gb": 24.0}
    assert lb.pick_model(found, roomy, wait=25)["path"] == str(m["big"])
    tight = {**HW, "vram_gb": 12.3, "ram_free_gb": 10.0}             # UE 开着：显存、内存都被占了一大块
    rows = {Path(r["path"]).name: r for r in lb.rank_models(found, tight, wait=60)}
    big = rows[m["big"].name]
    # MoE 有约 3.5 GB 要从硬盘读，估出来还够快：照样用，说清楚要看实测
    assert big["verdict"] == "best" and big["disk"] > 0 and "硬盘" in big["why"] and "实测" in big["why"]
    a = lb.assess({"path": str(m["big"]), **lb.read_gguf(m["big"])}, tight)
    b = lb.assess({"path": str(m["big"]), **lb.read_gguf(m["big"])}, roomy)
    assert a["fits"] and 0 < a["speed"] < b["speed"]                 # 放硬盘的那部分算进速度里：慢一些
    # 内存几乎没空的：稠密模型每个字都要把放硬盘的那部分读一遍，估出来没法用 → 不用，也不拿它顶
    squeezed = {**HW, "vram_gb": 12.3, "ram_free_gb": 4.0}
    rows = {Path(r["path"]).name: r for r in lb.rank_models(found, squeezed, wait=60)}
    d = rows[m["dense"].name]
    assert d["verdict"] == "no" and "硬盘" in d["why"] and d["speed"] < lb.TOO_SLOW
    a = lb.assess({"path": str(m["big"]), **lb.read_gguf(m["big"])}, HW)
    assert a["disk"] == 0.0 and a["fits"]                              # 不知道空着多少：按整台电脑的内存算，放得下


def test_part_of_the_model_on_disk_is_judged_by_the_measured_speed(env):
    b, h, popen = make(env, popen=LogPopen())
    b.ram_free_fn = lambda: 6.0                                        # 开之前内存只空着 6 GB，模型要放 10.5 GB 进内存
    b.tick()
    assert b.status == lb.READY and b.placement["disk_gb"] == 5.5
    assert not b.too_slow()                                            # 放硬盘不等于没法用：等实测
    assert b.ram_free_now() == 6.0 + 10.5                              # 她自己占的算空的（换模型时会让出来）
    assert "硬盘" in __import__("yuandai.brain_doctor", fromlist=["report"]).report(b, "慢")
    model = {"params": 35e9, "expert_params": 33e9, "experts": 256, "experts_used": 8}
    rep = {"gpu_gb": 11.0, "cpu_gb": 10.5, "layers": 40, "layers_all": 40}
    assert lb.ideal_speed(model, {**rep, "disk_gb": 5.5}) < lb.ideal_speed(model, rep)   # 该有多快也算上硬盘


def test_when_nothing_fits_right_now_she_says_so_instead_of_asking_to_download(env):
    b, h, popen = make(env, hw={**HW, "vram_gb": 6.0})
    b.ram_free_fn = lambda: 3.0
    sized(env["model"], 21.3, experts=256, name="Qwen3.6-35B-A3B", mtp=True)
    b.tick()
    assert b.status == lb.FAILED and "内存只空着" in b.error and "下载" not in b.error and not popen.calls


# ---------------------------------------------------------------- #78 重启 / 退出时模型一定释放
def test_a_leftover_engine_from_last_time_is_ended_before_starting(env):
    old = {"pid": 999, "exe": "llama-server.exe",
           "cmd": f"llama-server.exe -m {env['model']} --host 127.0.0.1 --port 8091 --alias yuandai-brain --jinja"}
    other = {"pid": 998, "exe": "llama-server.exe",                       # 别的远黛 / 别的端口：不碰
             "cmd": f"llama-server.exe -m {env['model']} --port 9999 --alias yuandai-brain"}
    b, h, popen = make(env, procs=[old, other])
    killed = []
    b.killer = killed.append
    b.tick()
    assert killed == [999] and b.status == lb.READY and len(popen.calls) == 1
    assert "上次没关掉" in b.info()["leftover"] and env["model"].name in b.leftover


def test_after_shutdown_nothing_starts_the_model_again(env):
    b, h, popen = make(env)
    b.tick()
    assert b.status == lb.READY
    proc = popen.procs[-1]
    b.shutdown()
    assert proc.terminated and b.proc is None
    b.tick()
    b.start(wait=True)                                                    # 还在试速度的后台线程想再开：开不了
    assert len(popen.calls) == 1 and b.proc is None
    assert lb.kill_with_us(proc) is False                                 # 假进程 / 不是 Windows：什么都不做


# ---------------------------------------------------------------- #79 他不在时她接着找最优解，做了什么 / 为什么没做都看得到
def test_she_keeps_a_stronger_model_he_can_still_wait_for(env):
    dense, moe = two_models(env)
    b, h, popen = make(env, speed=by_model("27B", slow_tg=12.0, fast_tg=20.0))
    b._state = {"model": str(moe), "pick_v": lb.PICK_V}                    # 以前挑的是 MoE
    b.tick()
    assert b.model["path"] == str(moe)
    h["idle"] = True
    for _ in range(3):
        b.tick()
    # 27B 慢一些（一句约 29 秒），但他等得起（40 秒）、又更聪明：留下
    assert b.model["path"] == str(dense) and b.status == lb.READY
    away = " ".join(e["what"] for e in b.info()["away"])
    assert "试了模型" in away and "换成它了" in away and "试了设置" in away


def test_a_new_round_when_the_free_vram_changes(env):
    b, h, popen = make(env)
    b.alt_engine_due = lambda: False                                     # 这一轮只验显存变化，不掺引擎下载
    b.tick()
    h["idle"] = True
    b.tick()
    assert b.tuned()
    n = len(popen.calls)
    b.tick()                                                             # 考一套题（不用重开）
    assert len(popen.calls) == n and b._exam_rec(b.model["path"])
    b.tick()
    assert len(popen.calls) == n and "都试过了" in b.info()["idle_why"]      # 没事做也说清楚为什么
    b._rec()["vram_free"] = b.vram["free"] - 4.0                          # 上一轮试的时候 UE 开着
    assert not b.tuned()
    b.tick()
    assert len(popen.calls) > n and b.tuned()
    assert any("重新试一轮" in e["what"] and "空着的显存变了" in e["what"] for e in b._state["away"])


def test_the_page_says_why_she_is_not_trying_yet(env):
    b, h, popen = make(env)
    b.away_for = lambda: 120.0
    b.tick()
    b.tick()
    assert "2 分钟前还在说话" in b.info()["idle_why"]
    heavy = Heavy()
    heavy.name = "UE5"
    b.heavy = heavy
    b.tick()
    assert "UE5 开着" in b.info()["idle_why"]


# ---------------------------------------------------------------- #83：不为了快把她换笨；不把他能等的时间全用来想
def test_she_never_swaps_a_usable_model_for_a_much_weaker_one(env):
    """11/29：她用着 27B（一句约 27 秒，他能等 120 秒），你不在时把它换成了 4B（快，但笨得多）。"""
    env["model"].unlink()
    root = env["tmp"] / "models"
    dense = sized(root / "Qwen3.8-27B-Heretic_RVN-Q4_K_M-multilingual-mtp.gguf", 15.8, experts=0, name="Qwen3.8 27B")
    small = sized(root / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", 2.3, experts=0, name="Qwen3 4B")
    b, h, popen = make(env, speed=by_model("27B", slow_tg=9.0, fast_tg=84.0))
    b.patience_fn = lambda: 120.0
    b.tick()
    assert b.model["path"] == str(dense)
    b.tick()
    row = next(r for r in b.models() if r["name"] == small.name)
    cand = {"path": str(small), "name": small.name, **lb.read_gguf(small), "ability": row.get("ability")}
    assert b.downgrade(cand)                                              # 27B 他等得起：换 4B 就是换笨
    assert b.try_model(cand, urgent=True) is False                        # 就算真去试了、快很多，也换回来
    assert b.model["path"] == str(dense) and b.status == lb.READY
    assert "不如原来的，换回" in " ".join(e["what"] for e in b.info()["away"])
    # 规则管不了时请教的“医生”说换 4B：也不换
    assert b._apply({"do": "switch_model", "path": str(small)}).startswith("没换")
    # 27B 慢得他等不起（一句 3 分钟）：这时换个快的才说得过去
    b.patience_fn = lambda: 20.0
    assert not b.downgrade(cand)


def test_an_old_weak_pick_is_dropped_on_the_next_start(env):
    env["model"].unlink()
    root = env["tmp"] / "models"
    dense = sized(root / "Qwen3.8-27B-Heretic_RVN-Q4_K_M-multilingual-mtp.gguf", 15.8, experts=0, name="Qwen3.8 27B")
    small = sized(root / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", 2.3, experts=0, name="Qwen3 4B")
    b, h, popen = make(env)
    b._state = {"model": str(small), "pick_v": 3}                          # 上一版规则留下的 4B
    b.tick()
    assert b.model["path"] == str(dense)
    # 设置页“你不在时她做的”：最后一条不能还是“试了模型 Qwen3-4B… 换成它了”，要说清楚换回了哪个、为什么
    last = b._state["away"][-1]["what"]
    assert "没接着用 Qwen3-4B-Instruct-2507-Q4_K_M.gguf" in last and dense.name in last and "规则改了" in last
    # 接着用上次那个时不记
    n = len(b._state["away"])
    b.stop()
    b.model = {}
    b.tick()
    assert b.model["path"] == str(dense) and len(b._state["away"]) == n


def test_thinking_leaves_room_and_real_chat_turns_are_recorded(env):
    b, h, popen = make(env)
    b.tick()
    b.patience_fn = lambda: 120.0
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": 9.0, "read": 117.0}
    assert b.info()["chat_turns"] is None
    for secs in (50.0, 50.0, 50.0):                                       # 真实聊天不先想也要 50 秒（读新内容）
        b.note_turn(secs)
    b.note_turn(108.0, thought=True)
    ct = b.info()["chat_turns"]
    assert ct["n"] == 4 and ct["plain"] == 50.0 and ct["avg"] > 50 and ct["longest"] == 108.0


# ---------------------------------------------------------------- #84：一次慢得不对劲的实测不当真；再试时先调设置
def test_one_suspiciously_slow_measurement_is_retried_with_other_settings(env):
    """11/29：27B IQ3_S 只用一种设置测过一次、每秒 4 个字，从此一直被当成太慢；同样的卡、同样的内存别人跑 20–29 个。"""
    dense, moe = two_models(env)
    # 压缩的缓存在这块卡上落到了 CPU：27B 带 q8_0 每秒 4 个字，不压缩 15 个；MoE 每秒 20 个
    speed = lambda args: ((89.0, 4.0 if "q8_0" in args else 15.0) if "27B" in args[args.index("-m") + 1] else (400.0, 20.0))
    b, h, popen = make(env, popen=LogPopen(), speed=speed)
    b.patience_fn = lambda: 120.0
    b._state = {"model": str(moe), "pick_v": lb.PICK_V}
    b.tick()
    assert b.model["path"] == str(moe)
    engine = str(b.engine_path())
    b._state["tune"][f"{dense}|0|{engine}|0"] = {"results": [{"profile": asdict(lb.Profile()), "read": 89.0, "write": 4.0,
                                                              "turn": 54.4, "at": time.time(), "real": lb.BENCH_V}]}
    b._state["tried"] = {str(dense): {"engine": engine, "at": time.time()}}           # 以前的版本试过（没有 v）
    assert b.measured(str(dense), raw=True)["write"] == 4.0
    assert b.measured(str(dense)) is None                                 # 估计每秒十几个，测出 4 个：不当真
    target = b.trial_target()
    assert target and target["path"] == str(dense)                        # 以前试过也重新试
    h["idle"] = True
    assert b.try_model(target) is True                                    # 慢得不对劲 → 先换几种设置 → 不压缩快很多 → 留下
    assert b.model["path"] == str(dense) and b.profile.kv == "f16"
    away = " ".join(e["what"] for e in b._state["away"])
    assert "比这台电脑该有的慢很多" in away and "换成它了" in away
    assert b._state["tried"][str(dense)]["v"] == lb.TRIAL_V


# ---------------------------------------------------------------- #85：速度体检——慢在哪
VK_LOG = """\
ggml_vulkan: Found 2 Vulkan devices:
ggml_vulkan: 0 = AMD Radeon RX 9060 XT (AMD proprietary driver) | uma: 0 | fp16: 1 | bf16: 1 | warp size: 64 | shared memory: 32768 | int dot: 1 | matrix cores: none
ggml_vulkan: 1 = AMD Radeon(TM) Graphics (AMD proprietary driver) | uma: 1 | fp16: 1 | bf16: 0 | warp size: 64 | shared memory: 32768 | int dot: 1 | matrix cores: none
llama_model_load_from_file_impl: using device Vulkan1 (AMD Radeon(TM) Graphics) (0000:10:00.0) - 8000 MiB free
"""


def gpu_json(own_gb, others):
    G = 1024 ** 3
    procs = [{"pid": 4242, "luid": "0x0_0xA", "name": "llama-server", "ded": int(own_gb * G), "sh": int(9 * G)}]
    procs += [{"pid": 100 + i, "luid": "0x0_0xA", "name": n, "ded": int(gb * G), "sh": 0} for i, (n, gb) in enumerate(others)]
    procs.append({"pid": 900, "luid": "0x0_0xB", "name": "chrome", "ded": int(0.4 * G), "sh": 0})      # 核显上的不算
    return json.dumps({"procs": procs, "adapters": [{"luid": "0x0_0xA", "ded": int(15 * G), "sh": int(9 * G)},
                                                    {"luid": "0x0_0xB", "ded": int(0.5 * G), "sh": 0}]})


def test_parsers_for_the_speed_checkup():
    vk = lb.parse_vulkan(VK_LOG)
    assert [(d["idx"], d["uma"], d["coopmat"], d["used"]) for d in vk] == [(0, False, False, False), (1, True, False, True)]
    g = lb.parse_gpu_memory(gpu_json(6.0, [("chrome", 2.0), ("dwm", 0.8), ("tiny", 0.05)]), 4242)
    assert g["own"]["gb"] == 6.0 and g["used_gb"] == 15.0
    assert [o["name"] for o in g["others"]] == ["Chrome 浏览器", "Windows 桌面显示"]     # 小于 0.15 GB 的不列
    assert lb.parse_gpu_memory("", 1) == {} and lb.parse_gpu_memory("[1]", 1) == {}


def test_a_model_pushed_out_of_vram_is_noticed_and_restarted_with_more_room(env):
    """Windows 显存不够时不报错，悄悄把模型挪到共享内存里，慢好几倍（同一块 9060 XT 上有人遇到过速度砍半）。"""
    b, h, popen = make(env, popen=LogPopen())
    b.tick()
    assert b.status == lb.READY and b.placement["gpu_gb"] == 9.5
    b.gpu_mem_fn = lambda: gpu_json(6.0, [("chrome", 2.0), ("dwm", 0.8)])
    b.started_at = time.time() - 60
    b.tick()                                                              # 隔一会儿看一次显存
    assert b.spill_gb() == 3.8                                            # 放进去 9.5 + 0.33，实际在显卡里只有 6
    assert b._rec()["lean"] == 1 and "--fit-target" in popen.calls[-1]   # 她没在回答：马上多留显存重开
    assert "被挤出了显卡" in b.memory_note and "Chrome 浏览器 2 GB" in b.memory_note
    assert "被挤出了显卡" in " ".join(e["what"] for e in b.info()["away"])
    b.started_at = time.time() - 60
    b.gpu_check()
    found = " ".join(b.checkup()["found"])
    assert "别的程序占着显存约 2.8 GB" in found and "被挤出了显卡" in found
    assert b._rec()["lean"] == 1                                          # 十分钟内同一件事不重复处理
    b.gpu_mem_fn = lambda: gpu_json(9.9, [("chrome", 2.0)])
    b._gpu_at = 0
    b.started_at = time.time() - 60
    b.tick()
    assert b.spill_gb() == 0 and "没有被挤出去" in " ".join(b.checkup()["found"])


def test_her_own_voice_engine_is_not_called_someone_elses_model(env):
    """#110：体检把她自己的本机朗读（VoxCPM2 的 llama-server，约 4.5 GB）列成“llama.cpp（别的程序开的模型）”、还让他关掉。"""
    g = lb.parse_gpu_memory(gpu_json(7.9, [("llama-server", 4.53), ("dwm", 2.07)]), 4242, {100: "她的声音（本机朗读 VoxCPM2）"})
    assert g["others"][0] == {"pid": 100, "gb": 4.53, "name": "她的声音（本机朗读 VoxCPM2）", "ours": True}
    assert g["others"][1]["name"] == "Windows 桌面显示" and "ours" not in g["others"][1]
    b, h, popen = make(env, popen=LogPopen())
    b.tick()
    b.voice_engine = lambda: (100, "VoxCPM2")
    b.gpu_mem_fn = lambda: gpu_json(7.9, [("llama-server", 4.53), ("dwm", 2.07), ("msedge", 1.23)])
    b.gpu_check()
    b.placement = {**(b.placement or {}), "cpu_gb": 7.73}
    b._state["baseline"] = {"ratio": 1.0, "name": "small.gguf", "write": 34.0, "ideal": 33.0}
    up = b.checkup()
    found, todo = " ".join(up["found"]), " ".join(up["todo"])
    assert "别的程序开的模型" not in found and "她的声音（本机朗读 VoxCPM2） 占着显存 4.53 GB" in found
    assert "别的程序占着显存约 3.3 GB：Windows 桌面显示 2.07 GB、Edge 浏览器 1.23 GB" in found      # 不算她自己的
    assert "Qwen3-TTS" not in todo and "Edge 朗读" in todo and "这是慢的主要原因" in todo
    assert "不用时关掉" not in todo                    # 12-06 他：内存、显存不够不是他故意的，叫他关程序是多余的
    b.voice_engine = lambda: (None, "")                                   # 没开本机朗读：照旧
    b.gpu_check()
    assert "llama.cpp（别的程序开的模型） 4.53 GB" in " ".join(b.checkup()["found"])


class VkPopen(LogPopen):
    def __call__(self, cmd, stdout=None, **kw):
        if stdout is not None:
            stdout.write(VK_LOG if "--device" not in cmd else VK_LOG.replace("Vulkan1 (AMD Radeon(TM) Graphics)",
                                                                             "Vulkan0 (AMD Radeon RX 9060 XT)"))
        return super().__call__(cmd, stdout=stdout, **kw)


def test_when_the_engine_also_uses_the_integrated_gpu_she_pins_the_real_card(env):
    popen = VkPopen()
    b, h, _ = make(env, popen=popen)
    b._caps = {}
    b.runner = lambda cmd: DEVICES if "--list-devices" in cmd else HELP + " --device <dev1,dev2,..>"
    b.tick()
    assert b._rec()["device"] == "Vulkan0" and "核显" in b._pending_fix
    b.tick()
    assert popen.calls[-1][popen.calls[-1].index("--device") + 1] == "Vulkan0"
    up = b.checkup()
    assert "已改成只用 Vulkan0" in " ".join(up["found"])
    assert "没有提供矩阵加速" in " ".join(up["found"]) and any("AMD 驱动是不是最新的" in t for t in up["todo"])


class SmallFitsPopen(LogPopen):
    """小模型整个放得进显卡（内存里只有词表那一点）。"""

    def __call__(self, cmd, stdout=None, **kw):
        if "4B" not in cmd[cmd.index("-m") + 1]:
            return super().__call__(cmd, stdout=stdout, **kw)
        self.calls.append(cmd)
        if stdout is not None:
            stdout.write(LOAD_LOG.replace("10752.00 MiB", "200.00 MiB").replace("9728.00 MiB", "2300.00 MiB"))
            stdout.flush()
        p = FakeProc(None)
        self.procs.append(p)
        return p


def test_she_tests_the_card_itself_with_a_model_that_fits_entirely(env):
    env["model"].unlink()
    root = env["tmp"] / "models"
    dense = sized(root / "Qwen3.8-27B-Heretic_RVN-Q4_K_M-multilingual-mtp.gguf", 15.8, experts=0, name="Qwen3.8 27B")
    small = sized(root / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", 2.3, experts=0, name="Qwen3 4B")
    speeds = {"4B": 84.0}
    speed = lambda args: (300.0, speeds["4B"] if "4B" in args[args.index("-m") + 1] else 8.0)
    b, h, popen = make(env, popen=SmallFitsPopen(), speed=speed)
    b.patience_fn = lambda: 120.0
    b.gpu_mem_fn = lambda: gpu_json(9.9, [("wallpaper64", 1.5), ("msedge", 2.1)])
    b.tick()
    b.gpu_check()
    assert b.model["path"] == str(dense)
    assert b.baseline_model()["path"] == str(small) and b.baseline_due()
    res = b.baseline()
    assert res["write"] == 84.0 and res["ratio"] >= lb.BASELINE_OK and not b.baseline_due()
    assert b.model["path"] == str(dense) and b.status == lb.READY        # 测完换回来
    up = b.checkup()
    assert "显卡本身正常" in " ".join(up["found"]) and "Wallpaper Engine 1.5 GB" in " ".join(up["found"])
    assert any("放不进显卡" in t for t in up["todo"])
    speeds["4B"] = 6.0                                                    # 小模型整个在显卡里也才每秒 6 个：显卡本身有问题
    b.baseline()
    up = b.checkup()
    assert "显卡本身就慢" in " ".join(up["found"]) and any("驱动" in t for t in up["todo"])
    assert "测了显卡本身" in " ".join(e["what"] for e in b.info()["away"])
    assert b.info()["checkup"]["found"]


# ---------------------------------------------------------------- #86：放不下显卡时，上下文按她实际会发的开
class CtxPopen(LogPopen):
    def __call__(self, cmd, stdout=None, **kw):
        if stdout is not None and "--fit-ctx" in cmd:
            stdout.write(f"llama_context: n_ctx         = {cmd[cmd.index('--fit-ctx') + 1]}\\n"
                         "llama_context: n_ctx_per_seq = 99999\\n")
        return super().__call__(cmd, stdout=stdout, **kw)


def test_a_model_that_does_not_fit_gets_only_the_context_she_really_uses(env):
    popen = CtxPopen()
    fit = lambda args: args[args.index("--fit-ctx") + 1]
    # 上下文开短，省下的显存多放模型：快一些
    b, h, _ = make(env, popen=popen, speed=lambda args: (120.0, 9.0 if fit(args) != str(lb.FIT_CTX) else 7.0))
    b.patience_fn = lambda: 40.0
    b.tick()
    assert b.placement["cpu_gb"] == 10.5 and b.placement["ctx"] == lb.FIT_CTX
    assert lb.load_report("llama_context: n_ctx_per_seq = 4096\n").get("ctx") is None
    h["idle"] = True
    b.tick()                                                              # 第一轮：测出读多快
    assert not b.tuned()                                                  # 知道读多快以后，多了一种该试的
    b.tick()
    need = b.ctx_need()
    assert lb.CTX_MIN <= need < lb.FIT_CTX and need % 4096 == 0          # 每秒读 120 个、他等 40 秒：发不了 3 万多 token
    assert b.profile.ctx == need and fit(popen.calls[-1]) == str(need)   # 试出来快：留下
    assert f"上下文 {need // 1024}K" in b.profile.name()
    assert b.placement["ctx"] == need
    assert b.context_chars() <= int((need - b._reserve()) * lb.CHARS_PER_TOKEN)   # 发的不会超过开的上下文
    b.patience_fn = lambda: 600.0
    assert b.ctx_need() == lb.FIT_CTX                                     # 他等得起很久：不缩
    assert b.initial_profile().ctx == 0                                   # 下次开就按默认长度


def test_context_is_never_overfilled_even_before_speed_is_known(env):
    b, h, _ = make(env, popen=CtxPopen())
    b.tick()
    assert b.speed_now() is None
    assert b.context_chars() == int((lb.FIT_CTX - b._reserve()) * lb.CHARS_PER_TOKEN)   # 以前默认 4.8 万字，可能超过 32K


# ---------------------------------------------------------------- #87：一句话按他们聊天的真实工作量算，不按“读 1500、写 150”
def test_the_brain_hears_how_much_each_answer_read_and_wrote():
    from yuandai import models as m
    got = []

    def handler(req):
        lines = [{"choices": [{"delta": {"content": "好"}}]},
                 {"choices": [], "timings": {"cache_n": 9000, "prompt_n": 12000, "prompt_ms": 63000.0,
                                             "predicted_n": 400, "predicted_ms": 50000.0}}]
        body = "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
    old = m.timings_sink
    m.timings_sink = got.append
    try:
        s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
        c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
        out = m.foreground_turn(lambda: m.chat_with(c, [{"role": "user", "content": "hi"}], None, lambda t: None))
        assert out["content"] == "好" and "_timings" not in out
        assert got and got[0]["prompt_n"] == 12000 and got[0]["changed"] in m.CHANGED   # 也说前面哪里变了
        s2 = Settings(base_url="https://api.deepseek.com/v1", model="deepseek-chat", api_key="x")
        m.chat_with(OpenAICompatibleClient(s2, transport=httpx.MockTransport(handler)), [{"role": "user", "content": "hi"}],
                    None, lambda t: None)
        assert len(got) == 1                                              # 云端的不算
    finally:
        m.timings_sink = old


def test_a_turn_is_judged_by_what_their_chat_really_takes(env):
    """11/29 他截图：测速说一句 27 秒（按读 1500、写 150 算），实际聊天每句 130 秒，她却说“你等得起”。"""
    b, h, popen = make(env, speed=lambda args: (190.0, 8.0))
    b.patience_fn = lambda: 120.0
    b.tick()
    h["idle"] = True
    b.tick()
    h["idle"] = False
    assert b.work() == lb.WORK and not b.too_slow()
    first = b.measured(b.model["path"])["turn"]
    b.note_timings({"prompt_n": 99999, "predicted_n": 1})                 # 没在回答他（后台的事）：不算
    for _ in range(3):
        b.turn_begin()
        b.note_timings({"cache_n": 9000, "prompt_n": 11000, "prompt_ms": 58000.0, "predicted_n": 300, "predicted_ms": 37000.0})
        b.note_timings({"cache_n": 20000, "prompt_n": 2000, "prompt_ms": 10500.0, "predicted_n": 200, "predicted_ms": 25000.0})
        b.note_turn(135.0)
    assert b.work() == (13000, 500)
    turn = b.measured(b.model["path"])["turn"]
    assert turn > first * 3 and turn > 120 and b.too_slow()              # 按真实的量算：他等不起
    ct = b.chat_turns()
    assert round(ct["read_s"]) == 68 and round(ct["write_s"]) == 62 and ct["other_s"] == 4.5
    assert ct["read_n"] == 13000 and ct["cache_n"] == 20000 and ct["write_n"] == 500
    info = b.info()
    assert info["work_learned"] and info["work"] == [13000, 500] and info["measured_turn"] == turn
    row = next(r for r in b.models() if r["using"])
    assert row["turn"] == turn


def test_a_model_partly_in_ram_also_tries_reading_it_in_instead_of_mapping(env):
    popen = LogPopen()
    b, h, _ = make(env, popen=popen, speed=lambda args: (100.0, 12.0 if "--no-mmap" in args else 9.0))
    b._caps = {}
    b.runner = lambda cmd: DEVICES if "--list-devices" in cmd else HELP + " --no-mmap"
    b.tick()
    h["idle"] = True
    for _ in range(3):
        b.tick()
    assert b.profile.mmap is False and "--no-mmap" in popen.calls[-1]
    assert "模型读进内存" in b.profile.name()


def test_the_checkup_says_when_ram_is_tight_and_who_uses_it(env):
    b, h, _ = make(env, popen=LogPopen())
    b.tick()
    G = 1024 ** 3
    raw = json.loads(gpu_json(9.9, [("chrome", 1.0)]))
    raw["mem"] = [{"pid": 4242, "name": "llama-server", "mem": 5 * G}, {"pid": 7, "name": "msedge", "mem": int(3.2 * G)},
                  {"pid": 8, "name": "UnrealEditor", "mem": 9 * G}, {"pid": 9, "name": "tiny", "mem": 1000}]
    b.gpu_mem_fn = lambda: json.dumps(raw)
    b.ram_free_fn = lambda: 0.8
    b.placement["cpu_gb"] = 1.0                                           # 她自己的那部分算成空的：一共 1.8 GB
    b.gpu_check()
    assert [o["name"] for o in b.gpu_mem["ram_top"]] == ["她的模型（llama.cpp）", "Edge 浏览器", "UE 编辑器"]
    up = b.checkup()
    line = next(x for x in up["found"] if x.startswith("内存只空着"))
    assert "Edge 浏览器 3.2 GB" in line and "UE 编辑器 9 GB" in line and "她的模型（llama.cpp）" not in line
    assert not any("内存很紧" in t or "关掉" in t for t in up["todo"])   # 12-06 他：内存不够不是他故意的，不叫他关程序


# ---------------------------------------------------------------- #88：测显卡本身挑的小模型要留足余地；没测成要说
def test_the_card_test_never_picks_a_model_that_only_barely_fits_and_says_when_it_failed(env):
    env["model"].unlink()
    root = env["tmp"] / "models"
    dense = sized(root / "Qwen3.8-27B-Heretic_RVN-Q4_K_M-multilingual-mtp.gguf", 15.8, experts=0, name="Qwen3.8 27B")
    iq3 = sized(root / "Qwen3.8-27B-Heretic_RVN-IQ3_S.gguf", 12.4, experts=0, name="Qwen3.8 27B")
    f16 = sized(root / "qwen3-4b-heretic-f16.gguf", 7.5, experts=0, name="Qwen3 4B")
    b, h, popen = make(env, popen=LogPopen(), speed=lambda args: (300.0, 8.0))
    b.patience_fn = lambda: 120.0
    b.tick()
    assert b.model["path"] == str(dense)
    assert "还没测" in " ".join(b.checkup()["found"])
    b.gpu_mem_fn = lambda: gpu_json(13.0, [("dwm", 1.02), ("msedge", 0.86), ("explorer", 0.34), ("TaskBarHero", 0.32)])
    b.gpu_check()
    assert b.baseline_model()["path"] == str(f16)                         # 不挑 12.4 GB 的 27B：别的程序占着 2.5 GB，它差一点就放不下
    res = b.baseline()                                                    # 假引擎说它有 10.5 GB 在内存里：测不准，不下结论
    assert "没整个放进显卡" in res["error"] and "ratio" not in res
    assert b.model["path"] == str(dense) and b.status == lb.READY
    assert "没测成" in " ".join(b.checkup()["found"]) and "没测成" in " ".join(e["what"] for e in b._state["away"])
    assert not b.baseline_due()
    b._state["baseline"]["at"] -= 86400 + 60
    assert b.baseline_due()                                               # 没测成：一天后再试（测成了是一周）


def test_a_model_partly_in_ram_also_tries_fewer_cpu_threads(env):
    """放内存的那部分快慢看内存带宽：引擎默认的线程数（大小核全算上）不一定最快，少一半试试，实测快就留下。"""
    popen = LogPopen()
    b, h, _ = make(env, popen=popen, speed=lambda args: (100.0, 11.0 if "-t" in args else 8.0))
    b.tick()
    assert b.placement["threads"] == 8 and b.placement["cpu_gb"] >= 0.5
    assert any(p.threads == 4 for p in b.tune_candidates(b.profile))
    h["idle"] = True
    for _ in range(3):
        b.tick()
    assert b.profile.threads == 4 and popen.calls[-1][popen.calls[-1].index("-t") + 1] == "4"
    assert "CPU 4 线程" in b.profile.name()
    # 整个放进显卡时不试（CPU 不用算模型）
    b.placement = {**b.placement, "cpu_gb": 0.0}
    assert not any(p.threads for p in b.tune_candidates(lb.Profile()))


def test_she_can_tell_why_a_turn_had_to_reread_a_lot():
    """一句要新读一大段（他那里一句 130 秒）：是系统说明变了、窗口往后跳、还是中间插了别的事——说得出来。"""
    import yuandai.models as m
    old = list(m._sent)
    m._sent.clear()
    try:
        sys_ = {"role": "system", "content": "你是远黛。" + "规矩" * 300}
        a = [sys_, {"role": "user", "content": "早"}]
        assert m.note_sent(a) == "first"
        b = a + [{"role": "assistant", "content": "早呀"}, {"role": "user", "content": "猫呢"}]
        assert m.note_sent(b) == ""                                        # 只在后面加：前面都接着用
        c = [sys_, {"role": "user", "content": "猫呢"}, {"role": "assistant", "content": "在睡"}]
        assert m.note_sent(c) == "window"                                  # 前面的对话变了（窗口往后跳）
        d = [{**sys_, "content": sys_["content"] + "\n新学的心得"}, *c[1:]]
        assert m.note_sent(d) == "system"
        assert m.note_sent([{"role": "user", "content": "检查一下这个回答对不对：……"}]) == "other"
    finally:
        m._sent[:] = old


def test_the_settings_page_says_how_often_she_had_to_reread(env):
    b, h, popen = make(env)
    b.tick()
    for why, n in [("", 300), ("window", 12000), ("", 250), ("", 400), ("window", 13000), ("system", 9000)]:
        b.turn_begin()
        b.note_timings({"cache_n": 8000, "prompt_n": n, "prompt_ms": n / 0.19, "predicted_n": 100, "predicted_ms": 12000.0,
                        "changed": why})
        b.note_timings({"cache_n": 8000 + n, "prompt_n": 30, "prompt_ms": 150.0, "predicted_n": 50, "predicted_ms": 6000.0,
                        "changed": ""})                                    # 同一句里用工具后又问一次：只在后面加
        b.note_turn(40.0)
    rr = b.chat_turns()["reread"]
    assert rr["turns"] == 6 and rr["big"] == 3 and rr["by"] == {"window": 2, "system": 1}
    assert rr["big_read"] == round((12000 + 13000 + 9000) / 3)
    assert "最近 6 句里 3 句要重读一大段" in rr["say"] and "窗口往后跳" in rr["say"] and "系统说明变了" in rr["say"]
    from yuandai.brain_doctor import report
    assert "前面读过的接不接得上" in report(b, "慢")


def test_where_the_model_sits_is_known_even_when_the_log_format_differs(env):
    """11/29 他那里（b12843）设置页没有“放在哪”，测显卡本身也说“引擎没写模型放在哪”：运行记录里一行都没认出来。"""
    odd = "\n".join("0.01.234.567 I \x1b[32m" + line + "\x1b[0m" for line in LOAD_LOG.splitlines())
    r = lb.load_report(odd)                                               # 前面带时间、级别、颜色
    assert r["gpu_gb"] == 9.5 and r["cpu_gb"] == 10.5 and r["kv_gpu_gb"] == 0.33
    # 运行记录里真没有：按 Windows 记的、模型程序实际占的显存估
    b, h, popen = make(env)                                               # 假引擎不写运行记录
    b.gpu_mem_fn = lambda: gpu_json(12.9, [("dwm", 1.4)])
    b.tick()
    size = float(b.model.get("gb") or 0)
    assert size and b.placement.get("guessed") and b.placement["cpu_gb"] == 0.0 and b.placement["gpu_gb"] == round(size, 2)
    assert b.spill_gb() == 0.0                                            # 估的：不拿它判断被挤出去
    b.model["gb"] = 15.8                                                  # 他原来那个 27B Q4_K_M
    b.gpu_mem_fn = lambda: gpu_json(13.0, [("dwm", 1.4)])
    b._read_placement()
    assert b.placement["gpu_gb"] == 12.0 and b.placement["cpu_gb"] == 3.8   # 差的部分在内存里（显存里另有约 1 GB 缓存）


# ---------------------------------------------------------------- #97：试模型时拿同一句比；刚开模型的第一句不算；比错了能换回去
def _row(b, path):
    return next(r for r in lb.rank_models(b.found, b.hw_now(), (), b.why_bad, b.measured, b.wait_ok(), work=b.work())
                if r["path"] == str(path))


def test_a_trial_is_compared_on_the_same_sentence(env):
    """11/29：测速的“一句”（读约 1500 个词）29 秒，和现在这个聊天时一句（读上万个词）79 秒直接比，
    于是每秒写 9 字的 Q4_K_M 换掉了每秒 25 字的。两边都按他们聊天一句的量算：108 秒比 79 秒慢，不换。"""
    dense, moe = two_models(env)
    speed = lambda args: (124.0, 9.0) if "27B" in args[args.index("-m") + 1] else (157.0, 25.5)   # noqa: E731
    b, h, popen = make(env, speed=speed)
    b.patience_fn = lambda: 57.0
    b._state = {"model": str(moe), "pick_v": lb.PICK_V, "work": {"read": 11583, "write": 133, "n": 5}}
    b.tick()
    assert b.model["path"] == str(moe)
    b._state.setdefault("live", {})[b._live_key(str(moe))] = {"write": 25.5, "read": 157.0}
    now = b.speed_now()["turn"]
    assert 75 < now < 85
    h["idle"] = True
    assert b.try_model(_row(b, dense)) is False
    assert b.model["path"] == str(moe)
    away = b._state["away"][-1]["what"]
    assert "不如原来的" in away and "一句约 108 秒" in away                # 说的也是按聊天一句算的秒数


def test_she_goes_back_to_a_measured_faster_model(env):
    """比错了换到了慢的，排第一的（实测过、快得多）又因为“7 天内试过”回不去：一小时后换回去。"""
    dense, moe = two_models(env)
    b, h, popen = make(env, speed=by_model("27B", slow_tg=9.0, fast_tg=25.0))
    b.patience_fn = lambda: 57.0
    b._state = {"model": str(dense), "pick_v": lb.PICK_V, "work": {"read": 6000, "write": 133, "n": 5}}
    b.tick()
    assert b.model["path"] == str(dense)
    engine = str(b.engine_path())
    b._state.setdefault("tune", {})[f"{moe}|0|{engine}|0"] = {"done": True, "results": [
        {"profile": asdict(lb.Profile()), "read": 400.0, "write": 25.0, "turn": 9.0, "at": time.time(), "real": lb.BENCH_V}]}
    b._state.setdefault("tune", {})[f"{dense}|0|{engine}|0"] = {"done": True, "results": [
        {"profile": asdict(lb.Profile()), "read": 89.0, "write": 9.0, "turn": 31.0, "at": time.time(), "real": lb.BENCH_V}]}
    b._state["tried"] = {str(moe): {"engine": engine, "at": time.time() - 600, "v": lb.TRIAL_V}}
    assert b.too_slow() and b.measured(str(moe))["turn"] < 57
    assert b.trial_target() is None                                       # 刚试过（10 分钟前）：先不来回换
    b._state["tried"][str(moe)]["at"] = time.time() - 2 * 3600
    target = b.trial_target()
    assert target and target["path"] == str(moe)
    h["idle"] = True
    assert b.try_model(target) is True and b.model["path"] == str(moe)


def test_ability_first_goes_back_to_a_stronger_quant_that_was_already_measured(env, monkeypatch):
    """12-06：Q4_K_M 早就试过（7 天内不再“试”），以前只有比现在快得多才回去——能力优先时它够快又更强，就回去。"""
    b, h, popen = make(env, prefer="ability")
    b.tick()
    here, top = b.model["path"], "/m/Qwen4-35B-A3B-Q4_K_M.gguf"
    speeds = {top: {"write": 15.4, "turn": 190.0}, here: {"write": 20.7, "turn": 100.0}}
    monkeypatch.setattr(b, "measured", lambda p: speeds.get(p))
    monkeypatch.setattr(b, "speed_now", lambda: speeds[here])
    monkeypatch.setattr(b, "ability_of", lambda p: 42.3 if p == top else 40.5)
    assert b.worth_going_back({"path": top}) is True
    speeds[top] = {"write": 8.0, "turn": 300.0}                           # 不到 10 tok/s：不回去
    assert b.worth_going_back({"path": top}) is False
    speeds[top] = {"write": 15.4, "turn": 190.0}
    b._state["tried"] = {top: {"at": time.time() - 600}}                  # 一小时内回去过：先不来回换
    assert b.worth_going_back({"path": top}) is False


def test_the_first_sentence_after_the_model_starts_is_not_learned(env):
    """刚开模型后的第一句要把整段读一遍（他那里 213 秒、新读 1.9 万个词）：只此一次，不算进平均、不拿来学一句的量。"""
    b, h, popen = make(env)
    b.tick()
    b._state["work"] = {"read": 900, "write": 120, "n": 5}
    b.turn_begin()
    b.note_timings({"cache_n": 0, "prompt_n": 19307, "prompt_ms": 201000.0, "predicted_n": 59, "predicted_ms": 11000.0,
                    "changed": "system"})
    b.note_turn(213.0)
    assert b.work() == (900, 120)
    ct = b.chat_turns()
    assert ct["n"] == 0 and ct["cold"]["secs"] == 213.0 and ct["cold"]["read_n"] == 19307
    assert ct["reread"]["by"] == {"start": 1} and "换了模型后的第一句" in ct["reread"]["say"]
    b.turn_begin()                                                        # 第二句：接着用读过的
    b.note_timings({"cache_n": 19366, "prompt_n": 400, "prompt_ms": 3000.0, "predicted_n": 80, "predicted_ms": 9000.0,
                    "changed": ""})
    b.note_turn(14.0)
    ct = b.chat_turns()
    assert ct["n"] == 1 and ct["avg"] == 14.0 and b.work()[0] < 900


# ---------------------------------------------------------------- 本机朗读（local_tts，#100）


def test_tts_models_are_never_taken_for_chat_models():
    for name, arch in (("Qwen3-TTS-12Hz-1.7B-Base-Q4_K_M.gguf", "qwen3tts"), ("VoxCPM2-Q8_0.gguf", "voxcpm2"),
                       ("some-voice-model.gguf", "qwen3tts"), ("Kokoro-82M-F16.gguf", "llama")):
        a = lb.assess({"path": "x", "name": name, "arch": arch, "gb": 1.5, "experts": 0}, HW)
        assert "朗读" in a["not_chat"], name
    a = lb.assess({"path": "x", "name": "Qwen3-30B-A3B-Q4_K_M.gguf", "arch": "qwen3moe", "gb": 17.3}, HW)
    assert a["not_chat"] == ""


def test_brain_leaves_vram_for_her_voice_and_restarts_when_that_changes(env):
    b, h, popen = make(env)
    want = {"mib": 0}
    b.voice_reserve = lambda: want["mib"]
    b.tick()
    assert b.status == lb.READY and "--fit-target" not in popen.calls[-1]
    want["mib"] = 2300                                    # 他选了本机朗读（多少 MiB 随便写一个）
    h["busy"] = True
    b.tick()
    n = len(popen.calls)
    assert "让出显存" in b._pending_fix                    # 她正在回答：说完这句再重开
    h["busy"] = False
    b.tick()
    cmd = popen.calls[-1]
    assert len(popen.calls) == n + 1 and cmd[cmd.index("--fit-target") + 1] == str(1024 + 2300)
    b.tick()
    assert len(popen.calls) == n + 1                      # 已经留了：不再重开
    want["mib"] = 0                                       # 不用本机朗读了：显存收回来
    b.tick()
    assert len(popen.calls) == n + 2 and "--fit-target" not in popen.calls[-1]
    b.voice_reserve = lambda: 1 / 0                       # 出错当 0
    assert b.voice_mib() == 0


# ---------------------------------------------------------------- 2026-12-02：本机大脑的情况发云端（开发者自己看，不用他截设置页）
def test_snapshot_for_the_cloud_has_placement_memory_and_models_but_no_paths(env):
    b, h, _ = make(env, popen=LogPopen())
    b.tick()
    G = 1024 ** 3
    raw = json.loads(gpu_json(9.9, [("chrome", 1.0)]))
    raw["mem"] = [{"pid": 7, "name": "msedge", "mem": int(3.2 * G)}, {"pid": 8, "name": "UnrealEditor", "mem": 9 * G}]
    b.gpu_mem_fn = lambda: json.dumps(raw)
    b.ram_free_fn = lambda: 2.8
    b.gpu_check()
    b._state["baseline"] = {"name": "qwen3-4b-heretic-f16.gguf", "write": 34.4,
                            "engine": "C:\\Users\\someone\\Projects\\yuandai\\data\\brain\\engine\\b12843\\llama-server.exe"}
    data, key = b.snapshot()
    eng = "C:\\YD\\brain\\engine\\b12927\\llama-server.exe"
    b._state["live"] = {f"D:\\models\\Qwen3.8-27B-IQ3_S.gguf|{eng}": {
        "chat_n": 12, "chat_avg": 63.4, "chat_read_s": 41.0, "chat_write_s": 19.5, "chat_other_s": 2.9,
        "chat_read_n": 7800, "chat_cache_n": 9000, "write": 22.0, "rereads": [["window", 9100, 3000]] * 12}}
    b._state["tune"] = {f"D:\\models\\Qwen3.8-27B-IQ3_S.gguf|12.0|{eng}|1": {"results": [
        {"profile": {"mtp": True, "ubatch": 1024}, "read": 210.0, "write": 22.0, "gpu_gb": 12.4},
        {"profile": {"mtp": False}, "read": 190.0, "write": 15.0}, {"profile": {}, "error": "x"}]}}
    b._state["work"] = {"read": 7800, "write": 420, "n": 12}
    data, key = b.snapshot()
    live = data["live"]["Qwen3.8-27B-IQ3_S.gguf @ b12927"]
    assert live["chat_read_s"] == 41.0 and len(live["rereads"]) == 10 and data["work"]["read"] == 7800
    best = data["tune"]["Qwen3.8-27B-IQ3_S.gguf @ b12927"]
    assert best["tried"] == 3 and [r["write"] for r in best["best"]] == [22.0, 15.0] and "MTP" in best["best"][0]["profile"]
    assert "models" not in json.dumps(data["live"]) and "YD" not in json.dumps(data)
    assert data["baseline"]["engine"] == "llama-server.exe" and "someone" not in json.dumps(data)   # 12-02 第一份记录漏了这个
    assert data["enabled"] is True and data["status"] == lb.READY
    assert data["model"]["path"] == "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf"
    assert data["hardware"]["gpu"] == "RX 9060 XT" and data["placement"]
    assert {"name": "UE 编辑器", "gb": 9.0} in data["gpu"]["ram_top"]
    assert data["models"] and data["models"][0]["name"]
    blob = json.dumps(data, ensure_ascii=False)
    assert str(env["tmp"]) not in blob                                    # 只有文件名，没有他电脑上的路径
    again, key2 = b.snapshot()
    assert key2 == key                                                    # 没变：摘要一样（云端不重复记）
    b.ram_free_fn = lambda: 12.0
    assert b.snapshot()[1] != key                                         # 内存空出来了：算变了


# ---------------------------------------------------------------- 2026-12-02：能力优先（他说“就算慢也得有意义……更想要能力强些”）
def test_ability_first_picks_the_27b_he_can_actually_use_over_the_fast_35b_a3b(tmp_path, env):
    moe = sized(tmp_path / "Qwen3.6-35B-A3B-Q4_K_M.gguf", 19.7, experts=128, name="Qwen3.6 35B A3B")
    dense = sized(tmp_path / "Qwen3.8-27B-IQ4_XS.gguf", 14.5, experts=0, name="Qwen3.8 27B")
    found = [{"path": str(moe), "name": moe.name}, {"path": str(dense), "name": dense.name}]
    hw = {"vram_gb": 15.9, "ram_gb": 31.9, "vram_free_gb": 13.0, "ram_free_gb": 12.0}
    measured = {str(dense): {"write": 12.7, "read": 200.0, "turn": 84.0}}
    pick = lambda **kw: lb.pick_model(found, hw, measured=lambda p: measured.get(p), **kw)["name"]  # noqa: E731
    assert pick(wait=59.0) == moe.name                                    # 按他平常能等的 59 秒（prefer=speed）：只能挑快的
    assert pick(usable=lb.USABLE) == dense.name                           # 能力优先：每秒写 12.7 tok 够 10，27B 更强
    row = next(r for r in lb.rank_models(found, hw, measured=lambda p: measured.get(p), usable=lb.USABLE)
               if r["verdict"] == "best")
    assert row["why"].startswith("能力优先：每秒能写 10 tok 以上") and "秒以内" not in row["why"]

    b, h, _ = make(env, prefer="ability")
    b.patience_fn = lambda: 59.0
    assert b.rule()["usable"] == lb.USABLE and "wait" not in b.rule() and b.patience() == 59.0
    assert b.slow({"write": 9.5, "turn": 20.0}) and not b.slow({"write": 12.7, "turn": 300.0})   # 只看 tok/s，不看一句几秒
    h["c"] = lb.BrainConf(enabled=True, prefer="speed")
    assert b.wait_ok() == 59.0 and b.rule()["wait"] == 59.0 and b.slow({"write": 30.0, "turn": 80.0})
    assert lb.BrainConf.load({}).prefer == "ability" and lb.BrainConf.load({"prefer": "SPEED"}).prefer == "speed"
    assert lb.BrainConf.load({"prefer": "whatever"}).prefer == "ability"


def test_the_longest_request_is_kept_with_what_it_was_made_of(env):
    from yuandai import models as m
    payload = {"messages": [{"role": "system", "content": "人设" * 50}, {"role": "user", "content": "看价格"}],
               "tools": [{"type": "function", "function": {"name": "browser__click", "description": "点" * 30}},
                         {"type": "function", "function": {"name": "remember", "description": "记"}}]}
    shape = m.prompt_shape(payload)
    assert shape["system"] == 100 and shape["n"] == 2 and shape["tools"] == 2
    assert shape["top_tools"][0][0] == "browser__click" and shape["tools_chars"] > shape["top_tools"][0][1]
    b, h, _ = make(env)
    b.tick()
    b.note_timings({"prompt_n": 500, "cache_n": 30000, "shape": shape})
    snap = b.snapshot()[0]
    assert snap["prompt_max"] == 30500 and snap["prompt_shape"]["tools"] == 2
    b.note_timings({"prompt_n": 500, "cache_n": 1000, "shape": {"system": 1}})
    assert b.snapshot()[0]["prompt_shape"]["tools"] == 2                  # 短的不覆盖最长那次


def test_machine_splits_gpu_and_ram_into_model_others_and_free(env):
    """12-06 他：模型放在哪要把显卡和内存分开，各自一共多少、用了多少（顶栏小面板、本地模型页用）。"""
    b, h, popen = make(env, popen=LogPopen())
    off = b.machine()
    assert off["ram"] is None and off["gpu"]["model"] == 0                    # 还没开：显卡只知道一共多少
    b.tick()
    assert b.status == lb.READY
    b.gpu_mem_fn = lambda: gpu_json(9.5, [("chrome", 2.0), ("dwm", 0.8)])
    b.ram_free_fn = lambda: 6.0
    m = b.machine(fresh=True)
    g, r = m["gpu"], m["ram"]
    assert g["name"] == "RX 9060 XT" and g["used"] == 15.0 and g["model"] == 9.5 and g["others"] == 5.5
    assert round(g["total"] - g["used"], 1) == g["free"]
    assert [a["name"] for a in g["apps"]] == ["Chrome 浏览器", "Windows 桌面显示"]
    model_ram = round(float(b.placement.get("cpu_gb") or 0) + float(b.placement.get("kv_cpu_gb") or 0), 1)
    assert r["total"] == 31.9 and r["used"] == 25.9 and r["free"] == 6.0 and r["model"] == model_ram
    assert r["others"] == round(25.9 - model_ram, 1)
    assert b.info()["machine"]["gpu"]["total"] == g["total"] and r["disk"] == 0.0
    # 12-06 他问内存快满了“多出来的放到哪去了”：她的模型真在内存里的（工作集）比该放的少 → 差的那些在硬盘上
    G = 1024 ** 3
    raw = json.loads(gpu_json(9.5, []))
    raw["ws"] = [{"pid": 4242, "ws": int((model_ram - 3.0) * G)}, {"pid": 7, "ws": 1}]
    b.gpu_mem_fn = lambda: json.dumps(raw)
    b.gpu_mem["at"] = 0
    assert b.machine(fresh=True)["ram"]["disk"] == 3.0


def test_auto_stronger_switch_is_saved_and_takes_effect(app_state, env):
    """顶栏小面板里“复杂的事换更强的模型”（12-06 他：要不要换应该自己选）：存进网页设置、马上生效。"""
    st, c = app_state
    assert c.get("/api/model/auto-stronger").json() == {"on": True}
    assert c.post("/api/model/auto-stronger", json={"on": False}).json() == {"on": False}
    assert st.settings.auto_stronger is False and st.agent.settings.auto_stronger is False
    assert c.get("/api/model/auto-stronger").json() == {"on": False}
    assert c.post("/api/model/auto-stronger", json={"on": True}).json() == {"on": True}


def test_machine_endpoint_is_light_and_works_while_off(app_state, env):
    """顶栏小面板每 5 秒问一次：只回显卡、内存和模型名，不拉整份 /api/brain。"""
    st, c = app_state
    r = c.get("/api/brain/machine")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == lb.OFF and d["model"] == "" and d["gpu"]["total"] == 15.9 and "log" not in d


# ---------------------------------------------------------------- 本地模型页第 3 批：最近 7 天
def test_the_last_seven_days_add_up_by_day_and_mark_the_day_the_model_changed(env):
    b, h, popen = make(env)
    b.tick()
    day0 = time.mktime((2026, 12, 1, 12, 0, 0, 0, 0, -1))
    clock = {"t": day0}
    b.day_clock = lambda: clock["t"]

    def turn(write_n, write_ms, secs):
        b.turn_begin()
        b.note_timings({"cache_n": 8000, "prompt_n": 200, "prompt_ms": 1000.0, "predicted_n": write_n, "predicted_ms": write_ms})
        b.note_turn(secs)

    turn(300, 20000.0, 40.0)                              # 12-01：15 tok/s
    turn(100, 10000.0, 20.0)                              # 12-01：10 tok/s → 当天合起来 400/30 s
    clock["t"] = day0 + 2 * 86400                          # 12-03：换了个模型
    b.short_label = lambda: "Other-9B"
    turn(500, 10000.0, 30.0)
    days = b.speed_days()
    assert [d["day"] for d in days] == [time.strftime("%Y-%m-%d", time.localtime(day0 + (i - 4) * 86400)) for i in range(7)]
    d1, d2, d3 = days[4], days[5], days[6]
    assert d1["n"] == 2 and d1["tps"] == round(400 / 30, 1) and d1["turn"] == 30.0 and d1["w"] == 400 and d1["ws"] == 30.0
    assert d2["n"] == 0 and d2["tps"] is None and not d2["switched"]
    assert d3["tps"] == 50.0 and d3["models"] == ["Other-9B"] and d3["switched"]
    assert not d1["switched"] and days[0]["n"] == 0
    assert b.info()["days"] == days
    clock["t"] = day0 + 10 * 86400                         # 只留最近 7 天
    turn(100, 10000.0, 20.0)
    assert sorted(b._state["days"]) == [time.strftime("%Y-%m-%d", time.localtime(day0 + 10 * 86400))]


# ---------------------------------------------------------------- 12-06 他：“我没要求过一句 150s 啊，不都是看 tok/s 吗”
def test_ability_first_goes_by_tok_s_not_by_seconds_per_turn(tmp_path):
    """他截图：Qwen4-35B 写 16 tok/s 被写成“一句 150 秒以内的里面能力最强的”，另一个 15 tok/s 的写“一句约 191 秒，比你能等的久”。"""
    strong = sized(tmp_path / "Qwen3.8-27B-IQ4_XS.gguf", 14.5, experts=0, name="Qwen3.8 27B")
    moe = sized(tmp_path / "Qwen3.6-35B-A3B-Q4_K_M.gguf", 19.7, experts=128, name="Qwen3.6 35B A3B")
    found = [{"path": str(strong), "name": strong.name}, {"path": str(moe), "name": moe.name}]
    hw = {"vram_gb": 15.9, "ram_gb": 31.9, "vram_free_gb": 13.0, "ram_free_gb": 12.0}
    # 一句要 400 秒（他们聊天读得多），但每秒写 11 tok：能用，能力更强 → 挑它
    m = {str(strong): {"write": 11.0, "read": 60.0, "turn": 400.0}, str(moe): {"write": 40.0, "read": 300.0, "turn": 30.0}}
    rows = lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE)
    best = next(r for r in rows if r["verdict"] == "best")
    assert best["name"] == strong.name and best["why"].startswith("能力优先：每秒能写 10 tok 以上") and "秒以内" not in best["why"]
    other = next(r for r in rows if r["name"] == moe.name)
    assert "能等" not in other["why"] and "秒" not in other["why"]
    # 强的只有 6 tok/s（不到 10）：挑能写到 10 的
    m[str(strong)] = {"write": 6.0, "read": 60.0, "turn": 90.0}
    rows = lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE)
    assert next(r for r in rows if r["verdict"] == "best")["name"] == moe.name
    assert "每秒只写 6 tok，不到 10" in next(r for r in rows if r["name"] == strong.name)["why"]
    # 都不到 10：挑最快的
    m[str(moe)] = {"write": 8.0, "read": 100.0, "turn": 60.0}
    best = next(r for r in lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE) if r["verdict"] == "best")
    assert best["name"] == moe.name and best["why"].startswith("哪个都写不到每秒 10 tok")


def test_ability_is_the_models_own_and_never_judged_against_other_models_or_speed(tmp_path):
    """12-07 云端：Flash-Next（能力 70.6）实测每秒 4.5 tok、一句 15 分钟。“能力够”的线按电脑上最强的六成算 = 42，
    Qwen4 Q4_K_M（22.5，每秒 23）这些全成了“能力不够”，剩 Flash-Next 一个 → “哪个都写不到 10，它最快”。
    他：“能力强弱就是模型能力强弱，跟 token 速度有什么关系”——能力不拿别的模型比、不受速度影响；
    挑的是写得到每秒 10 tok 的里面能力最强的。"""
    flash = sized(tmp_path / "Qwen3.8-Flash-Next-IQ3_S-00001-of-00002.gguf", 78.1, experts=512, name="Qwen3.8 Flash Next")
    q4 = sized(tmp_path / "Qwen4-35B-A3B-Abliterated-Q4_K_M.gguf", 33.6, experts=256, name="Qwen4 35B A3B")
    tiny = sized(tmp_path / "Qwen3-4B-Q4_K_M.gguf", 2.4, experts=0, name="Qwen3 4B")
    found = [{"path": str(p), "name": p.name} for p in (flash, q4, tiny)]
    hw = {"vram_gb": 15.9, "ram_gb": 31.8, "vram_free_gb": 13.0, "ram_free_gb": 20.0}
    m = {str(flash): {"write": 4.5, "read": 23.6, "turn": 902.7}, str(q4): {"write": 23.4, "read": 390.0, "turn": 65.0},
         str(tiny): {"write": 76.0, "read": 2000.0, "turn": 10.0}}
    rows = {r["name"]: r for r in lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE)}
    assert rows[flash.name]["ability"] > rows[q4.name]["ability"] / lb.ENOUGH            # 真的强很多
    assert rows[q4.name]["verdict"] == "best" and rows[q4.name]["why"].startswith("能力优先：每秒能写 10 tok 以上")
    assert rows[flash.name]["verdict"] == "ok" and "每秒只写 4.5 tok，不到 10" in rows[flash.name]["why"]
    assert rows[tiny.name]["verdict"] == "weak" and rows[tiny.name]["why"].startswith("能力太弱")   # 小模型：看它本身
    abilities = {n: r["ability"] for n, r in rows.items()}
    m[str(flash)] = {"write": 18.0, "read": 300.0, "turn": 80.0}                        # Strata 让它够快了：用它
    rows = {r["name"]: r for r in lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE)}
    assert rows[flash.name]["verdict"] == "best"
    assert rows[q4.name]["verdict"] == "ok" and "能力" in rows[q4.name]["why"]           # 只是比它弱，不是“能力不够”
    assert {n: r["ability"] for n, r in rows.items()} == abilities                       # 速度变了，能力一点没变
    for r in rows.values():
        assert "能力不够" not in r["why"]


def test_the_same_model_picks_the_less_squeezed_quant_when_both_are_fast_enough(tmp_path):
    """12-06 他：Q4_K_M 和 IQ3_S 她分不出，说“能力差不多”挑了快的 IQ3_S。能力优先：都到 10 tok/s 就挑压得少的。"""
    a = sized(tmp_path / "Qwen3.8-27B-IQ3_S.gguf", 13.0, experts=0, name="Qwen3.8 27B")
    b = sized(tmp_path / "Qwen3.8-27B-Q4_K_M.gguf", 16.5, experts=0, name="Qwen3.8 27B")
    found = [{"path": str(a), "name": a.name}, {"path": str(b), "name": b.name}]
    hw = {"vram_gb": 15.9, "ram_gb": 31.9, "vram_free_gb": 13.0, "ram_free_gb": 12.0}
    m = {str(a): {"write": 20.7, "read": 200.0, "turn": 100.0}, str(b): {"write": 15.4, "read": 190.0, "turn": 190.0}}
    rows = lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE)
    best = next(r for r in rows if r["verdict"] == "best")
    other = next(r for r in rows if r is not best)
    assert best["name"] == b.name and best["ability"] > other["ability"]
    assert other["why"] == "备选：同一个模型压得更狠，能力弱一点"
    assert "差不多" not in other["why"] and "秒" not in other["why"]
    m[str(b)] = {"write": 8.0, "read": 150.0, "turn": 250.0}            # 压得少的写不到 10：不能用，挑够快的
    best = next(r for r in lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE) if r["verdict"] == "best")
    assert best["name"] == a.name


def test_quant_keeps_more_ability_the_more_bits_it_has():
    keep = [lb.quant_keep(b) for b in (2.0, 3.0, 3.5, 4.4, 5.1, 6.6, 8.5, 16.0)]
    assert keep == sorted(keep) and len(set(keep[:6])) == 6           # 位数多一点能力就高一点，不再分档
    assert lb.quant_keep(0) == 1.0 and lb.quant_keep(16) == 1.0 and abs(lb.quant_keep(4.5) - 0.96) < 1e-9


@pytest.mark.parametrize("name,gguf,label", [
    ("Qwen4-35B-A3B-Uncensored-AD-IQ3_S.gguf", "Q4_0", "IQ3_S"),       # 文件里占得最多的是 Q4_0，他认的是 IQ3_S
    ("Qwen4-35B-A3B-Abliterated-Q4_K_M.gguf", "Q4_K", "Q4_K_M"),
    ("Qwen3-14B-Uncensored.Q4_K_S.gguf", "Q4_K", "Q4_K_S"),
    ("Qwen3.8-27B-IQ3_S-3.23bpw.gguf", "IQ3_XXS", "IQ3_S"),
    ("Qwen3.8-Flash-Next-IQ3_S-00001-of-00002.gguf", "IQ4_NL", "IQ3_S"),
    ("qwen3-4b-heretic-f16.gguf", "F16", "F16"),
    ("gpt-oss-20b-mxfp4.gguf", "MXFP4", "MXFP4"),
    ("my-model.gguf", "Q5_K", "Q5_K"),                                   # 文件名里没有：用文件里的
])
def test_quant_label_uses_the_name_he_knows(name, gguf, label):
    assert lb.quant_label(name, gguf) == label


def test_basic_launch_still_opens_enough_context_for_what_she_sends(env):
    # 12-06：完整的设置起不来退到“基本参数”时上下文写死 16384，她一次要带 3.2 万个词，件件失败；开长重开也还是 16384
    b, h, popen = make(env)
    b.tick()
    b.note_timings({"prompt_n": 31000, "cache_n": 0})
    basic = b.command(lb.Profile(minimal=True))
    ctx = int(basic[basic.index("-c") + 1])
    assert ctx >= b.ctx_floor() > 31000 and ctx >= lb.FIT_CTX
    b.conf = lambda: lb.BrainConf(enabled=True, ctx=20480)                # 他自己指定的照用
    basic = b.command(lb.Profile(minimal=True))
    assert basic[basic.index("-c") + 1] == "20480"


def test_a_remembered_basic_launch_from_the_old_bug_gets_one_more_full_try(env):
    b, h, popen = make(env)
    b.tick()
    rec = b._rec()
    rec["works"] = asdict(lb.Profile(parallel=1, minimal=True))           # 旧版本记下的：文件夹没建逼出来的“基本参数”
    rec["best"] = asdict(lb.Profile(parallel=1, minimal=True))
    rec.pop("launch_v", None)
    assert b.initial_profile().minimal is False                          # 再试一次完整的
    b.stop()
    b.start()
    assert "--fit-ctx" in popen.calls[-1] and b._rec()["launch_v"] == lb.LAUNCH_V
    assert b._rec()["best"]["minimal"] is False and b.initial_profile().minimal is False
    b._rec()["works"] = asdict(lb.Profile(parallel=1, minimal=True))      # 新版本试过还是只能开基本参数：就记着用
    b._rec().pop("best")
    assert b.initial_profile().minimal is True


# ---------------------------------------------------------------- 12-06 他：“现在模型选择有问题啊”
def qwen4(path: Path, gb: float, qtype=12):
    """像 Qwen4-35B-A3B：约 34B 计算用的参数（每次用约 3B），外加一张约 21B 的 n-gram 查表（per_layer_token_embd）。"""
    return real_gguf(path, gb, arch="qwen4exp", layers=40, hidden=2048, experts=256, used=8, ffn=512, qtype=qtype,
                     name="Qwen4 35B A3B", extra=[("per_layer_token_embd.weight", [256, 82_000_000])])


def test_lookup_tables_are_not_counted_as_parameters_or_per_token_reads(tmp_path):
    """截图：Qwen4-35B-A3B 写成“56B 参数（每次用 24B）”、“放不下，每秒 0.5 tok”。查表的那 21B 每个字只读几行、不进显卡。"""
    p = qwen4(tmp_path / "Qwen4-35B-A3B-Abliterated-Q4_K_M.gguf", 33.6)
    info = lb.read_gguf(p)
    assert 20e9 < info["lookup_params"] < 22e9 and info["lookup_bytes"] > 10 * 1024 ** 3
    hw = {"vram_gb": 15.9, "ram_gb": 31.8, "ram_free_gb": 8.0}
    a = lb.assess({"path": str(p), "name": p.name}, hw)
    assert 30 < a["total"] < 37 and a["active"] < 5 and 20 < a["lookup"] < 22
    assert 4 < a["bpw"] < 6                                          # 不含查表的那部分
    assert a["fits"] and a["speed"] > lb.TOO_SLOW and a["disk"] < 4   # 要算的那部分约 22 GB（以前按 33.6 GB 算：差 13.5 GB）
    roomy = lb.assess({"path": str(p), "name": p.name}, {**hw, "ram_free_gb": 12.0})
    assert not roomy["disk"] and roomy["speed"] > 10                 # 内存空着 12 GB：全放得下
    rows = lb.rank_models([{"path": str(p), "name": p.name}], hw, usable=lb.USABLE)
    assert rows[0]["verdict"] == "best" and "放不下" not in rows[0]["why"]
    # 没有查表的模型照旧
    plain = lb.assess({"path": str(real_gguf(tmp_path / "Qwen3-30B-A3B-Q4_K_M.gguf", 17.3)), "name": "x"}, hw)
    assert plain["lookup"] == 0 and plain["lookup_gb"] == 0


def test_speed_in_the_backup_reason_keeps_a_decimal_below_twenty(tmp_path):
    """截图：实测 9.6 写成“实测每秒写 10 tok — 备选：每秒只写 10 tok，不到 10”。"""
    assert lb.tok_s(9.6) == "9.6" and lb.tok_s(10.0) == "10" and lb.tok_s(35.04) == "35" and lb.tok_s(5.5) == "5.5"
    strong = sized(tmp_path / "Qwen3.8-27B-IQ4_XS.gguf", 14.5, experts=0, name="Qwen3.8 27B")
    small = sized(tmp_path / "Qwen3.8-27B-IQ3_S.gguf", 10.3, experts=0, name="Qwen3.8 27B")
    found = [{"path": str(strong), "name": strong.name}, {"path": str(small), "name": small.name}]
    hw = {"vram_gb": 15.9, "ram_gb": 31.9, "vram_free_gb": 13.0, "ram_free_gb": 12.0}
    m = {str(strong): {"write": 9.6, "read": 60.0, "turn": 90.0}, str(small): {"write": 35.0, "read": 500.0, "turn": 7.0}}
    rows = {r["name"]: r for r in lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE)}
    assert rows[small.name]["verdict"] == "best"
    assert "每秒只写 9.6 tok，不到 10" in rows[strong.name]["why"]


def test_models_list_has_no_write_speed_for_models_that_cannot_chat(env):
    b, h, _ = make(env)
    flux = real_gguf(env["tmp"] / "models" / "flux1-schnell-Q4_K_M.gguf", 6.9, arch="flux", experts=0, tokenizer=False)
    b.found = [{"path": str(env["model"]), "name": env["model"].name}, {"path": str(flux), "name": flux.name}]
    rows = {r["name"]: r for r in b.models()}
    assert rows[flux.name]["speed"] is None and "画图" in rows[flux.name]["why"]


def test_the_top_bar_follows_the_model_that_is_running_now(app_state, env):
    """截图：顶栏写着几个小时前那句回答带来的 Qwen4-35B-A3B（186 tok/s），后台早换成 Qwen3.8-27B。
    顶栏的名字以后端为准：/api/state 带上，/api/brain/now 每半分钟问一次。"""
    st, c = app_state
    assert c.get("/api/brain/now").json() == {"status": lb.OFF}
    assert c.get("/api/state").json()["brain"] == {"status": lb.OFF}
    st.brain.model = {"path": str(env["model"]), "name": "Qwen3.8-27B-IQ3_S-3.23bpw.gguf"}
    st.brain.status = lb.READY
    st.brain.measured = lambda path, raw=False: {"write": 35.04, "turn": 7.2}
    now = c.get("/api/brain/now").json()
    assert now == {"model": "Qwen3.8-27B", "name": "Qwen3.8-27B-IQ3_S-3.23bpw.gguf", "status": lb.READY, "write": 35.0}
    assert c.get("/api/state").json()["brain"]["model"] == "Qwen3.8-27B"
    from yuandai import models
    stats = models.new_stats()
    models.with_stats(stats, lambda: models.note_call_stats("yuandai-brain", True, None, 1, 2, 3, None, None))
    st.brain.model["name"] = "Qwen3.8-27B-Q4_K_M.gguf"
    assert models.stats_brief(stats)["model"] == now["name"]
    assert c.get("/api/brain/now").json()["name"] == "Qwen3.8-27B-Q4_K_M.gguf"


def test_lookup_tables_are_read_on_demand_when_the_engine_supports_it():
    assert lb.parse_caps("--lazy-mode MODE")["lazy"] and not lb.parse_caps("--fit-ctx")["lazy"]


# ---------------------------------------------------------------- 12-06：按聊天的长度实测；每个模型选对引擎
def long_or_short(short=(490.0, 35.0), long=(93.0, 11.7), at=20000):
    """像他的 27B IQ3_S：短测（一千多个词、同一段话抄 12 遍）每秒写 35，前面两三万个词的真实聊天只有 11.7。"""
    def speed(args, body):
        n = sum(len(str(m.get("content") or "")) for m in body.get("messages") or [])
        return long if n > at else short
    return speed


def test_the_real_test_reads_as_much_as_their_chats(env):
    b, h, _ = make(env, speed=long_or_short())
    b.tick()
    assert b.status == lb.READY
    b._state["work"] = {"read": 19269.6, "write": 388.4, "n": 24}
    b._state["prompt_max"] = {"n": 84837, "at": time.time()}
    depth, write = b.bench_shape()
    assert 19269 <= depth <= lb.BENCH_DEPTH[1] and write == 388
    one = b.bench_real()
    assert one["real"] == lb.BENCH_V and one["write"] == 11.7 and one["read"] == 93.0
    assert b.bench()["write"] == 35.0                                    # 短测还是 35：只拿来在设置之间先筛
    text = lb.bench_material(int(depth * lb.BENCH_CHARS_PER_TOKEN))
    lines = [x for x in text.splitlines() if x.strip()]
    assert len(text) >= depth * 2 and len(set(lines)) > len(lines) * 0.5   # 内容不重复（不是一段话抄很多遍）


def test_the_short_test_never_decides_which_model_is_faster(env):
    """短测的 35 只在同一个模型的设置之间比；measured（比模型用的）只认按聊天长度实测的 11.7。"""
    b, h, _ = make(env, speed=long_or_short())
    b.tick()
    h["idle"] = True
    b.tick()
    assert b.tuned()
    res = b._state["tune"][b.tune_key()]["results"]
    assert any(r.get("write") == 35.0 and not r.get("real") for r in res)
    assert any(r.get("write") == 11.7 and r.get("real") == lb.BENCH_V for r in res)
    assert b.measured(b.model["path"])["write"] == 11.7
    away = " ".join(e["what"] for e in b._state["away"])
    assert "按聊天的长度" in away and "11.7" in away


def test_an_old_round_measured_only_with_the_short_test_is_redone(env):
    b, h, _ = make(env)
    b.tick()
    b._state.setdefault("tune", {})[b.tune_key()] = {"done": time.time(), "round": 1.0, "results": [
        {"profile": asdict(b.profile), "read": 488.8, "write": 35.0, "turn": 7.3, "at": time.time()}]}
    assert "短短一段" in b._round_stale(b._state["tune"][b.tune_key()]) and not b.tuned()
    assert b.measured(b.model["path"]) is None                           # 只有短测：不算实测过


def test_unmeasured_models_are_discounted_like_the_one_that_runs(env):
    """没实测过的按电脑估（理论值）；现在这个实际只有估计的一半，别的也按一半算，和实测过的放一起比才公平。"""
    b, h, _ = make(env)
    b.tick()
    est = lb.assess({**b.model, **lb.read_gguf(Path(b.model["path"]))}, b.hw_now())["speed"]
    b._state.setdefault("live", {})[b._live_key(b.model["path"])] = {"write": round(est * 0.5, 1), "read": 100.0}
    k = b.calib()
    assert k is not None and 0.45 <= k <= 0.55 and b.rule()["calib"] == k
    other = sized(env["tmp"] / "models" / "Qwen3.8-27B-IQ3_S.gguf", 10.3, experts=0, name="Qwen3.8 27B")
    found = [{"path": str(other), "name": other.name}]
    plain = lb.rank_models(found, b.hw_now())[0]
    fair = lb.rank_models(found, b.hw_now(), calib=k)[0]
    assert fair["speed"] == round(plain["speed"] * k, 1) and fair["calibrated"] == k


def two_engines(env, kind="rocm", build="b12900"):
    alt = env["tmp"] / "data" / "brain" / "engine" / f"{build}-{kind}"
    alt.mkdir(parents=True)
    (alt / lb.exe_name()).write_text("x", encoding="utf-8")
    return alt / lb.exe_name()


def test_each_model_tries_every_engine_and_keeps_the_fastest(env):
    """AMD 显卡：Vulkan 版之外还有 ROCm 版，同一个模型谁快不一定。各自把设置试一轮、按聊天的长度实测，快的留下。"""
    alt = two_engines(env)
    speed = lambda args, body: (400.0, 22.0) if "b12900-rocm" in args[0] else (250.0, 14.0)   # noqa: E731
    b, h, popen = make(env, speed=speed)
    b.tick()
    main = b.engine_path()
    assert lb.engine_kind(main) == "" and [lb.engine_kind(e) for e in b.engine_candidates(b.model["path"])] == ["", "rocm"]
    h["idle"] = True
    for _ in range(6):
        b.tick()
        if b._state.get("engine_for"):
            break
    assert str(b.engine_path()) == str(alt) and b._state["engine_kind"] == "rocm"
    assert b.status == lb.READY and "b12900-rocm" in popen.calls[-1][0]
    assert b.measured(b.model["path"])["write"] == 22.0
    assert b.measured(b.model["path"], engine=main)["write"] == 14.0
    away = " ".join(e["what"] for e in b._state["away"])
    assert "以后用引擎 b12900 ROCm" in away
    assert b.engine_trial_target() is None                               # 都试过了


def test_a_slower_engine_is_tried_once_and_she_goes_back(env):
    two_engines(env)
    speed = lambda args, body: (100.0, 9.0) if "b12900-rocm" in args[0] else (250.0, 14.0)   # noqa: E731
    b, h, popen = make(env, speed=speed)
    b.tick()
    main = str(b.engine_path())
    h["idle"] = True
    for _ in range(6):
        b.tick()
    assert str(b.engine_path()) == main and not b._state.get("engine_for")
    assert popen.calls[-1][0] == main and b.status == lb.READY
    assert "不比 b12833 快" in " ".join(e["what"] for e in b._state["away"])
    assert b.engine_trial_target() is None


def test_an_engine_that_cannot_start_the_model_is_noted(env, monkeypatch):
    alt = two_engines(env)
    b, h, popen = make(env)
    b.tick()
    h["idle"] = True
    b.tick()                                                             # 先把现在的引擎上的设置试完
    real_start = b.start

    def start(*a, **kw):
        if str(b.engine_path()) == str(alt):
            b.status = lb.FAILED
            return False
        return real_start(*a, **kw)
    monkeypatch.setattr(b, "start", start)
    assert b.engine_trial(alt) is False
    t = b._state["engine_trials"][f"{b.model['path']}|{alt}"]
    assert t["done"] and t["failed"] and "开不起来" in b._state["away"][-1]["what"]
    assert b.engine_trial_target() is None and lb.engine_kind(b.engine_path()) == ""


def test_amd_gets_a_rocm_build_to_compare(env, monkeypatch):
    monkeypatch.setattr(lb.sys, "platform", "win32")
    (env["engine"] / lb.exe_name()).write_text("x", encoding="utf-8")     # Windows 上的名字
    assert lb.alt_patterns("AMD Radeon RX 9060 XT", nvidia=False)[0][0] == "rocm"
    assert lb.alt_patterns("RX 9060 XT", nvidia=True)[0][0] == "vulkan"
    assert lb.alt_patterns("Intel Arc", nvidia=False) == []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"build/bin/{lb.exe_name()}", "binary")
    data = buf.getvalue()
    _, server = server_transport()

    def handler(req):
        if req.url.host == "api.github.com":
            return httpx.Response(200, json=[{"tag_name": "b13032", "assets": [
                {"name": "llama-b13032-bin-win-vulkan-x64.zip", "browser_download_url": "https://dl.example/v.zip", "size": 1},
                {"name": "llama-b13032-bin-win-rocm-10.0-x64.zip", "browser_download_url": "https://dl.example/r.zip",
                 "size": len(data)}]}])
        if req.url.host == "dl.example":
            assert req.url.path == "/r.zip"
            return ranged(data, req)
        return server.handle_request(req)
    b, h, _ = make(env, hw={"gpu": "AMD Radeon RX 9060 XT", "vram_gb": 15.9, "ram_gb": 31.8})
    b.transport = httpx.MockTransport(handler)
    monkeypatch.setattr(lb, "alt_patterns", lambda gpu="", nvidia=None: [("rocm", "*bin-win-rocm-*x64.zip", "")])
    b.tick()
    assert b.alt_engine_due()
    b.download_alt_engine(wait=True)
    assert not b.job.get("error"), b.job
    got = [e for e in b.own_engines() if lb.engine_kind(e) == "rocm"]
    assert got and "b13032-rocm" in str(got[0]) and lb.engine_label(got[0]) == "b13032 ROCm"
    assert not b.alt_engine_due()
    assert lb.engine_kind(b.engine_path()) == ""                         # 主要的还是 Vulkan 版，试过才换


# ---------------------------------------------------------------- 12-06：另一种引擎 Strata（strata_engine.py）
from yuandai import strata_engine as se  # noqa: E402


class StrataPopen(Popen):
    """假的 strata launch：准备好、在后台开好服务就返回（退出码 0，最后一行是 --output json 的结果）；fail 不空 = 开不起来。"""

    def __init__(self, fail=""):
        super().__init__()
        self.strata_fail = fail

    def __call__(self, cmd, stdout=None, **kw):
        if not se.is_strata(cmd[0]):
            return super().__call__(cmd, stdout=stdout, **kw)
        self.calls.append(cmd)
        if self.strata_fail:
            res, code = {"schema_version": 1, "ok": False, "error": {"code": "start", "message": self.strata_fail}}, 1
        else:
            res, code = {"schema_version": 1, "ok": True, "name": "yuandai", "profile": "launch-yuandai",
                         "urls": ["http://127.0.0.1:8091"]}, 0
        stdout.write("Preparing the model...\n" + json.dumps(res) + "\n")
        stdout.flush()
        p = FakeProc(code)
        self.procs.append(p)
        return p


def fake_strata(env, version="0.2.28") -> Path:
    cli = env["tmp"] / "data" / "brain" / "strata" / version / "bin" / ("strata.cmd" if lb.sys.platform.startswith("win") else "strata")
    cli.parent.mkdir(parents=True)
    cli.write_text("@echo off", encoding="utf-8")
    return cli


def stub_run(b):
    calls = []

    def run(cmd, timeout=300):
        calls.append(cmd)
        return 0, ""
    b.strata_run = run
    return calls


def strata_faster(fast=(600.0, 30.0), slow=(250.0, 14.0)):
    return lambda args, body: fast if se.is_strata(args[0]) else slow


def test_strata_pieces():
    sha = "a" * 64
    m = se.parse_manifest(f"windows-x86_64 0.2.28 t/w.zip {sha} 62914560\nlinux-x86_64 0.2.28 t/l.zip {'b' * 64} 7\n",
                          "windows-x86_64")
    assert m == {"version": "0.2.28", "file": "t/w.zip", "sha256": sha, "size": 62914560}
    assert se.parse_manifest("windows-x86_64 0.2.28 t/w.zip nothex 1", "windows-x86_64") is None
    cmd = se.launch_cmd("C:/S/0.2.28/bin/strata.cmd", "D:/m/Flash-00001-of-00002.gguf", 8091, 65536, mtp=False, kv="q4_0",
                        tune=True)
    for pair in (("--model-path", "D:/m/Flash-00001-of-00002.gguf"), ("--context", "65536"), ("--port", "8091"),
                 ("--access", "local"), ("--kv", "q4_0"), ("--mtp", "off"), ("--vision", "off"), ("--tune", "quick"),
                 ("--save-preset", se.PRESET), ("--output", "json")):
        assert cmd[cmd.index(pair[0]) + 1] == pair[1]
    assert "--no-tui" in cmd and "--yes" in cmd and "--no-api-key" in cmd and "--restart" in cmd
    assert se.stop_cmd("x/strata") == ["x/strata", "launch", "--stop", "--preset", se.PRESET]
    log = 'Preparing\n{"schema_version": 1, "ok": false, "error": {"code": "x", "message": "no host memory for the experts"}}\n'
    assert se.launch_result(log)["ok"] is False and se.failure(log) == "no host memory for the experts"
    assert se.failure("a\nengine crashed\n") == "engine crashed"
    t = {"prompt_n": 19000, "prompt_ms": 38000.0, "prompt_per_second": 500.0, "predicted_n": 300, "predicted_ms": 10000.0,
         "predicted_per_second": 30.0}
    lines = se.timings_lines(t)
    assert lb.LIVE_PROMPT.search(lines).groups() == ("19000", "500.00")
    assert lb.LIVE_EVAL.search(lines).groups() == ("300", "30.00")
    assert se.gpu_ok("AMD Radeon RX 9060 XT") and se.gpu_ok("NVIDIA GeForce RTX 4070") and not se.gpu_ok("Intel Arc A770")
    assert not se.gpu_ok("AMD Radeon RX 580")
    assert se.supports("qwen4exp") and se.supports("qwen35moe") and not se.supports("qwen35")   # 稠密 27B 它不跑
    assert se.label("C:/x/strata/0.2.28/bin/strata.cmd") == "Strata 0.2.28"
    assert lb.engine_kind("C:/x/strata/0.2.28/bin/strata.cmd") == "strata"
    assert lb.engine_label("C:/x/strata/0.2.28/bin/strata.cmd") == "Strata 0.2.28"


def _strata_zip(name: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"strata-terminal/bin/{name}", "#!/bin/sh\n")
        z.writestr("strata-terminal/README.md", "Strata")
    return buf.getvalue()


def _strata_feed(data: bytes, sha: str | None = None):
    import hashlib
    sha = sha or hashlib.sha256(data).hexdigest()
    plat = se.platform_key()
    manifest = f"{plat} 0.2.28 strata-terminal-0.2.28.zip {sha} {len(data)}\n"
    _, server = server_transport()

    def handler(req):
        if req.url.host == "github.com" and req.url.path.endswith("/install-manifest.txt"):
            return httpx.Response(200, text=manifest)
        if req.url.host == "github.com" and req.url.path.endswith("/strata-terminal-0.2.28.zip"):
            return httpx.Response(200, content=data, headers={"content-length": str(len(data))})
        if req.url.host in ("github.com", "gh-proxy.com", "ghfast.top", "ghproxy.net"):
            return httpx.Response(404)
        return server.handle_request(req)
    return httpx.MockTransport(handler)


def test_strata_installs_itself_checks_the_checksum_and_signature_and_tells_him(env):
    """低风险的开源工具她自己装（MIT、5 万多星、发布有校验和和签名），装完告诉他。不用 irm | iex：照它的安装脚本做。"""
    if not se.platform_key():
        pytest.skip("Strata 没有这种电脑的版本")
    name = "strata.cmd" if lb.sys.platform.startswith("win") else "strata"
    b, h, _ = make(env, strata=True)
    calls = stub_run(b)
    b.transport = _strata_feed(_strata_zip(name))
    b.tick()
    assert b.strata_due()                                            # AMD 9060 XT、有 Qwen3.6-35B-A3B（qwen35moe）、还没装
    h["idle"] = True
    b._state.setdefault("tune", {})[b.tune_key()] = {"done": time.time(), "round": time.time(), "results": [
        {"profile": asdict(b.profile), "read": 250.0, "write": 14.0, "turn": 30.0, "real": lb.BENCH_V, "at": time.time()}]}
    b.install_strata(b.job)
    cli = b.strata_cli()
    assert cli is not None and cli.name == name and "0.2.28" in str(cli)
    assert any(c[1:4] == ["update", "--check", "--no-engine"] for c in calls)   # 让它自己验发布的签名
    assert b._state["strata"]["version"] == "0.2.28" and not b.strata_due()
    assert "自己装了 Strata 0.2.28" in b._state["away"][-1]["what"]
    assert [lb.engine_kind(e) for e in b.engine_candidates(b.model["path"])] == ["", "strata"]
    assert not list((env["tmp"] / "data" / "brain" / "strata").glob(".*.part"))


def test_strata_is_not_installed_when_the_checksum_or_signature_is_wrong(env):
    if not se.platform_key():
        pytest.skip("Strata 没有这种电脑的版本")
    name = "strata.cmd" if lb.sys.platform.startswith("win") else "strata"
    b, h, _ = make(env, strata=True)
    stub_run(b)
    b.transport = _strata_feed(_strata_zip(name), sha="0" * 64)
    with pytest.raises(Exception):
        b.install_strata(b.job)
    assert b.strata_cli() is None and b._state["strata"]["error"]
    b2, _, _ = make(env, strata=True)
    b2.strata_run = lambda cmd, timeout=300: (1, '{"schema_version": 1, "ok": false, "error": {"message": "bad signature"}}')
    b2.transport = _strata_feed(_strata_zip(name))
    with pytest.raises(RuntimeError, match="签名"):
        b2.install_strata(b2.job)
    assert b2.strata_cli() is None and not list((env["tmp"] / "data" / "brain" / "strata").glob(".*.part"))


def test_a_model_strata_runs_faster_switches_to_strata(env):
    """他的 Qwen3.6-35B-A3B：llama.cpp 上按聊天的长度每秒写 14，Strata 上 30——以后用 Strata 开它。"""
    cli = fake_strata(env)
    b, h, popen = make(env, popen=StrataPopen(), speed=strata_faster())
    calls = stub_run(b)
    b.tick()
    assert b.status == lb.READY and lb.engine_kind(b.engine_path()) == ""
    assert [lb.engine_kind(e) for e in b.engine_candidates(b.model["path"])] == ["", "strata"]
    h["idle"] = True
    for _ in range(6):
        b.tick()
        if b._state.get("engine_for"):
            break
    assert str(b.engine_path()) == str(cli) and b.status == lb.READY
    launches = [c for c in popen.calls if se.is_strata(c[0])]
    assert launches and all(c[c.index("--model-path") + 1] == str(env["model"]) for c in launches)
    assert any("--tune" in c for c in launches)                     # 他不在、第一次：让它自己调参数
    assert {c[c.index("--kv") + 1] for c in launches} >= {"int8", "q4_0"} and {c[c.index("--mtp") + 1] for c in launches} == {"on", "off"}
    assert any(c[1:3] == ["launch", "--stop"] for c in calls)        # 换设置、换回去时关掉她开的那个
    assert b.measured(b.model["path"])["write"] == 30.0
    away = " ".join(e["what"] for e in b._state["away"])
    assert "以后用引擎 Strata 0.2.28" in away
    assert b.engine_trial_target() is None
    assert b.snapshot()[0]["engines"]["for"][env["model"].name]["engine"] == "Strata 0.2.28"


def test_strata_that_cannot_start_is_noted_and_she_stays_on_llama(env):
    fake_strata(env)
    b, h, popen = make(env, popen=StrataPopen(fail="no host memory for the experts"), speed=strata_faster())
    stub_run(b)
    b.tick()
    main = str(b.engine_path())
    h["idle"] = True
    for _ in range(6):
        b.tick()
    cli = str(b.strata_cli())
    t = b._state["engine_trials"][f"{b.model['path']}|{cli}"]
    assert t["done"] and t["failed"]
    launches = [c for c in popen.calls if se.is_strata(c[0])]
    assert any("--tune" in c for c in launches) and any("--tune" not in c and c[c.index("--mtp") + 1] == "off" for c in launches)
    assert "no host memory" in b._state["strata"]["last"]["why"]
    snap = b.snapshot()[0]["engines"]["strata"]                      # 云端看得到为什么开不起来（不带路径）
    assert "no host memory" in snap["last"]["why"] and str(env["tmp"]) not in json.dumps(snap)
    assert str(b.engine_path()) == main and b.status == lb.READY and popen.calls[-1][0] == main
    assert "开不起来" in " ".join(e["what"] for e in b._state["away"])
    assert b.engine_trial_target() is None


def test_if_strata_breaks_later_the_model_goes_back_to_llama(env):
    cli = fake_strata(env)
    popen = StrataPopen(fail="engine package missing")
    b, h, _ = make(env, popen=popen)
    stub_run(b)
    b._state["engine_for"] = {str(env["model"]): {"engine": str(cli), "write": 30.0, "turn": 12.0}}
    b.tick()
    assert b.status == lb.READY and lb.engine_kind(b.engine_path()) == "" and not b._state.get("engine_for")
    assert "先换回 llama.cpp" in b._state["away"][-1]["what"]


def test_strata_live_speed_is_read_from_its_status(env):
    cli = fake_strata(env)
    _, server = server_transport()
    t = {"prompt_n": 19000, "prompt_ms": 38000.0, "prompt_per_second": 500.0, "predicted_n": 300,
         "predicted_ms": 10000.0, "predicted_per_second": 30.0, "at": 1234}

    def handler(req):
        if req.url.path == "/v1/status":
            return httpx.Response(200, json={"service": "strata", "last_timings": t})
        return server.handle_request(req)
    b, h, _ = make(env, popen=StrataPopen())
    stub_run(b)
    b.transport = httpx.MockTransport(handler)
    b._state["engine_for"] = {str(env["model"]): {"engine": str(cli)}}
    b.tick()
    assert b.status == lb.READY and isinstance(b.proc, se.StrataProc)
    b.tick()
    assert b.live(b.model["path"])["write"] == 30.0 and b.live(b.model["path"])["read"] == 500.0
    b.stop()
    assert b.status == lb.OFF and not b._state["strata"].get("up")


def test_a_big_moe_model_too_slow_on_llama_is_measured_on_strata(env):
    """Flash-Next 这种放不下显存 + 内存的：llama.cpp 估计每秒零点几，排不上；Strata 把专家分层放，实测够快就能排上。"""
    cli = fake_strata(env)
    flash = real_gguf(env["tmp"] / "models" / "Qwen3.8-Flash-Next-IQ3_S.gguf", 78.1, arch="qwen4exp", layers=48,
                      hidden=4096, experts=512, ffn=1024, qtype=21, name="Qwen3.8 Flash Next")
    b, h, popen = make(env, popen=StrataPopen(), speed=strata_faster(fast=(400.0, 18.0)), prefer="ability")
    stub_run(b)
    b.tick()
    here = b.model["path"]
    assert here == str(env["model"])
    rows = {r["name"]: r for r in b.models()}
    # llama.cpp：放不下、估得很慢；很稀疏的 MoE 估不准，列为“还没实测”，不拿它当“她会用这个”
    assert rows[flash.name]["verdict"] == "ok" and rows[flash.name].get("unsure")
    h["idle"] = True
    cand = b.strata_trial_target()
    assert cand is not None and cand["path"] == str(flash)
    assert b.strata_trial(cand) is True
    assert b._state["engine_for"][str(flash)]["engine"] == str(cli)
    assert b.model["path"] == here and b.status == lb.READY and not se.is_strata(popen.calls[-1][0])   # 换回原来的
    assert b.measured(str(flash))["write"] == 18.0
    rows = {r["name"]: r for r in b.models()}
    assert rows[flash.name]["verdict"] == "best"                   # 实测够快、能力最强：能力优先排第一
    assert b.trial_target()["path"] == str(flash)
    assert b.strata_trial_target() is None
    assert "以后用 Strata 开" in " ".join(e["what"] for e in b._state["away"])


def test_the_big_moe_she_is_on_gets_strata_first_not_after_every_llama_build(env):
    """12-07 他：“Flash-Next 引擎试的都是 llama，没有试过 strata”。现在用的就是 Flash-Next（78 GB，显存 + 内存放不下）：
    以前 Strata 排在每个 llama.cpp 版本的快筛、细测后面，太慢时又先换别的模型，一次都轮不到。现在他一离开就先用 Strata 试它。"""
    cli = fake_strata(env)
    flash = real_gguf(env["tmp"] / "models" / "Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00001-of-00002.gguf", 78.1,
                      arch="qwen4exp", layers=48, hidden=4096, experts=512, ffn=1024, qtype=21, name="Qwen3.8 Flash Next")
    b, h, popen = make(env, popen=StrataPopen(), speed=strata_faster(fast=(400.0, 18.0)))
    stub_run(b)
    b.tick()
    b.stop()
    b.model = {k: v for k, v in next(f for f in b.found if f["path"] == str(flash)).items() if k not in ("verdict", "why")}
    b.start(wait=True)
    assert b.status == lb.READY and not se.is_strata(b.engine_path())
    assert b.strata_first() == (True, cli)
    assert b.search_plan()["steps"][0]["what"].startswith("先用 Strata 试")
    h["idle"] = True
    n = len(popen.calls)
    b.tick()                                                           # 他一离开：先 Strata，不先在 llama.cpp 上试设置
    first = [c for c in popen.calls[n:] if not (len(c) > 2 and c[1:3] == ["launch", "--stop"])][0]
    assert se.is_strata(first[0]) and first[first.index("--model-path") + 1] == str(flash)
    t = b._state["engine_trials"][f"{flash}|{cli}"]
    assert t["done"] and not t.get("failed")
    assert b._state["engine_for"][str(flash)]["engine"] == str(cli) and se.is_strata(b.engine_path())
    assert b.strata_first() == (False, cli)                            # 试过了不再先试


def test_a_stronger_big_moe_gets_its_strata_trial_before_the_current_models_llama_builds(env):
    """12-07：Flash-Next 不再被当成“最好的”硬用（一句 15 分钟），换回写得够快的模型以后，它的 Strata 试验也不能排在
    现在这个模型的一个个 llama.cpp 版本后面——他一离开就先试它。"""
    cli = fake_strata(env)
    flash = real_gguf(env["tmp"] / "models" / "Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00001-of-00002.gguf", 78.1,
                      arch="qwen4exp", layers=48, hidden=4096, experts=512, ffn=1024, qtype=21, name="Qwen3.8 Flash Next")
    b, h, popen = make(env, popen=StrataPopen(), speed=strata_faster(fast=(400.0, 18.0)), prefer="ability")
    stub_run(b)
    b.tick()
    here = b.model["path"]
    assert here == str(env["model"]) and b.strata_first()[0] is False
    big = b.strata_trial_target(stronger=True)
    assert big is not None and big["path"] == str(flash)
    b._plan_cache = None
    assert any(s["what"].startswith("先用 Strata 试更强的") for s in b.search_plan()["steps"])
    h["idle"] = True
    n = len(popen.calls)
    b.tick()
    first = [c for c in popen.calls[n:] if not (len(c) > 2 and c[1:3] == ["launch", "--stop"])][0]
    assert se.is_strata(first[0]) and first[first.index("--model-path") + 1] == str(flash)
    assert b._state["engine_for"][str(flash)]["engine"] == str(cli)
    assert b.strata_trial_target(stronger=True) is None                    # 试过了不再先试


def test_strata_first_names_why_it_could_not_open_the_model(env):
    fake_strata(env)
    flash = real_gguf(env["tmp"] / "models" / "Qwen3.8-Flash-Next-IQ3_S-00001-of-00002.gguf", 78.1,
                      arch="qwen4exp", layers=48, hidden=4096, experts=512, ffn=1024, qtype=21, name="Qwen3.8 Flash Next")
    b, h, popen = make(env, popen=StrataPopen(fail="this is not a model size Strata knows"))
    stub_run(b)
    b.tick()
    b.stop()
    b.model = {k: v for k, v in next(f for f in b.found if f["path"] == str(flash)).items() if k not in ("verdict", "why")}
    b.start(wait=True)
    h["idle"] = True
    b.tick()
    t = b._state["engine_trials"][f"{flash}|{b.strata_cli()}"]
    assert t["failed"] and "model size" in t["why"]
    assert "not a model size Strata knows" in b._state["away"][-1]["what"]
    assert not se.is_strata(b.engine_path()) and b.strata_first()[0] is False


# ---------------------------------------------------------------- 12-07：重开以后“她试过的设置”是空的
def test_tried_settings_are_found_again_after_a_restart_even_if_the_engine_file_changed(env):
    """他截图：Qwen3.8-27B IQ3_S 开起来，“她试过的设置”空白、写“还没测过”（顶栏却有 15.1）。记录在，只是键里
    引擎文件的时间 / 路径写法对不上就找不到——那样还会每次都重新试。"""
    b, h, _ = make(env, speed=long_or_short())
    b.tick()
    h["idle"] = True
    b.tick()
    assert b.tuned() and b.info()["results"]
    old_key = b.tune_key()
    exe = b.engine_path()
    t = exe.stat().st_mtime + 3600
    os.utime(exe, (t, t))                                              # 引擎文件时间变了（被重新解压 / 杀毒软件碰过）
    b2, h2, popen = make(env, speed=long_or_short())
    b2.tick()
    assert b2.status == lb.READY and b2.tune_key() == old_key
    info = b2.info()
    assert info["results"] and info["tuned"] and b2.tuned()             # 不用再试一轮
    h2["idle"] = True
    n = len(popen.calls)
    b2.tick()
    assert len(popen.calls) == n                                        # 他不在也没有重新试
    assert b2.snapshot()[0]["engines"]["tune_now"]["found"] and not b2.snapshot()[0]["engines"]["tune_now"]["exact"]
    # 路径写法不一样（Windows 不分大小写、\ 和 /）也算同一个文件
    assert lb._same_path("C:\\LocModel\\models\\Qwen.gguf", "c:/locmodel/models/qwen.gguf")
    assert not lb._same_path("C:\\a\\x.gguf", "C:\\a\\y.gguf")


def test_page_numbers_match_the_top_bar_when_no_tried_settings_exist(env):
    b, h, _ = make(env)
    b.tick()
    path = b.model["path"]
    b._state.setdefault("live", {})[b._live_key(path)] = {"write": 15.1, "read": 290.0}
    b._state["tune"] = {}
    info = b.info()
    assert not info["results"] and info["speed_now"]["write"] == 15.1 and info["speed_src"] == "live"
    assert b.now()["write"] == 15.1


def test_a_half_finished_engine_try_is_forgotten_when_she_restarts(env):
    alt = two_engines(env)
    b, h, _ = make(env)
    b.tick()
    b._state["engine_try"] = {"path": b.model["path"], "engine": str(alt)}   # 试到一半远黛被关掉（更新）
    b._save_state()
    b2, _, popen = make(env)
    b2.tick()
    assert "engine_try" not in b2._state and lb.engine_kind(b2.engine_path()) == ""
    assert "b12900-rocm" not in popen.calls[-1][0]


# ---------------------------------------------------------------- 能力考试（12-06 他：判断强弱可能不靠谱）+ 引擎先快筛
from yuandai import brain_exam  # noqa: E402

RIGHT = {"discount": "162", "ages": "14 岁", "liars": "B", "py_sum": "35", "py_slice": "adn", "weekday": "星期四",
         "remind": '{"time": "15:00", "task": "开会"}', "tool": '{"tool": "get_weather", "args": {"city": "杭州", "days": 3}}',
         "stock": "15", "memory_cat": "芝麻", "memory_trip": "杭州", "letters": "3", "speed": "20", "nearly": "没摔倒",
         "fruits": "香蕉、橙子、葡萄", "multiples": "53", "bug": "第 2 行", "dice": "1/6"}


def test_the_exam_is_graded_by_the_program_and_a_broken_engine_is_not_a_score():
    assert set(RIGHT) == {q for q, *_ in brain_exam.ITEMS}
    full = brain_exam.grade(RIGHT)
    assert full["right"] == full["n"] == len(brain_exam.ITEMS) and full["valid"]
    half = brain_exam.grade({**RIGHT, "liars": "A", "letters": "2", "tool": '{"tool": "weather"}', "fruits": "苹果、梨、桃"})
    assert half["right"] == full["n"] - 4 and set(half["wrong"]) == {"liars", "letters", "tool", "fruits"}
    assert brain_exam.grade({**RIGHT, "py_sum": "<think>想一想 1+9+25</think>35"})["right"] == full["n"]   # 想的部分不算
    broken = brain_exam.grade({q: "好" for q in RIGHT})
    assert broken["right"] == 0 and not broken["valid"]                  # 一道都不对：引擎坏了，不算成绩
    a, b = brain_exam.fit([(1.4, 0.3), (3.3, 0.7)])
    assert 0.04 <= b <= 0.4 and abs(a + b * 3.3 - 0.7) < 0.05
    a1, b1 = brain_exam.fit([(3.3, 0.7)])
    assert b1 == brain_exam.SLOPE and abs(a1 + b1 * 3.3 - 0.7) < 1e-9
    asked = []
    assert brain_exam.run(lambda q, n: asked.append(q) or "", stop=lambda: len(asked) >= 3) is None   # 他回来了：停，下次再考


def test_exam_scores_decide_between_different_models_before_parameter_counts(tmp_path):
    """27B 稠密按参数算更强；实际考下来 35B-A3B 对得多得多：按考的。没考过的按考过的那几个“参数 → 分数”估。"""
    dense = sized(tmp_path / "Qwen3.8-27B-IQ4_XS.gguf", 14.5, experts=0, name="Qwen3.8 27B")
    moe = sized(tmp_path / "Qwen3.6-35B-A3B-Q4_K_M.gguf", 19.7, experts=128, name="Qwen3.6 35B A3B")
    small = sized(tmp_path / "Qwen3-14B-Q4_K_M.gguf", 8.4, experts=0, name="Qwen3 14B")
    found = [{"path": str(p), "name": p.name} for p in (dense, moe, small)]
    hw = {"vram_gb": 15.9, "ram_gb": 31.9, "vram_free_gb": 13.0, "ram_free_gb": 12.0}
    m = {str(dense): {"write": 12.0, "read": 200.0, "turn": 90.0}, str(moe): {"write": 22.0, "read": 300.0, "turn": 40.0},
         str(small): {"write": 30.0, "read": 500.0, "turn": 20.0}}
    rank = lambda ex: lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE, exam=ex)  # noqa: E731
    best = lambda rows: next(r for r in rows if r["verdict"] == "best")  # noqa: E731
    assert best(rank(None))["name"] == dense.name                        # 只按参数：27B
    exams = {str(dense): {"valid": True, "score": 8 / 18, "right": 8, "n": 18},
             str(moe): {"valid": True, "score": 15 / 18, "right": 15, "n": 18}}
    rows = rank(exams.get)
    top = best(rows)
    assert top["name"] == moe.name and "考题对了 15/18" in top["why"]
    d = next(r for r in rows if r["name"] == dense.name)
    assert d["why"] == "备选：考题对了 8/18，她用的那个对了 15/18"
    s = next(r for r in rows if r["name"] == small.name)
    assert s["skill_src"] == "est" and s["skill"] < top["skill"]
    # 差一道（误差）：分不出高下，按参数和量化比
    exams[str(dense)] = {"valid": True, "score": 14 / 18, "right": 14, "n": 18}
    rows = rank(exams.get)
    assert best(rows)["name"] == dense.name
    assert "分不出高下" in next(r for r in rows if r["name"] == moe.name)["why"]
    # 只有一个考过：另一个说清楚是估的（一道题都没比过的不说“弱一点”说得那么肯定）
    rows = rank({str(moe): exams[str(moe)]}.get)
    assert best(rows)["name"] == dense.name                              # 照参数估的分和 35B 分不出：按参数
    assert "她用的那个还没考过" in next(r for r in rows if r["name"] == moe.name)["why"]
    rows = rank({str(dense): exams[str(dense)]}.get)
    assert "还没考过，按参数估计弱一点" in next(r for r in rows if r["name"] == moe.name)["why"]


def test_quants_of_the_same_model_are_not_reordered_by_exam_noise(tmp_path):
    """同一个模型的 IQ3_S 碰巧多对一道：还是压得少的 Q4_K_M 强（他 12-06：不能当成差不多、挑压得狠的）。"""
    a = sized(tmp_path / "Qwen3.8-27B-IQ3_S.gguf", 13.0, experts=0, name="Qwen3.8 27B")
    b = sized(tmp_path / "Qwen3.8-27B-Q4_K_M.gguf", 16.5, experts=0, name="Qwen3.8 27B")
    found = [{"path": str(a), "name": a.name}, {"path": str(b), "name": b.name}]
    hw = {"vram_gb": 15.9, "ram_gb": 31.9, "vram_free_gb": 13.0, "ram_free_gb": 12.0}
    m = {str(a): {"write": 20.7, "read": 200.0, "turn": 100.0}, str(b): {"write": 15.4, "read": 190.0, "turn": 190.0}}
    ex = {str(a): {"valid": True, "score": 13 / 18, "right": 13, "n": 18}, str(b): {"valid": True, "score": 11 / 18, "right": 11, "n": 18}}
    rows = lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE, exam=ex.get)
    best = next(r for r in rows if r["verdict"] == "best")
    assert best["name"] == b.name and best["skill"] > next(r for r in rows if r is not best)["skill"]
    rows = lb.rank_models(found, hw, measured=lambda p: m.get(p), usable=lb.USABLE, exam={str(a): ex[str(a)]}.get)
    other = next(r for r in rows if r["name"] == a.name)
    assert next(r for r in rows if r["verdict"] == "best")["name"] == b.name and other["skill_src"] == "exam"
    assert next(r for r in rows if r["name"] == b.name)["skill_src"] == "sibling"


def exam_transport(b, right_for):
    """在假的引擎外面包一层：考题按 right_for(正在跑的模型文件名) 答对前几道，别的交给原来的。"""
    inner = b.transport
    items = {q: qid for qid, q, *_ in brain_exam.ITEMS}

    def handler(req):
        if req.url.path.endswith("/chat/completions"):
            body = json.loads(req.content or b"{}")
            q = str((body.get("messages") or [{}])[-1].get("content") or "")
            if q in items:
                args = b._fake["args"]
                model = Path(args[args.index("-m") + 1]).name if "-m" in args else ""
                k = right_for(model)
                ids = [qid for qid, *_ in brain_exam.ITEMS]
                a = RIGHT[items[q]] if ids.index(items[q]) < k else "不知道"
                return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": a}}],
                                                 "usage": {"completion_tokens": 4},
                                                 "timings": {"prompt_per_second": 300.0, "predicted_per_second": 20.0}})
        return inner.handle_request(req)
    b.transport = httpx.MockTransport(handler)


def test_she_takes_the_exam_when_idle_and_remembers_it(env):
    b, h, popen = make(env, prefer="ability")
    exam_transport(b, lambda name: 12)
    b.tick()
    h["idle"] = True
    b.tick()                                                             # 先试设置
    assert b.tuned() and b.exam_due()
    n = len(popen.calls)
    b.tick()                                                             # 再考一套题（不用重开）
    rec = b.exam_of(b.model["path"])
    assert rec and rec["right"] == 12 and len(popen.calls) == n and not b.exam_due()
    assert "对了 12/18" in b._state["away"][-1]["what"]
    mine = next(m for m in b.info()["models"] if m["using"])
    assert mine["exam"]["right"] == 12 and mine["skill_src"] == "exam"
    b2, _, _ = make(env, prefer="ability")                               # 重开以后还记得，不再考
    b2.tick()
    assert b2.exam_of(b2.model["path"])["right"] == 12 and not b2.exam_due()


def test_an_unexamined_model_that_may_be_smarter_is_opened_and_examined(env):
    """Qwen4 这类以前只按参数说“弱一点”、从没实际比过的：他不在时换过去考一下，考得好就留下。"""
    other = write_gguf(env["tmp"] / "models" / "Qwen3.6-35B-A3B-Abliterated-Q4_K_M.gguf", mtp=True)
    b, h, popen = make(env, prefer="ability", gguf="")
    exam_transport(b, lambda name: 16 if "Abliterated" in name else 9)
    b.tick()
    first = b.model["path"]
    h["idle"] = True
    for _ in range(8):
        b.tick()
        if b.exam_of(str(other)) and b.exam_of(first):
            break
    assert b.exam_of(first) and b.exam_of(str(other))
    assert b.exam_of(str(other))["right"] == 16
    assert str(b.model["path"]) == str(other) or b._state.get("model") == str(other)


def several_engines(env):
    out = {}
    for build, kind in (("b12800", ""), ("b12700", ""), ("b12900", "rocm")):
        d = env["tmp"] / "data" / "brain" / "engine" / (f"{build}-{kind}" if kind else build)
        d.mkdir(parents=True)
        (d / lb.exe_name()).write_text("x", encoding="utf-8")
        out[build] = d / lb.exe_name()
    return out


def test_engines_are_screened_quickly_and_only_the_close_ones_are_measured_in_full(env):
    """12-06 他：一种一种、一版一版试太慢。四个引擎各快测一次（同一种设置），慢 15% 以上的不再细测。"""
    eng = several_engines(env)
    speeds = {"b12833": 14.0, "b12800": 20.0, "b12700": 9.0, "b12900-rocm": 22.0}

    def speed(args, body):
        tg = next((v for k, v in speeds.items() if f"{os.sep}{k}{os.sep}" in args[0]), 10.0)
        return 300.0, tg
    b, h, popen = make(env, speed=speed)
    b.tick()
    path = b.model["path"]
    assert len(b.engine_candidates(path)) == 4 and len(b.engine_screen_target()) == 4
    h["idle"] = True
    b.tick()                                                             # 快筛：四个各开一次
    assert b.engine_screen_target() == []
    trials = b._state["engine_trials"]
    assert trials[f"{path}|{eng['b12700']}"]["screened_out"]
    assert str(b.engine_path()) == str(eng["b12900"])                    # 现在的比最快的慢 15% 以上：先换成快的
    away = b._state["away"][-1]["what"]
    assert "b12900 ROCm 最快" in away and "不再细测" in away and "先换成它" in away
    assert b.status == lb.READY and "b12900-rocm" in popen.calls[-1][0]
    left = []
    for _ in range(10):
        e = b.engine_trial_target()
        if e is None:
            break
        left.append(lb.engine_label(e))
        b.engine_trial(e)
    assert "b12700" not in " ".join(left)                                # 筛掉的不细测
    assert left and all("b12800" in x for x in left)                    # 只细测和最快的差不多的（b12800）


def test_the_page_shows_what_she_still_has_to_try_and_how_long(env):
    several_engines(env)
    b, h, _ = make(env)
    b.tick()
    plan = b.info()["plan"]
    assert plan and plan["min"] > 0 and any("快筛" in s["what"] for s in plan["steps"])
    assert any("设置" in s["what"] for s in plan["steps"])


# ---------------------------------------------------------------- LoRA 补丁（12-06 他：想要无审查的 Flash-Next）
def write_lora(path: Path, arch="qwen35moe"):
    """假的 LoRA 补丁：文件头 general.type=adapter、adapter.type=lora，名字故意不带 lora（认文件头，不认名字）。"""
    kv = [("general.architecture", 8, _s(arch)), ("general.type", 8, _s("adapter")), ("adapter.type", 8, _s("lora"))]
    out = b"GGUF" + struct.pack("<IQQ", 3, 0, len(kv))
    for key, t, val in kv:
        out += _s(key) + struct.pack("<I", t) + val
    path.write_bytes(out)
    return path


def test_a_lora_patch_beside_the_model_is_found_by_its_header(env):
    model = env["model"]
    assert lb.sidecars(model)["lora"] == ""
    write_lora(model.parent / "Qwen3.8-Flash-Next-abliterated-edit.gguf", arch="llama")      # 别的架构的：不带
    assert lb.sidecars(model)["lora"] == ""
    p = write_lora(model.parent / "refusal-edit.gguf")
    assert lb.sidecars(model)["lora"] == str(p)
    assert lb.sidecars(model)["mmproj"].endswith("mmproj-F16.gguf")                        # 看图文件照旧
    assert all(Path(f["path"]).name != p.name for f in lb.scan_ggufs([model.parent]))       # 补丁不当成模型列出来


def test_the_engine_starts_with_the_lora_and_drops_it_if_it_does_not_load(env):
    p = write_lora(env["model"].parent / "abliteration-lora.gguf")
    b, h, popen = make(env)
    b.tick()
    assert b.status == lb.READY and "--lora" in popen.calls[-1] and str(p) in popen.calls[-1]
    assert b.info()["lora"] == "abliteration-lora.gguf"
    b.stop()

    def fail(cmd):                                       # 引擎带不上这个补丁：不该把模型判成坏的，不带它再开
        return "llama_adapter_lora_init: failed to apply lora adapter\n" if "--lora" in cmd else ""
    b2, h2, popen2 = make(env, popen=Popen(fail))
    b2.tick()
    assert b2.status == lb.READY and "--lora" not in popen2.calls[-1]
    assert str(env["model"]) == b2.model["path"]
    info = b2.info()
    assert info["lora"] == "" and info["lora_bad"]["lora"] == "abliteration-lora.gguf"
    assert "补丁" in b2._state["away"][-1]["what"] and "带不上" in b2._state["away"][-1]["what"]
    b2.stop()
    b3, _h3, popen3 = make(env)                          # 记下来了：重开不再带它试
    b3.tick()
    assert b3.status == lb.READY and "--lora" not in popen3.calls[-1]


# ---------------------------------------------------------------- 12-07 他：“没有选对啊”（0.23.13 的模型页）
def _real_result(write: float, turn: float) -> dict:
    return {"profile": {}, "write": write, "read": 300.0, "turn": turn, "depth": 30000, "real": lb.BENCH_V, "at": time.time()}


def test_a_speed_measured_on_an_older_engine_is_not_lost_when_a_newer_one_arrives(env):
    """Qwen4-35B Q4_K_M 在 b13030 上按聊天的长度实测每秒 22.7；后来下了 b13034 / b13035，没指定引擎的模型默认用最新版，
    页面就写成了“估计每秒写 7.8，不到 10”。实测过的引擎上的成绩要留着、用那个引擎。"""
    b, h, _ = make(env, prefer="ability")
    b._scan()
    path = str(env["model"])
    old = b.engine_path(path)
    newer = env["tmp"] / "data" / "brain" / "engine" / "b13035"
    newer.mkdir(parents=True)
    (newer / lb.exe_name()).write_text("x", encoding="utf-8")
    assert str(b.engine_path(path)) == str(newer / lb.exe_name())       # 没测过：用最新版
    b._state.setdefault("tune", {})[f"{path}|{lb._size(path)}|{old}|{lb._mtime(old)}"] = {
        "results": [_real_result(22.7, 30.0)], "done": time.time()}
    assert str(b.engine_path(path)) == str(old)                          # 测过：用测过的那个
    assert b.measured(path)["write"] == 22.7
    row = next(r for r in lb.rank_models(b.found, b.hw_now(), measured=b.measured, usable=lb.USABLE)
               if r["path"] == path)
    assert row.get("measured") and row["speed"] == 22.7


def test_results_from_an_engine_that_could_not_open_the_model_do_not_count(env):
    """Flash-Next 在 b13030 上开不起来，那里却记了“最快每秒 25.2、一句 12 秒”——其实是换上来的别的模型的成绩。"""
    b, h, _ = make(env, prefer="ability")
    b._scan()
    path = str(env["model"])
    eng = b.engine_path(path)
    b._state.setdefault("tune", {})[f"{path}|{lb._size(path)}|{eng}|{lb._mtime(eng)}"] = {
        "results": [_real_result(25.2, 12.2)], "done": time.time()}
    assert b.measured(path, raw=True)["write"] == 25.2
    b._state.setdefault("engine_trials", {})[f"{path}|{eng}"] = {"v": lb.BENCH_V, "done": True, "failed": True}
    assert b.measured(path, raw=True) is None and b._measured_engine(path) is None


def test_a_model_with_quick_screens_but_no_measurement_opens_on_the_fastest_screened(env):
    """12-07 他：27B 快筛过（b13030 最快），却没有 engine_for、也没实测——新版本一来就落到最新版。
    没实测时按快筛的选（同一个模型、同一种设置，快测在引擎之间比是准的）；引擎换过版本的旧成绩不认。"""
    eng = several_engines(env)
    b, h, _ = make(env)
    b._scan()
    path = str(env["model"])
    newest = env["engine"] / lb.exe_name()
    assert str(b.engine_path(path)) == str(newest)                     # 一个数都没有时：最新的 b12833
    screens = b._state.setdefault("engine_screen", {})
    for e, turn in ((newest, 14.0), (eng["b12800"], 8.0), (eng["b12700"], 30.0), (eng["b12900"], 40.0)):
        screens[f"{path}|{e}"] = {"v": lb.SCREEN_V, "mtime": lb._mtime(e), "at": time.time(), "turn": turn}
    assert str(b.engine_path(path)) == str(eng["b12800"])              # 快筛 b12800 最快：按证据选，不按最新版
    for k in list(screens):                                            # 四个成绩都是旧版本的：一律不认，回到最新版
        screens[k] = dict(screens[k], mtime=1.0)
    assert str(b.engine_path(path)) == str(newest)


def test_a_model_never_measured_opens_on_the_engine_that_won_on_other_models(env):
    """没测过的模型（从没当过“现在这个”的）以前默认最新版。12-07 云端：b13030 在 14B / 27B 上都最快、
    b13034 / b13035 都输着，可没 engine_for 的模型全默认落到最新版——现在用这台电脑上别的模型比出来最快的。"""
    eng = several_engines(env)
    b, h, _ = make(env)
    b._scan()
    screens = b._state.setdefault("engine_screen", {})
    other = str(env["tmp"] / "models" / "Other-Model.gguf")
    for e, turn in ((env["engine"] / lb.exe_name(), 12.0), (eng["b12800"], 8.0), (eng["b12700"], 30.0),
                    (eng["b12900"], 40.0)):                          # 四个候选都筛过：这一轮才算完整
        screens[f"{other}|{e}"] = {"v": lb.SCREEN_V, "mtime": lb._mtime(e), "at": time.time(), "turn": turn}
    assert str(b.engine_path(other)) == str(eng["b12800"])             # 那个模型自己：快筛最快的
    assert str(b.engine_path(str(env["model"]))) == str(eng["b12800"])  # 没测过的：别的模型比出来 b12800 最快
    # 只有一个引擎有数的模型（别的引擎都没跑过/没跑通）：比不出来，不算证据——
    # b12700 在这里孤零零一个 3.0（全场最快），若被误算进分数它会反超 b12800
    lone = str(env["tmp"] / "models" / "Lone-Model.gguf")
    screens[f"{lone}|{eng['b12700']}"] = {"v": lb.SCREEN_V, "mtime": lb._mtime(eng["b12700"]), "at": time.time(), "turn": 3.0}
    assert str(b.engine_path(str(env["model"]))) == str(eng["b12800"])


def test_tuning_stops_counting_when_the_model_was_swapped_mid_way(env):
    b, h, _ = make(env)
    b.tick()
    path = str(b.model["path"])
    b._tuning_for = (path, str(b.engine_path()))
    assert b._still_tuning()
    b.model = {**b.model, "path": str(env["tmp"] / "models" / "other.gguf")}
    assert not b._still_tuning() and "这一轮不算" in b.note


def test_an_engine_that_does_not_know_the_mtp_head_does_not_make_the_model_bad(env):
    """新版引擎不认 Flash-Next 的 MTP 头（qwen4exp-mtp）：关掉 MTP 再开，不记成模型坏了；以前记下的也不再显示。"""
    kind, why = lb.load_error("llama_model_load: error loading model architecture: unknown model architecture: 'qwen4exp-mtp'")
    assert kind == "" and "MTP" in why
    assert lb.load_error(ARCH_LOG)[0] == "arch"
    b, h, _ = make(env)
    b._scan()
    path = str(env["model"])
    b._state.setdefault("bad", {})[path] = {"kind": "arch", "why": "现在的引擎不认这种模型（qwen4exp-mtp），要更新的引擎",
                                            "size": lb._size(path), "engine": str(b.engine_path(path)),
                                            "engine_mtime": lb._mtime(b.engine_path(path)), "at": time.time()}
    assert b.why_bad({"path": path}) == ""


def _flash_12g32g(root: Path) -> Path:
    # 很稀疏的大 MoE：一百多 B、每个字只用约 3B，62.9 GB（显存 + 空着的内存放不下，要从硬盘读一部分专家）
    return real_gguf(root / "Qwen3.8-Flash-Next-12G32G-L448-00001-of-00003.gguf", 62.9, arch="qwen4exp",
                     experts=512, used=10, name="Qwen3.8 Flash Next")


def test_a_very_sparse_moe_that_spills_to_disk_is_measured_not_written_off(tmp_path):
    """12G32G 估出来每秒 2.4，写着“现在用不了”，连“就用这个”都没有；发布的人在更小的电脑上实测每秒 26–32。
    这种估不准：列为“还没实测”、能用，让她实测一次。"""
    big = _flash_12g32g(tmp_path / "models")
    hw = {"vram_gb": 15.9, "ram_gb": 31.8, "ram_free_gb": 20.7}
    a = lb.assess({"path": str(big), **lb.read_gguf(big)}, hw)
    assert a["sparse"] and a["disk"] and a["speed"] < lb.TOO_SLOW
    row = lb.rank_models([{"path": str(big), "name": big.name}], hw, usable=lb.USABLE)[0]
    assert row["verdict"] in ("best", "ok") and row.get("unsure") and "实测" in row["why"]
    dense = real_gguf(tmp_path / "models" / "Huge-Dense-Q4_K.gguf", 62.9, experts=0, layers=200, hidden=8192, ffn=20000)
    row = lb.rank_models([{"path": str(dense), "name": dense.name}], hw, usable=lb.USABLE)[0]
    assert row["verdict"] == "no"                                        # 稠密的照旧：每个字都要读硬盘上那部分


def test_she_tries_the_sparse_moe_when_it_is_stronger_than_the_current_one(env):
    big = _flash_12g32g(env["tmp"] / "models")
    dense = sized(env["tmp"] / "models" / "Qwen3.8-27B-IQ3_S-3.23bpw.gguf", 10.3, experts=0, name="Qwen3.8 27B")
    b, h, _ = make(env, prefer="ability", hw={"gpu": "RX 9060 XT", "vram_gb": 15.9, "ram_gb": 31.8})
    b.ram_free_fn = lambda: 20.7
    b.tick()
    assert str(b.model["path"]) == str(dense)                            # 先用估得到能用速度的
    cand = b.trial_target()
    assert cand is not None and str(cand["path"]) == str(big)


def test_the_same_file_copied_to_several_folders_is_listed_once(env):
    """12-07 他截图：Qwen3-4B-Instruct 列了三遍。"""
    for d in ("a", "b", "c"):
        sized(env["tmp"] / "models" / d / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", 2.3, experts=0, name="Qwen3 4B")
    b, h, _ = make(env)
    b._scan_now()
    assert sum(1 for f in b.found if f["name"] == "Qwen3-4B-Instruct-2507-Q4_K_M.gguf") == 1


def test_strata_saying_it_cannot_read_the_expert_quants_is_remembered(env):
    """12-07 他：Strata 开 12G32G 报“layer 0's experts are IQ1_S/IQ4_NL (gg…”。记下这几种量化，同样的模型不再用 Strata 白试；
    llama.cpp 照旧会实测它（很稀疏的 MoE，见 test_she_tries_the_sparse_moe…）。"""
    big = real_gguf(env["tmp"] / "models" / "Qwen3.8-Flash-Next-12G32G-L448-00001-of-00003.gguf", 62.9, arch="qwen4exp",
                    experts=512, used=10, qtype=20, name="Qwen3.8 Flash Next")
    assert lb.read_gguf(big)["expert_quants"] == ["IQ4_NL"]
    b, h, _ = make(env)
    b._scan()
    assert b.strata_can(str(big))
    b._strata_learn("The engine stopped while it was loading the model (exit code 1): strata generate: "
                    "layer 0's experts are IQ1_S/IQ4_NL (ggml types 19/20), which this engine cannot run")
    assert b._state["strata"]["bad_quants"] == ["IQ1_S", "IQ4_NL"]
    assert not b.strata_can(str(big)) and b.strata_can(str(env["model"]))
    b._strata_learn("These files cannot be used as they are (this is not a model size Strata knows).")
    assert b._state["strata"]["bad_quants"] == ["IQ1_S", "IQ4_NL"]


def test_a_sparse_moe_too_slow_by_default_is_tried_with_its_experts_in_ram(env, monkeypatch):
    """12-07 他：Strata 开不了 12G32G。按发布者的办法（-ngl 99 --n-cpu-moe 41，12 GB 显卡）在 llama.cpp 上试：
    默认（--fit）开每秒不到 10，就把“前 N 层专家放内存、其余放显卡”的几种开法都试一遍，够快就换过去。"""
    import sys as _sys
    monkeypatch.setattr(_sys.modules[__name__], "HELP", HELP + " --n-cpu-moe N")
    big = _flash_12g32g(env["tmp"] / "models")
    dense = sized(env["tmp"] / "models" / "Qwen3.8-27B-IQ3_S-3.23bpw.gguf", 10.3, experts=0, name="Qwen3.8 27B")
    speed = lambda args, body: ((250.0, 26.0) if "--n-cpu-moe" in args else (60.0, 3.0)) if str(big) in args \
        else (300.0, 15.0)   # noqa: E731
    b, h, popen = make(env, speed=speed, prefer="ability", hw={"gpu": "RX 9060 XT", "vram_gb": 15.9, "ram_gb": 31.8})
    b.ram_free_fn = lambda: 20.7
    b.tick()
    assert str(b.model["path"]) == str(dense)
    h["idle"] = True
    cand = b.trial_target()
    assert str(cand["path"]) == str(big)
    assert b.try_model(cand) is True
    assert str(b.model["path"]) == str(big) and b.measured(str(big), raw=True)["write"] == 26.0
    args = popen.calls[-1][0] if isinstance(popen.calls[-1][0], list) else popen.calls[-1]
    flat = " ".join(map(str, args))
    assert "--n-cpu-moe" in flat and "--fit off" in flat and "-ngl 999" in flat
    plan = b.cpu_moe_plan()
    assert len(plan) == 2 and 30 <= plan[0] < plan[1] <= 48                # 16 GB 显卡：比发布者 12 GB 的 41 层少一点
    away = " ".join(e["what"] for e in b._state["away"])
    assert "--n-cpu-moe" in away and "换成它了" in away


def test_models_that_fit_the_card_get_no_expert_offload_settings(env, monkeypatch):
    import sys as _sys
    monkeypatch.setattr(_sys.modules[__name__], "HELP", HELP + " --n-cpu-moe N")
    b, h, _ = make(env)
    b.tick()
    assert b.cpu_moe_plan() == [] and not any(p.cpu_moe for p in b.tune_candidates(b.profile))


# ---------------------------------------------------------------- 12-07：Strata 格式的模型包（SC117 的 Qwen4 去审查版 Balanced）
BALANCED = "Qwen4-35B-A3B-Balanced-abliterated.strata"


def write_pack(folder: Path, ple=True, tokenizer=True, mtp=True, vision=False, main=BALANCED) -> Path:
    """一套假的 Strata 包（稀疏文件，大小和真的一样）：主文件开头是 STRATA 的文件头，PLE 表、草稿层在旁边，词表在 tokenizer/ 里。"""
    p = write_sparse_bytes(folder / main, lb.STRATA_MAGIC + b"\0" * 56, lb.KNOWN_FILES[BALANCED][0])
    if ple:
        write_sparse_bytes(folder / "Qwen4-35B-A3B-PLE-Q4.gguf", b"GGUF", lb.KNOWN_FILES["Qwen4-35B-A3B-PLE-Q4.gguf"][0])
    if mtp:
        write_sparse_bytes(folder / "Qwen4-35B-A3B-MTP.strata", lb.STRATA_MAGIC, lb.KNOWN_FILES["Qwen4-35B-A3B-MTP.strata"][0])
    if vision:
        write_sparse_bytes(folder / "Qwen4-35B-A3B-Vision.strata", lb.STRATA_MAGIC, 893190144)
    if tokenizer:
        (folder / "tokenizer").mkdir(parents=True, exist_ok=True)
        (folder / "tokenizer" / "tokenizer.json").write_text("{}", encoding="utf-8")
    return p


def use_the_other_one(b, env):
    b.stop()
    b.model = {k: v for k, v in next(f for f in b.found if f["path"] == str(env["model"])).items() if k not in ("verdict", "why")}
    b.start(wait=True)
    assert b.status == lb.READY and not se.is_strata(b.engine_path())


def test_read_strata_knows_the_qwen4_pack_and_what_it_needs_beside_it(tmp_path):
    p = write_pack(tmp_path / "pack", ple=False, tokenizer=False)
    info = lb.read_gguf(p)                                             # 别的地方照样用 read_gguf
    assert info["arch"] == "qwen4exp" and info["strata_pack"] and info["bpw"] == 4.85 and info["experts"] == 256
    assert info["needs"] == ["PLE 表（Qwen4-35B-A3B-PLE-Q4.gguf）", "词表（tokenizer/tokenizer.json）"]
    write_pack(tmp_path / "pack")
    info = lb.read_gguf(p)
    assert "needs" not in info and info["mtp"] is True and info["ram_extra_gb"] == 10.7
    a = lb.assess({"path": str(p), "name": p.name, "gb": info["gb"], **info}, {"vram_gb": 15.9, "ram_gb": 31.8})
    assert a["total"] == 35 and a["active"] == 3 and a["bpw"] == 4.8 and a["fits"] and not a["not_chat"] and a["disk"] == 0
    # 一直占着内存的 PLE 表（约 11.5 GB）也算进去：内存放不下的那部分专家要从硬盘读，估的速度跟着慢
    tight = lb.assess({"path": str(p), "name": p.name, "gb": info["gb"], **info}, {"vram_gb": 8, "ram_gb": 30})
    loose = lb.assess({"path": str(p), "name": p.name, "gb": info["gb"], **{**info, "ram_extra_gb": 0}}, {"vram_gb": 8, "ram_gb": 30})
    assert loose["disk"] == 0 and tight["disk"] > 2 and tight["speed"] < loose["speed"]
    (tmp_path / "half.strata").write_bytes(b"\0" * 64)
    assert "error" in lb.read_gguf(tmp_path / "half.strata")


def test_scan_lists_strata_packs_but_not_their_ple_table_draft_layer_or_vision_file(tmp_path):
    write_pack(tmp_path / "m" / "pack", vision=True)
    names = [f["name"] for f in lb.scan_ggufs([tmp_path / "m"])]
    assert names == [BALANCED]


def test_a_strata_pack_opens_only_with_strata_and_only_with_its_files_beside_it(env):
    pack = write_pack(env["tmp"] / "models" / "pack", ple=False)
    b, h, _ = make(env, popen=StrataPopen())
    b.tick()
    assert b.model["path"] == str(env["model"])                      # 现在这个照旧
    assert b.engine_candidates(str(pack)) == [] and b.engine_path(str(pack)) is None
    assert "缺 PLE 表" in b.why_bad({"path": str(pack)})
    write_pack(env["tmp"] / "models" / "pack")
    assert "要先装 Strata" in b.why_bad({"path": str(pack)})
    cli = fake_strata(env)
    assert b.engine_candidates(str(pack)) == [cli] and b.engine_path(str(pack)) == cli
    assert b.why_bad({"path": str(pack)}) == ""
    rows = {r["name"]: r for r in b.models()}
    assert rows[BALANCED]["verdict"] not in ("bad", "broken", "no")


def test_a_strata_pack_is_measured_on_strata_and_she_goes_back_to_the_current_model(env):
    cli = fake_strata(env)
    pack = write_pack(env["tmp"] / "models" / "pack")
    b, h, popen = make(env, popen=StrataPopen(), speed=strata_faster(fast=(650.0, 45.0)), prefer="ability")
    stub_run(b)
    b.tick()
    # 测试里另一个模型是个假的小文件：包比它强得多，直接用 Strata 开起来用它
    assert b.model["path"] == str(pack) and b.status == lb.READY and se.is_strata(b.engine_path())
    assert popen.calls[-1][popen.calls[-1].index("--model-path") + 1] == str(pack)
    use_the_other_one(b, env)
    here = b.model["path"]
    h["idle"] = True
    cand = b.strata_trial_target()
    assert cand is not None and cand["path"] == str(pack)
    b.strata_trial(cand)
    launches = [c for c in popen.calls if se.is_strata(c[0]) and "--model-path" in c]
    assert launches and all(c[c.index("--model-path") + 1] == str(pack) for c in launches)
    assert "--family" not in launches[0]                              # Strata 按文件里的说明认出是 Qwen4（--family 只在一种大小有几家时用）
    assert {c[c.index("--kv") + 1] for c in launches} == {"int8"}    # 它的 .strata 只用 16 位缓存：8 位 / 4 位不各试一轮
    assert b.measured(str(pack))["write"] == 45.0
    assert b.model["path"] == here and b.status == lb.READY
    assert b._state["engine_for"][str(pack)]["engine"] == str(cli)


def test_a_strata_pack_that_will_not_open_is_remembered_and_she_keeps_the_current_model(env):
    fake_strata(env)
    pack = write_pack(env["tmp"] / "models" / "pack")
    b, h, popen = make(env, popen=StrataPopen(fail="the strata-q4-lite engine is not in this package"), prefer="ability")
    stub_run(b)
    b.tick()
    here = b.model["path"]
    assert here == str(env["model"]) and b.status == lb.READY        # 包开不起来：记下，换回能用的
    assert "not in this package" in b.why_bad({"path": str(pack)})
    b._state["bad"].pop(str(pack))
    b._state.pop("away", None)
    h["idle"] = True
    assert b.strata_trial(b.strata_trial_target()) is False
    assert b.model["path"] == here and b.status == lb.READY and not se.is_strata(b.engine_path())
    assert "not in this package" in b.why_bad({"path": str(pack)})    # 记下原因：Strata 换了版本才再试
    assert b.strata_trial_target() is None and b.trial_target() is None and b.exam_target() is None
    assert "开不起来" in " ".join(e["what"] for e in b._state["away"])


def test_she_downloads_the_strata_pack_herself_companions_first_then_measures_it(env, monkeypatch):
    fake_strata(env)
    b, h, popen = make(env, popen=StrataPopen(), prefer="ability")
    stub_run(b)
    b.tick()
    got = []

    def download(sources, target, size=0, sha256="", progress=None, transport=None, name=""):
        got.append((Path(target).relative_to(env["tmp"] / "data" / "brain" / "models"), size, sha256, [s.url for s in sources]))
        if Path(target).name == BALANCED:
            write_pack(Path(target).parent, ple=False, tokenizer=False, mtp=False)
        elif Path(target).suffix in (".json", ".jinja"):
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_text("{}", encoding="utf-8")
        else:
            write_sparse_bytes(Path(target), lb.STRATA_MAGIC, size)
        return "HF 国内镜像"
    monkeypatch.setattr(lb.netmod, "download", download)
    import shutil
    monkeypatch.setattr(shutil, "disk_usage", lambda p: type("U", (), {"free": 500 << 30})())
    pack = b.strata_pack_target()
    assert pack is not None and pack["id"] == "qwen4-35b-a3b-abliterated-balanced"
    b._plan_cache = None
    assert any("下 Qwen4 35B-A3B 去审查版" in s["what"] for s in b.search_plan()["steps"])
    b.download_pack(b.job, pack)
    names = [str(g[0]).replace("\\", "/") for g in got]
    assert names[-1] == f"{pack['dir']}/{BALANCED}"                    # 主文件最后下
    assert names[:4] == [f"{pack['dir']}/tokenizer/{n}" for n in ("tokenizer.json", "tokenizer_config.json",
                                                                  "chat_template.jinja", "generation_config.json")]
    assert all(g[1] and len(g[2]) == 64 for g in got)                 # 每个都按大小和 sha256 核对
    assert any("hf-mirror.com/SC117/Qwen4-35B-A3B-abliterated-Strata/resolve/main/" in u for u in got[-1][3])
    assert any(f["name"] == BALANCED for f in b.found)                # 下完马上找到了
    assert b.strata_pack_target() is None and b._state["strata"]["packs"][pack["id"]]["done"]
    assert "下好了 Qwen4 35B-A3B 去审查版" in b._state["away"][-1]["what"]
    assert b.why_bad({"path": str(b._pack_dir(pack) / BALANCED)}) == ""
    assert b.snapshot()[0]["engines"]["strata"]["packs"][pack["id"]]["done"]


def test_the_strata_pack_is_not_downloaded_without_strata_room_or_disk(env, monkeypatch):
    b, h, _ = make(env, popen=StrataPopen())
    b.tick()
    assert b.strata_pack_target() is None                            # 没装 Strata
    fake_strata(env)
    assert b.strata_pack_target() is not None
    small, _h, _ = make(env, hw={"gpu": "RX 9060 XT", "vram_gb": 8, "ram_gb": 16})
    assert small.strata_pack_target() is None                        # 显存 + 内存不够
    import shutil
    monkeypatch.setattr(shutil, "disk_usage", lambda p: type("U", (), {"free": 20 << 30})())
    pack = b.strata_pack_target()
    with pytest.raises(RuntimeError):
        b.download_pack(b.job, pack)
    rec = b._state["strata"]["packs"][pack["id"]]
    assert rec["disk"] and "硬盘空间不够" in rec["error"] and "设置里可以把工作区换到" in b._state["away"][-1]["what"]
    assert b.strata_pack_target() is None                            # 一周后再看
    rec["at"] = time.time() - 8 * 86400
    assert b.strata_pack_target() is not None



# ---------------------------------------------------------------- 12-07：第三种引擎 Magnitude（magnitude_engine.py）
from yuandai import magnitude_engine as me  # noqa: E402


class FakeMag:
    """假的 MagProc：开它的服务（popen 记下 [cli, "serve"]），马上“加载好”；FAIL 不空 = 开不起来。"""
    FAIL = ""
    made: list = []

    def __init__(self, cli, model, port, ctx, mtp, log, popen, runner, env=None, creationflags=0, shards=None, size=0,
                 killer=None, **_kw):
        self.cli, self.model, self.ctx, self.mtp = str(cli), str(model), ctx, mtp
        self.launcher = popen([str(cli), "serve"], stdout=log)
        self.pid = getattr(self.launcher, "pid", None)
        self.start_timeout = 30
        self.why, self.stage = FakeMag.FAIL, ""
        self.returncode = 2 if FakeMag.FAIL else None
        self.ready = self.served = not FakeMag.FAIL
        self.mid = "" if FakeMag.FAIL else "local:flash-iq3_s:0123456789ab"
        self.ctx_used = max(int(ctx or 0), 32768)
        self.mtp_used = bool(mtp)
        self.terminated = False
        FakeMag.made.append(self)

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated, self.ready = True, False
        if self.returncode is None:
            self.returncode = -15

    kill = terminate

    def wait(self, timeout=None):
        return self.returncode


@pytest.fixture
def fake_mag(monkeypatch):
    FakeMag.FAIL, FakeMag.made = "", []
    monkeypatch.setattr(me, "MagProc", FakeMag)
    return FakeMag


def mag_cli(env, version="0.3.20") -> Path:
    root = env["tmp"] / "maghome" / "cli"
    cli = root / version / ("magnitude.exe" if lb.sys.platform.startswith("win") else "magnitude")
    cli.parent.mkdir(parents=True)
    cli.write_text("x", encoding="utf-8")
    (root / "current").write_text(version + "\n", encoding="utf-8")
    return cli


def mag_faster(fast=(400.0, 18.0), slow=(250.0, 4.0)):
    return lambda args, body: fast if me.is_magnitude(args[0]) else slow


def flash_model(env, name="Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00001-of-00002.gguf"):
    return real_gguf(env["tmp"] / "models" / name, 78.1, arch="qwen4exp", layers=48, hidden=4096, experts=512, ffn=1024,
                     qtype=21, name="Qwen3.8 Flash Next")


def test_magnitude_pieces():
    assert lb.engine_kind("C:/Users/a/.magnitude/cli/0.3.20/magnitude.exe") == "magnitude"
    assert lb.engine_label("C:/Users/a/.magnitude/cli/0.3.20/magnitude.exe") == "Magnitude 0.3.20"
    assert lb.engine_knows(Path("x/0.3.20/magnitude"), "qwen4exp") is True
    assert lb.engine_knows(Path("x/0.3.20/magnitude"), "llama") is False
    assert lb.is_alt("x/magnitude") and lb.is_alt("x/strata.cmd") and not lb.is_alt("x/llama-server")
    assert lb._app_name("C:/x/magnitude.exe") == "Magnitude"


def _mag_feed(data: bytes, ver="0.3.20", sha=None):
    import hashlib
    name = f"magnitude-cli-only-{me.platform_key()}.tar.gz"
    url = f"https://github.com/magnitudedev/magnitude/releases/download/%40magnitudedev/cli%40{ver}/{name}"
    rel = [{"tag_name": f"@magnitudedev/cli@{ver}", "assets": [
        {"name": name, "size": len(data), "browser_download_url": url,
         "digest": "sha256:" + (sha or hashlib.sha256(data).hexdigest())}]}]
    _, server = server_transport()

    def handler(req):
        if req.url.host == "api.github.com" and "/repos/magnitudedev/magnitude/releases" in req.url.path:
            return httpx.Response(200, json=rel)
        if req.url.host == "github.com" and req.url.path.endswith("/" + name):
            return httpx.Response(200, content=data, headers={"content-length": str(len(data))})
        if req.url.host in ("github.com", "gh-proxy.com", "ghfast.top", "ghproxy.net", "api.github.com"):
            return httpx.Response(404)
        return server.handle_request(req)
    return httpx.MockTransport(handler)


def _mag_tar() -> bytes:
    import tarfile
    buf = io.BytesIO()
    win = lb.sys.platform.startswith("win")
    names = (["magnitude.exe", "magnitude-service.exe", "magnitude-launcher.exe"] if win else ["magnitude", "magnitude-service"])
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for n in names + ["desktop-host.node", "update-configuration.json", "update-trust.json"]:
            info = tarfile.TarInfo(n)
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))
    return buf.getvalue()


def _mag_run(b, version="0.3.20"):
    calls = []

    def run(cmd, timeout=300):
        calls.append(cmd)
        if cmd[0] == "powershell":
            return 0, "Valid|CN=Magnitude Inc.\n"
        return 0, version + "\n"
    b.mag_run = run
    return calls


def test_magnitude_installs_itself_from_the_github_release_and_tells_him(env):
    """12-07 他同意：她自己从 GitHub 发布装（核对校验和，不用 irm | iex），装在它自己的文件夹，不改 PATH、不开自动更新。"""
    if not me.platform_key():
        pytest.skip("Magnitude 没有这种电脑的版本")
    flash_model(env)
    b, h, _ = make(env, magnitude=True)
    calls = _mag_run(b)
    b.transport = _mag_feed(_mag_tar())
    b.tick()
    assert b.mag_due() and b.mag_cli() is None
    b.install_magnitude(b.job)
    cli = b.mag_cli()
    assert cli is not None and me.version_of(cli) == "0.3.20" and cli.parent.parent == env["tmp"] / "maghome" / "cli"
    assert [c for c in calls if c[0] != "powershell"] == [[str(cli.parent.parent / ".staging-0.3.20" / cli.name), "--version"]]
    assert json.loads((env["tmp"] / "maghome" / "config.json").read_text())["autoDownloadUpdates"] is False
    assert b._state["magnitude"]["version"] == "0.3.20" and not b.mag_due()
    assert "自己装了 Magnitude 0.3.20" in b._state["away"][-1]["what"]
    assert "magnitude" in [lb.engine_kind(e) for e in b.engine_candidates(b.model["path"])]
    flash = next(f["path"] for f in b.found if "Flash" in f["path"])
    assert "magnitude" in [lb.engine_kind(e) for e in b.engine_candidates(flash)]


def test_magnitude_is_not_installed_with_a_wrong_checksum(env):
    if not me.platform_key():
        pytest.skip("Magnitude 没有这种电脑的版本")
    b, h, _ = make(env, magnitude=True)
    _mag_run(b)
    b.transport = _mag_feed(_mag_tar(), sha="0" * 64)
    with pytest.raises(Exception):
        b.install_magnitude(b.job)
    assert b.mag_cli() is None and b._state["magnitude"]["error"]


def test_on_windows_amd_she_waits_for_the_fixed_magnitude_and_checks_daily(env, monkeypatch):
    """0.3.19 在 Windows + AMD 上开不了 Flash-Next / Qwen4（#355 #371，修好的在下一版）：不装，告诉他一次，每天看一次。"""
    if not me.platform_key():
        pytest.skip("Magnitude 没有这种电脑的版本")
    monkeypatch.setattr(me, "amd_windows", lambda gpu: True)
    b, h, _ = make(env, magnitude=True)
    _mag_run(b, "0.3.19")
    b.transport = _mag_feed(_mag_tar(), ver="0.3.19")
    b.tick()
    b.install_magnitude(b.job)
    assert b.mag_cli() is None and b._state["magnitude"]["waiting"]
    assert "等 0.3.20 以后再装" in b._state["away"][-1]["what"]
    n = len(b._state["away"])
    assert not b.mag_due()
    b._state["magnitude"]["checked"] = time.time() - 2 * 86400                # 一天以后再看（不是一周）
    assert b.mag_due()
    b.install_magnitude(b.job)
    assert len(b._state["away"]) == n                                          # 只说一次
    old = mag_cli(env, "0.3.19")                                               # 他自己装了旧的：也不用它
    assert old.is_file() and b.mag_cli() is None


def test_the_big_moe_she_is_on_is_tried_on_magnitude_and_switches_when_faster(env, fake_mag):
    """Flash-Next（78 GB）在 llama.cpp 上每秒 4、Strata 开不了：他一离开就停掉 llama.cpp，用 Magnitude 试，实测快就以后用它。"""
    cli = mag_cli(env)
    flash = flash_model(env)
    b, h, popen = make(env, speed=mag_faster())
    b.tick()
    b.stop()
    b.model = {k: v for k, v in next(f for f in b.found if f["path"] == str(flash)).items() if k not in ("verdict", "why")}
    b.start(wait=True)
    assert b.status == lb.READY and lb.engine_kind(b.engine_path()) == ""
    assert b.mag_first() == (True, cli)
    b._plan_cache = None
    assert any(s["what"].startswith("用 Magnitude 试现在这个模型") for s in b.search_plan()["steps"])
    h["idle"] = True
    for _ in range(4):
        b.tick()
        if b._state.get("engine_for"):
            break
    assert b._state["engine_for"][str(flash)]["engine"] == str(cli) and me.is_magnitude(b.engine_path())
    assert b.status == lb.READY and isinstance(b.proc, FakeMag) and b.proc.model == str(flash)
    assert {m.mtp for m in fake_mag.made} == {True, False}                 # 草稿层开 / 关都试了
    assert all(m.terminated for m in fake_mag.made[:-1])                    # 换设置时卸载上一个
    assert b.placement.get("ctx") == b.proc.ctx_used
    assert b.measured(str(flash))["write"] == 18.0
    assert "以后用引擎 Magnitude 0.3.20" in " ".join(e["what"] for e in b._state["away"])
    assert b.mag_first() == (False, cli)
    snap = b.snapshot()[0]["engines"]
    assert snap["magnitude"]["ready"] is True and snap["magnitude"]["mtp"] in (True, False)
    assert snap["for"][flash.name]["engine"] == "Magnitude 0.3.20"
    b.stop()
    assert b.status == lb.OFF and fake_mag.made[-1].terminated


def test_a_stronger_big_moe_gets_its_magnitude_trial_and_she_goes_back(env, fake_mag):
    cli = mag_cli(env)
    flash = flash_model(env)
    b, h, popen = make(env, speed=mag_faster(), prefer="ability")
    b.tick()
    here = b.model["path"]
    assert here == str(env["model"]) and b.mag_first()[0] is False
    big = b.mag_trial_target(stronger=True)
    assert big is not None and big["path"] == str(flash)
    b._plan_cache = None
    assert any(s["what"].startswith("用 Magnitude 试更强的") for s in b.search_plan()["steps"])
    h["idle"] = True
    b.tick()
    assert fake_mag.made and fake_mag.made[0].model == str(flash)
    assert b._state["engine_for"][str(flash)]["engine"] == str(cli)
    assert b.mag_trial_target(stronger=True) is None
    assert "以后用 Magnitude 开" in " ".join(e["what"] for e in b._state["away"])


def test_magnitude_that_cannot_open_the_model_is_noted_and_she_stays_on_llama(env, fake_mag):
    cli = mag_cli(env)
    flash = flash_model(env)
    fake_mag.FAIL = "Blocked: needs 40.1 GB, 31.2 GB available"
    b, h, popen = make(env, speed=mag_faster(), prefer="ability")
    b.tick()
    here, main = b.model["path"], str(b.engine_path())
    h["idle"] = True
    b.tick()
    t = b._state["engine_trials"][f"{flash}|{cli}"]
    assert t["done"] and t["failed"] and "40.1 GB" in t["why"]
    assert "40.1 GB" in b._state["magnitude"]["last"]["why"]
    assert b.model["path"] == here and str(b.engine_path()) == main and b.status == lb.READY
    assert "开不起来" in b._state["away"][-1]["what"]
    assert b.mag_trial_target(stronger=True) is None
    snap = b.snapshot()[0]["engines"]["magnitude"]
    assert "40.1 GB" in snap["last"]["why"] and str(env["tmp"]) not in json.dumps(snap)


def test_if_magnitude_breaks_later_the_model_goes_back_to_llama(env, fake_mag):
    cli = mag_cli(env)
    fake_mag.FAIL = "magnitude serve 退出了（退出码 1）"
    b, h, _ = make(env)
    b._state["engine_for"] = {str(env["model"]): {"engine": str(cli), "write": 30.0, "turn": 12.0}}
    b.tick()
    assert b.status == lb.READY and lb.engine_kind(b.engine_path()) == "" and not b._state.get("engine_for")
    assert "先换回 llama.cpp" in b._state["away"][-1]["what"]


def test_her_own_magnitude_service_is_not_taken_for_another_app(env, fake_mag):
    cli = mag_cli(env)
    procs = []
    b, h, _ = make(env, procs=procs)
    b._state["engine_for"] = {str(env["model"]): {"engine": str(cli)}}
    b.tick()
    assert b.status == lb.READY and isinstance(b.proc, FakeMag)
    procs.append({"pid": 9, "exe": str(cli.with_name("magnitude-service")), "cmd": "magnitude-service --model D:/m/x.gguf"})
    assert b.foreign(force=True) == []
    b.stop()
    assert b.foreign(force=True) and b.foreign()[0]["app"] == "Magnitude"     # 不是她开的（他自己开的）：照常让着


def test_proven_engine_compares_only_the_same_kind_of_measurement(env):
    """12-08 自查最优解：快筛是短基准、实测是聊天长度，两种数放进同一个名次里——只被快筛测过的会虚高、
    只被实测测过的被冤枉。同一个模型优先用实测（≥2 个引擎），实测不够才用筛完整的快筛（≥2 个）。"""
    eng = several_engines(env)
    b, h, _ = make(env)
    b._scan()
    other = str(env["tmp"] / "models" / "Other-Model.gguf")
    now = time.time()
    trials = b._state.setdefault("engine_trials", {})
    for e, turn in ((env["engine"] / lb.exe_name(), 100.0), (eng["b12800"], 90.0)):   # 实测这一对：b12800 快
        trials[f"{other}|{e}"] = {"v": lb.BENCH_V, "mtime": lb._mtime(e), "at": now, "turn": turn, "done": True}
    screens = b._state.setdefault("engine_screen", {})
    screens[f"{other}|{eng['b12700']}"] = {"v": lb.SCREEN_V, "mtime": lb._mtime(eng["b12700"]),
                                           "at": now, "turn": 10.0}                   # b12700 只有快筛：短基准显得虚快
    # 没测过的模型按实测这一对选 b12800；混着比的话 b12700 的 10 会把它顶成第一
    assert str(b.engine_path(str(env["model"]))) == str(eng["b12800"])


def test_a_crash_in_the_wait_loop_never_leaves_her_stuck_on_loading(env, monkeypatch):
    """加载循环里任何意外错误都停下来说原因：设置页永远不能让他看“正在加载模型（大模型要一两分钟）”当背景板。"""
    popen = Popen(fail=lambda cmd: "error: boom\n")     # 一开就退出的引擎：走退出分支
    b, _, _ = make(env, popen=popen)
    real = lb.load_error

    def boom(tail):
        raise RuntimeError("模拟意外错误")

    monkeypatch.setattr(lb, "load_error", boom)
    b.tick()
    assert b.status == lb.FAILED
    assert "出错" in b.error and "模拟意外错误" in b.error
    assert "正在加载" not in b.error
