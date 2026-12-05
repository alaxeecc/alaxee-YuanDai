"""本机大脑出了规则解决不了的问题时，她自己想办法：像工程师那样看证据、找原因、试、量、留下有用的。

规则（local_brain 里的：换下一个模型、只开一路、多留显存……）管常见的情况；剩下的——慢得没法用又没别的模型可换、
开不起来、反复出错——以前只能停在那儿或者报个错。现在把她知道的一切（电脑、显存、引擎、每个模型的能力和实测速度、
试过的设置和结果、上次想的办法管没管用、运行记录的最后一段、他能等多久）写成一份情况说明，交给能用的最聪明的模型
（设了云端模型就用云端的，没有就用本机大脑自己），让它判断原因、从下面这些安全、能撤回的办法里挑；
local_brain 一个个去试，量速度，比原来好才留下，不然撤回。试的结果记下来，下次想的时候看得到（不会反复试没用的）。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

ACTIONS = """可以做的事（每次最多 3 件，按顺序做；每件她都会实际试、测速度，比原来好才留下，不然撤回）：
- {"do": "switch_model", "path": "<上面列表里某个模型的完整路径>"}   换模型试（能力一定要够：别为了快换成明显更笨的）
- {"do": "try_settings", "parallel": 1或2, "vision": true/false, "ubatch": 512/1024/2048/4096, "mtp": true/false, "lean": 0到3,
   "kv": "q8_0"/"f16", "fa": true/false, "mm_cpu": true/false}
      换一种启动设置试（只写要改的项）。parallel=同时几路；vision=带不带看图文件（关掉省 0.6–1 GB 显存，但她就看不了图，
      除非实在没别的办法，并在 tell_him 里说清楚）；ubatch=一次读多少字（大一点读长提示快，但占显存）；mtp=多字预测；lean=给别的程序多留显存
      （显存快满时 Windows 的驱动会悄悄把一部分挪到内存里，多留反而快）；kv=上下文缓存压不压缩（f16 不压缩：占显存多一点，
      但有的显卡上压缩的缓存没有快的算法、会落到 CPU 上）；fa=flash attention 开不开；mm_cpu=看图文件放内存（让出显存给模型，看图时慢一点）
- {"do": "update_engine"}   下载最新的引擎（引擎太老、不认模型、有已知的毛病时）
- {"do": "wait"}   现在什么都不改（比如问题是别的程序占着显卡，只能等他关）"""

PROMPT = """你是远黛，正在给自己的“本机大脑”（你自己在他电脑上用 llama.cpp 运行的模型）找问题、想办法。
他不懂这些参数，也不想调；你要像一个有经验的工程师那样：先看证据找到真正的原因，再挑最可能有用、代价最小、能撤回的办法。
不要只看一个数字下结论；想想显存够不够（模型、看图文件、上下文缓存都要放）、哪部分落到了 CPU 上、MoE 和稠密模型的区别、
读（处理提示）和写（生成）各自慢在哪、他能等多久。上次试过没用的办法别再试。

{report}

{actions}

只输出一个 JSON（不要别的字）：
{{"diagnosis": "用一两句大白话说你认为的原因", "actions": [ ... ], "tell_him": "要跟他说的话（他需要做什么、或者你做了什么；没有就空字符串）"}}"""


def _gb(x) -> str:
    try:
        return f"{float(x):.1f} GB"
    except (TypeError, ValueError):
        return "?"


def report(brain, problem: str) -> str:
    """一份情况说明（大白话 + 数字），给想办法的模型看。"""
    from .local_brain import USABLE
    lines = [f"## 现在的问题\n{problem}"]
    hw = brain.hardware() or {}
    v = brain.vram or {}
    lines.append("## 电脑\n"
                 f"- 显卡：{hw.get('gpu') or '没找到'}，显存 {_gb(hw.get('vram_gb'))}；开模型时空着 {_gb(v.get('free')) if v else '不知道'}"
                 + (f"（别的程序占了 {_gb(float(v['total']) - float(v['free']))}）" if v.get("total") else "")
                 + f"\n- 内存：{_gb(hw.get('ram_gb'))}")
    engine = brain.engine_path()
    caps = brain.caps() if engine else {}
    lines.append(f"## 引擎\n- {engine or '没有'}；认识的参数：" + "、".join(k for k, ok in (caps or {}).items() if ok is True))
    m = brain.model or {}
    prof = brain.profile
    real_live = brain.live(m["path"]) if m.get("path") else None
    real_bench = brain.measured(m["path"]) if m.get("path") else None
    lines.append("## 现在用的\n"
                 f"- 模型：{m.get('name') or Path(m.get('path', '')).name or '没有'}（{_gb(m.get('gb'))}，"
                 f"{'MoE ' + str(m.get('experts')) + ' 个专家' if m.get('experts') else '稠密'}，"
                 f"{'带 MTP' if m.get('mtp') else '没有 MTP'}，看图文件：{'有' if brain.extras.get('mmproj') else '没有'}）\n"
                 f"- 状态：{brain.status} {brain.error or ''}\n"
                 f"- 设置：{json.dumps(prof.__dict__ if prof else {}, ensure_ascii=False)}；实际开了 {getattr(brain, '_launched_np', '?')} 路\n"
                 f"- 测速（读约 1500 字的提示、写 128 字）：{json.dumps(real_bench, ensure_ascii=False) if real_bench else '没测过'}\n"
                 f"- 真实聊天时：{json.dumps(real_live, ensure_ascii=False) if real_live else '没记到'}"
                 "（read/write 是每秒多少个 token，turn 是一句平常的话大概几秒）\n"
                 + (f"- 挑模型的规则：能力优先，每秒写 {USABLE:.0f} 个 token 以上算能用（他 12-06 定的），能用的里面挑能力最强的"
                    if getattr(brain, "ability_first", lambda: False)() else
                    f"- 他能等多久：聊天约 {brain.wait_ok():.0f} 秒（从他的反应学的）"))
    try:
        ct = brain.chat_turns() if hasattr(brain, "chat_turns") else None
    except Exception:  # noqa: BLE001
        ct = None
    if ct and ct.get("reread"):
        rr = ct["reread"]
        lines[-1] += (f"\n- 前面读过的接不接得上：{rr['say']}"
                      + (f"（每次约新读 {rr['big_read']} 个词）" if rr.get("big") else ""))
    place = getattr(brain, "placement", None) or {}
    if place:
        lag = brain.lag() if hasattr(brain, "lag") else None
        lines.append("## 模型实际放在哪（引擎加载时自己写的）\n"
                     f"- 模型：显卡里 {place.get('gpu_gb', '?')} GB，内存里 {place.get('cpu_gb', '?')} GB"
                     + (f"；{place.get('layers')}/{place.get('layers_all')} 层在显卡" if place.get("layers_all") else "")
                     + f"\n- 上下文缓存：显卡里 {place.get('kv_gpu_gb', '?')} GB，内存里 {place.get('kv_cpu_gb', '?')} GB"
                     + (f"\n- 计算图拆成 {place['splits']} 段（2–3 段正常；几十段以上说明有的计算显卡做不了、落到了 CPU 上）"
                        if place.get("splits") else "")
                     + (f"\n- CPU 线程：{place['threads']}" if place.get("threads") else "")
                     + (f"\n- 开之前内存空着 {brain.ram_free_at:g} GB；有约 {place['disk_gb']} GB 放不下内存，只能从硬盘读"
                        if place.get("disk_gb") else "")
                     + (f"\n- 按这样放，理论上每秒能写约 {lag['ideal']} 个 token，实际 {lag['real']}（{lag['ratio']:.0%}）"
                        "——一般能到理论的五到七成，不到三成多半是设置的问题" if lag else ""))
    up = brain.checkup() if hasattr(brain, "checkup") and m.get("path") else {}
    if up and (up.get("found") or up.get("todo")):
        lines.append("## 速度体检（她自己查的）\n" + "\n".join(f"- {x}" for x in up.get("found") or [])
                     + "".join(f"\n- 他能做的：{x}" for x in up.get("todo") or []))
    rec = brain._rec() if m.get("path") else {}
    tried = []
    for r in (rec.get("results") or [])[-12:]:
        p = r.get("profile") or {}
        name = (f"{p.get('parallel')} 路 · 批 {p.get('ubatch')} · 看图 {p.get('vision')} · MTP {p.get('mtp')} · lean {p.get('lean')}"
                f" · 缓存 {p.get('kv', 'q8_0')} · fa {p.get('fa', True)} · 看图放内存 {p.get('mm_cpu', False)}")
        tried.append(f"- {name}：" + ("失败 " + str(r.get("error", ""))[:80] if r.get("failed")
                                      else f"读 {r.get('read')}、写 {r.get('write')}、一句 {r.get('turn')} 秒"))
    if tried:
        lines.append("## 这个模型试过的设置\n" + "\n".join(tried))
    rows = []
    try:
        for r in brain.models()[:12]:
            rows.append(f"- {r.get('path')}：{r.get('gb')} GB，能力约 {r.get('ability')}（折合稠密 B），"
                        f"{'实测' if r.get('measured') else '估计'}每秒写 {r.get('speed')}，结论 {r.get('verdict')} {r.get('why') or ''}")
    except Exception:  # noqa: BLE001
        pass
    if rows:
        lines.append("## 电脑上的模型（能力够不够、快不快）\n" + "\n".join(rows))
    past = (brain._state.get("doctor") or [])[-5:]
    if past:
        lines.append("## 以前想过的办法和结果\n" + "\n".join(
            f"- {time.strftime('%m-%d %H:%M', time.localtime(p.get('at', 0)))} 问题：{p.get('problem')}；"
            f"判断：{p.get('diagnosis')}；做了：{'；'.join(p.get('results') or []) or '没做'}" for p in past))
    tail = "\n".join(ln for ln in brain.log_tail(60).splitlines() if ln.strip())[-4000:]
    if tail:
        lines.append("## 运行记录最后一段\n" + tail)
    return "\n\n".join(lines)


def ask_prompt(brain, problem: str) -> str:
    return PROMPT.format(report=report(brain, problem), actions=ACTIONS)


def parse(text: str) -> dict:
    """模型的回答 → {"diagnosis", "actions", "tell_him"}；看不懂就是空的计划。"""
    t = str(text or "")
    t = re.sub(r"<think>.*?</think>", "", t, flags=re.S)
    start = t.find("{")
    data = None
    while start >= 0 and data is None:
        depth = 0
        for i in range(start, len(t)):
            if t[i] == "{":
                depth += 1
            elif t[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        data = json.loads(t[start:i + 1])
                    except ValueError:
                        data = None
                    break
        if data is None:
            start = t.find("{", start + 1)
    if not isinstance(data, dict):
        return {"diagnosis": "", "actions": [], "tell_him": ""}
    acts = [a for a in (data.get("actions") or []) if isinstance(a, dict) and a.get("do")][:3]
    return {"diagnosis": str(data.get("diagnosis") or "")[:300], "actions": acts,
            "tell_him": str(data.get("tell_him") or "")[:300]}
