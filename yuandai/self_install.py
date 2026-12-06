"""她自己装开源工具之前先查来源（12-06 他：“不只是官方的，开源的她也要能自己装”，看过计划后说“做”）。

他定的规矩，代码里一条一条对应：
1. 选哪个：厂商官方 → 登记过、能证明出处的 → 有人用、有人维护的开源项目（下载量 / 星标 / 年头 / 最近还在更新）。
   npm / PyPI 上的包要和它说的 GitHub 仓库对得上（2025-09 postmark-mcp：有人照抄官方代码换个名字发到 npm，
   第 16 个版本开始把每封邮件偷偷抄送给自己），对不上就当可疑。
2. 装：钉死一个确切版本；不跑安装脚本（2025-11 Shai-Hulud 蠕虫就是靠 preinstall / postinstall 偷 Token 再传染）；
   只装进她自己的文件夹（数据目录/self-installed/），不碰他的 npm / pip 设置。
3. 用：只给这个工具声明过的那一个 Token（MCP 本来就只传几个安全的系统变量，platforms.py 也只许引用这次声明的变量）；
   能用远程的就不装，但远程服务能看到发给它的内容。
4. 试：装了先在手头的事上用；一直没用就提醒她拿掉。
5. 升级：不自动升级。没写版本就挑“发布满 7 天”的最新版（新版本被人下毒，通常几天内就会被发现、撤下）；
   要换版本得先看改了什么。
6. 告诉他：每装一个都告诉他；设置页能看到装了什么、为什么，一键拿掉。
7. 先问他：花钱、以他的名义发消息/邮件、他的账号和密码、删文件、改系统设置；或者来源可疑（刚出现、几乎没人用、名字对不上）。
   其余的她自己装，装完告诉他。

这里只做“查”和“判断”，真正写配置、连接在 platforms.py。查不到（没网、接口变了）就当可疑，交给他确认，不会因为查不到就放行。
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

MIN_AGE_DAYS = 30          # 包第一次发布不到这么多天：刚出现
COOLDOWN_DAYS = 7          # 选的版本发布不到这么多天：先不用（没写版本时挑满 7 天的最新版）
MIN_WEEKLY = 300           # npm / PyPI 每周下载少于这个：几乎没人用
MIN_STARS = 20             # GitHub 星标少于这个：几乎没人用
STALE_DAYS = 540           # 仓库这么久没人动：没人维护了
TRIAL_DAYS = 14            # 她自己装的，这么多天一次没用过：提醒她拿掉
DAY = 86400.0

# 他说要先问他的几类（她自己在 touches 里说；名字、说明里看着像的也算）
TOUCHES = {
    "money": "花钱或交易",
    "send": "以他的名义发消息、邮件或帖子",
    "accounts": "他的账号或密码",
    "delete": "删他的文件",
    "system": "改系统设置或操作他的电脑",
}
_WORDS = {
    "money": r"pay(ment)?s?|stripe|paypal|alipay|wallet|bank(ing)?|crypto|bitcoin|ethereum|trad(e|ing)|broker|invoice|"
             r"支付|付款|转账|钱包|银行|交易|股票|下单",
    "send": r"e-?mail|gmail|smtp|imap|outlook|slack|discord|telegram|whatsapp|wechat|twitter|tweet|sms|"
            r"邮件|邮箱|短信|微信|发消息|发帖",
    "accounts": r"passwords?|1password|bitwarden|keepass|keychain|credentials?|vault|密码",
    "delete": r"file-?system|filesystem|delete|cleaner|删除|文件管理",
    "system": r"shell|terminal|powershell|cmd\.exe|ssh|registry|windows-mcp|desktop-commander|automation|"
              r"系统设置|注册表|控制电脑",
}
_WORD_RE = {k: re.compile(rf"(?<![a-z])({v})(?![a-z])", re.I) for k, v in _WORDS.items()}

Fetch = Callable[[str], "str | None"]


# ---------- 上网查（默认走远黛的网络设置；测试里换成假的） ----------

def default_fetch(url: str) -> str | None:
    try:
        from .net import NET
        r = NET.get(url, timeout=12, headers={"User-Agent": "YuanDai-self-install", "Accept": "application/json, */*"})
    except Exception:  # noqa: BLE001  查不到就当可疑，交给他确认
        return None
    return r.text if r.status_code == 200 else None


def _json(fetch: Fetch, url: str) -> Any:
    text = fetch(url)
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _ts(iso: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.+-]", v))


_STABLE = re.compile(r"^\d+(\.\d+)*$")


# ---------- 配置里装的是哪个包 ----------

def runner(command: Any) -> str:
    """npx / uvx（含完整路径、.cmd / .exe）→ "npx" / "uvx"；别的返回空。"""
    base = re.split(r"[\\/]", str(command or ""))[-1].lower()
    base = re.sub(r"\.(cmd|exe|bat)$", "", base)
    return base if base in ("npx", "uvx") else ""


_NPX_VALUE = {"-p", "--package", "--registry", "--userconfig", "--cache", "-c", "--call"}
_UVX_VALUE = {"--python", "-p", "--from", "--with", "--with-editable", "--with-requirements", "--index", "--index-url",
              "--extra-index-url", "--default-index", "--find-links", "-f", "--constraints", "--overrides"}
_UVX_SOURCE = {"--index", "--index-url", "--extra-index-url", "--default-index", "--find-links", "-f"}


def package_of(spec: dict) -> dict | None:
    """{"eco": "npm"|"pypi", "name", "version", "at": 参数下标, "via": "pos"|"from", "problem": 说明} 或 None（不是 npx/uvx）。"""
    run = runner(spec.get("command"))
    if not run:
        return None
    args = [str(a) for a in spec.get("args") or []]
    i, found, problem = 0, None, ""
    values = _NPX_VALUE if run == "npx" else _UVX_VALUE
    while i < len(args):
        a = args[i]
        flag = a.split("=", 1)[0]
        if a.startswith("-"):
            val = a.split("=", 1)[1] if "=" in a else (args[i + 1] if i + 1 < len(args) else "")
            at = i if "=" in a else i + 1
            if run == "npx" and flag in ("-p", "--package"):
                found = (val, at, "from")
            elif run == "npx" and flag in ("--registry", "--userconfig"):
                problem = "指定了别的 npm 源"
            elif run == "uvx" and flag == "--from":
                found = (val, at, "from")
            elif run == "uvx" and flag in _UVX_SOURCE:
                problem = "指定了别的 PyPI 源"
            elif run == "uvx" and flag.startswith("--with"):
                problem = "还要顺带装别的包（--with）"
            i += 1 if ("=" in a or flag not in values) else 2
            continue
        if found is None:
            found = (a, i, "pos")
        break
    if found is None:
        return {"eco": "npm" if run == "npx" else "pypi", "name": "", "version": "", "at": -1, "via": "pos",
                "problem": "没找到要运行的包名"}
    raw, at, via = found
    eco = "npm" if run == "npx" else "pypi"
    if re.match(r"^(git\+|https?:|file:|\.|/|[A-Za-z]:\\|github:)", raw) or raw.endswith((".tgz", ".whl", ".tar.gz")):
        return {"eco": eco, "name": raw, "version": "", "at": at, "via": via,
                "problem": "不是从 npm / PyPI 装，是直接从网址、Git 或本机文件装"}
    if eco == "npm":
        m = re.match(r"^(@[a-z0-9][\w.-]*/[\w.-]+|[a-z0-9][\w.-]*)(?:@(.+))?$", raw, re.I)
    else:
        m = re.match(r"^([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?(?:(?:@|==)(.+))?$", raw)
    if not m:
        return {"eco": eco, "name": raw, "version": "", "at": at, "via": via, "problem": f"看不懂包名 {raw}"}
    ver = (m.group(2) or "").strip()
    if ver in ("latest", "*"):
        ver = ""
    return {"eco": eco, "name": m.group(1), "version": ver, "at": at, "via": via, "problem": problem}


def pin(spec: dict, pkg: dict, version: str) -> dict:
    """把配置里的包改成确切的版本（npx: name@1.2.3；uvx: name==1.2.3 / name@1.2.3）。npx 加上 -y（不在后台卡住问他）。"""
    spec = json.loads(json.dumps(spec))
    args = [str(a) for a in spec.get("args") or []]
    if pkg["at"] < 0 or not version:
        return spec
    cur = args[pkg["at"]]
    if "=" in cur and cur.startswith("-"):               # --from=name
        head, _ = cur.split("=", 1)
        args[pkg["at"]] = f"{head}={pkg['name']}{'==' if pkg['eco'] == 'pypi' else '@'}{version}"
    elif pkg["eco"] == "pypi" and pkg["via"] == "from":
        args[pkg["at"]] = f"{pkg['name']}=={version}"
    else:
        args[pkg["at"]] = f"{pkg['name']}@{version}"
    if pkg["eco"] == "npm" and not any(a in ("-y", "--yes") for a in args):
        args.insert(0, "-y")
    spec["args"] = args
    return spec


def github_repo(url: Any) -> str:
    """各种写法的 GitHub 地址 → "owner/repo"（小写不改）；不是 GitHub 返回空。"""
    u = str(url or "").strip()
    m = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?].*)?$", u) \
        or re.match(r"^(?:github:)?([\w.-]+)/([\w.-]+?)(?:\.git)?$", u)
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def _norm_py(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


# ---------- 查 ----------

def vet(spec: dict, source: str = "", fetch: Fetch | None = None, keep_version: str = "",
        now: float | None = None) -> dict:
    """查这个配置装的东西靠不靠谱。返回
    {"kind": "remote"|"package"|"program", "eco", "name", "version", "spec": 钉好版本的配置,
     "facts": [给人看的事实], "flags": [可疑的地方], "repo", "publisher", "description"}。
    keep_version：已经装着的版本——没写版本时就用它（不自动升级）。"""
    fetch = fetch or default_fetch
    now = time.time() if now is None else now
    out: dict[str, Any] = {"kind": "", "eco": "", "name": "", "version": "", "spec": spec, "facts": [], "flags": [],
                           "repo": "", "publisher": "", "description": ""}
    if spec.get("url"):
        out["kind"] = "remote"
        out["facts"].append("远程服务：不在他电脑上装东西；但你发给它的内容它都能看到")
        if not str(source or "").startswith("https://"):
            out["flags"].append("没写参考的说明网址，查不了这个远程服务是谁的")
        return out
    pkg = package_of(spec)
    if pkg is None:
        out["kind"] = "program"
        out["flags"].append("不是用 npx / uvx 从 npm / PyPI 装的包（是直接运行别的程序），查不了来源")
        return out
    out.update(kind="package", eco=pkg["eco"], name=pkg["name"])
    if pkg["problem"]:
        out["flags"].append(pkg["problem"])
        if not pkg["name"] or pkg["problem"].startswith(("不是从", "看不懂", "没找到")):
            return out
    want = pkg["version"] or keep_version
    info = (_vet_npm if pkg["eco"] == "npm" else _vet_pypi)(pkg["name"], want, fetch, now, out)
    if info is None:
        return out
    version = info
    out["version"] = version
    out["spec"] = pin(spec, pkg, version)
    _vet_repo(out, source, fetch, now)
    return out


def _vet_npm(name: str, want: str, fetch: Fetch, now: float, out: dict) -> str | None:
    doc = _json(fetch, "https://registry.npmjs.org/" + quote(name, safe="@"))
    if not isinstance(doc, dict) or not isinstance(doc.get("versions"), dict):
        out["flags"].append(f"在 npm 上查不到 {name}（没有这个包，或者现在连不上 npm）")
        return None
    times = doc.get("time") or {}
    versions = doc["versions"]
    created = _ts(times.get("created"))
    if created is not None:
        age = (now - created) / DAY
        out["facts"].append(f"npm 上第一次发布：{int(age)} 天前")
        if age < MIN_AGE_DAYS:
            out["flags"].append(f"这个包刚出现 {int(age)} 天")
    version = _choose(want, versions, times, lambda v: bool(versions.get(v, {}).get("deprecated")), now, out)
    if not version:
        return None
    meta = versions.get(version) or {}
    out["description"] = str(meta.get("description") or doc.get("description") or "")[:300]
    out["publisher"] = str((meta.get("_npmUser") or {}).get("name") or "")
    repo = meta.get("repository") or doc.get("repository") or {}
    out["repo"] = github_repo(repo.get("url") if isinstance(repo, dict) else repo)
    out["_repo_dir"] = str(repo.get("directory") or "").strip("/") if isinstance(repo, dict) else ""
    out["_provenance"] = bool((meta.get("dist") or {}).get("attestations"))
    if meta.get("deprecated"):
        out["flags"].append(f"{version} 版已经被作者标成不要再用了：{str(meta['deprecated'])[:80]}")
    scripts = {k for k in (meta.get("scripts") or {}) if k in ("preinstall", "install", "postinstall")}
    if scripts:
        out["facts"].append(f"带安装脚本（{'、'.join(sorted(scripts))}）：不会让它跑")
    dl = _json(fetch, "https://api.npmjs.org/downloads/point/last-week/" + quote(name, safe="@"))
    weekly = dl.get("downloads") if isinstance(dl, dict) else None
    if isinstance(weekly, int):
        out["facts"].append(f"上周下载 {weekly:,} 次")
        if weekly < MIN_WEEKLY:
            out["flags"].append(f"几乎没人用（上周只下载了 {weekly} 次）")
    return version


def _vet_pypi(name: str, want: str, fetch: Fetch, now: float, out: dict) -> str | None:
    doc = _json(fetch, f"https://pypi.org/pypi/{quote(name)}/json")
    if not isinstance(doc, dict) or not isinstance(doc.get("releases"), dict):
        out["flags"].append(f"在 PyPI 上查不到 {name}（没有这个包，或者现在连不上 PyPI）")
        return None
    releases = {v: f for v, f in doc["releases"].items() if f}
    times = {v: min((x.get("upload_time_iso_8601") or "9") for x in f) for v, f in releases.items()}
    first = min((_ts(t) for t in times.values() if _ts(t)), default=None)
    if first is not None:
        age = (now - first) / DAY
        out["facts"].append(f"PyPI 上第一次发布：{int(age)} 天前")
        if age < MIN_AGE_DAYS:
            out["flags"].append(f"这个包刚出现 {int(age)} 天")
    version = _choose(want, releases, times, lambda v: all(x.get("yanked") for x in releases.get(v, [])), now, out)
    if not version:
        return None
    files = releases.get(version) or []
    info = doc.get("info") or {}
    out["description"] = str(info.get("summary") or "")[:300]
    urls = list((info.get("project_urls") or {}).values()) + [info.get("home_page") or ""]
    out["repo"] = next((r for r in (github_repo(u) for u in urls) if r), "")
    out["_repo_dir"] = ""
    out["_provenance"] = False
    # PyPI 的发布证明（Trusted Publishing）：这个文件是哪个 GitHub 仓库的自动流程发的
    wheel = next((x for x in files if x.get("packagetype") == "bdist_wheel"), files[0] if files else {})
    if wheel.get("filename"):
        prov = _json(fetch, f"https://pypi.org/integrity/{quote(name)}/{quote(version)}/{quote(wheel['filename'])}/provenance")
        pubs = [b.get("publisher") or {} for b in (prov or {}).get("attestation_bundles") or []] if isinstance(prov, dict) else []
        built = next((str(x.get("repository") or "") for x in pubs if str(x.get("kind") or "").lower() == "github"), "")
        if built and (not out["repo"] or built.lower() == out["repo"].lower()):
            out["repo"], out["_provenance"] = out["repo"] or built, True
        elif built:
            out["flags"].append(f"PyPI 证明这个包是 {built} 发的，但它自称来自 {out['repo']}，对不上")
    if not any(x.get("packagetype") == "bdist_wheel" for x in files):
        out["flags"].append(f"{version} 版只有源码包：装的时候要跑它自己的构建脚本")
    stats = _json(fetch, f"https://pypistats.org/api/packages/{quote(_norm_py(name))}/recent")
    weekly = ((stats or {}).get("data") or {}).get("last_week") if isinstance(stats, dict) else None
    if isinstance(weekly, int):
        out["facts"].append(f"上周下载 {weekly:,} 次")
        if weekly < MIN_WEEKLY:
            out["flags"].append(f"几乎没人用（上周只下载了 {weekly} 次）")
    return version


def _choose(want: str, versions: dict, times: dict, dead: Callable[[str], bool], now: float, out: dict) -> str:
    """要的版本存在就用它（太新就标出来）；没写就挑发布满 COOLDOWN_DAYS 天的最新正式版。"""
    if want and want not in versions:
        prefix = want.lstrip("^~=v").rstrip(".x*").rstrip(".")
        part = {v: versions[v] for v in versions if prefix and (v == prefix or v.startswith(prefix + "."))}
        if not part:
            out["flags"].append(f"没有 {want} 这个版本")
            return ""
        versions, want = part, ""                    # 写的是一个范围（例如 @2）：在这个范围里挑
    if want:
        t = _ts(times.get(want))
        if t is not None and (now - t) / DAY < COOLDOWN_DAYS:
            out["flags"].append(f"{want} 版才发布 {max(0, int((now - t) / DAY))} 天（新版本被人下毒，一般几天内才会被发现）")
        out["facts"].append(f"版本：{want}（钉死，不会自己升级）")
        return want
    stable = sorted((v for v in versions if _STABLE.match(v) and not dead(v)), key=_vkey)
    if not stable:
        out["flags"].append("没有正式版（只有测试版）")
        return ""
    aged = [v for v in stable if (t := _ts(times.get(v))) is not None and (now - t) / DAY >= COOLDOWN_DAYS]
    if aged:
        pick = aged[-1]
        newer = stable[-1] if stable[-1] != pick else ""
        out["facts"].append(f"版本：{pick}（钉死，不会自己升级）" + (f"；更新的 {newer} 发布还不满 {COOLDOWN_DAYS} 天，先不用" if newer else ""))
        return pick
    pick = stable[-1]
    out["flags"].append(f"所有版本都是最近 {COOLDOWN_DAYS} 天内才发布的")
    out["facts"].append(f"版本：{pick}")
    return pick


def _vet_repo(out: dict, source: str, fetch: Fetch, now: float) -> None:
    repo, name = out["repo"], out["name"]
    where = "npm" if out["eco"] == "npm" else "PyPI"
    if not repo:
        out["flags"].append(f"{where} 上没写源代码在哪（没有 GitHub 仓库），查不了是谁做的")
        return
    src = github_repo(source)
    if src and src.lower() != repo.lower():
        out["flags"].append(f"你参考的仓库是 {src}，但 {where} 上这个包登记的仓库是 {repo}，对不上")
    gh = _json(fetch, f"https://api.github.com/repos/{repo}")
    if not isinstance(gh, dict) or "stargazers_count" not in gh:
        out["flags"].append(f"GitHub 上查不到 {repo}（删了、改成私有了，或者现在连不上 GitHub）")
    else:
        real = str(gh.get("full_name") or repo)
        stars = int(gh.get("stargazers_count") or 0)
        out["facts"].append(f"GitHub {real}：{stars:,} 星")
        if stars < MIN_STARS:
            out["flags"].append(f"GitHub 上几乎没人关注（{stars} 星）")
        if gh.get("archived"):
            out["flags"].append("作者已经把仓库封存了，不再维护")
        if gh.get("fork"):
            out["flags"].append(f"{real} 是复制别人的仓库（fork），不是原作者的")
        pushed = _ts(gh.get("pushed_at"))
        if pushed is not None:
            days = int((now - pushed) / DAY)
            out["facts"].append(f"最近一次更新：{days} 天前")
            if days > STALE_DAYS:
                out["flags"].append(f"{days} 天没人更新了")
    # 包和仓库对不对得上：npm 的发布证明（仓库的自动流程发的），或者仓库里声明的包名就是它
    if out.get("_provenance"):
        out["facts"].append(f"{where} 有发布证明：就是 {repo} 自动发布的")
        return
    d = out.get("_repo_dir") or ""
    if out["eco"] == "npm":
        pj = _json(fetch, f"https://raw.githubusercontent.com/{repo}/HEAD/{d + '/' if d else ''}package.json")
        claimed = str(pj.get("name") or "") if isinstance(pj, dict) else ""
        ok = claimed == name
    else:
        claimed, ok = "", False
        for f in ("pyproject.toml", "setup.cfg", "setup.py"):
            text = fetch(f"https://raw.githubusercontent.com/{repo}/HEAD/{f}") or ""
            m = re.search(r"""^\s*name\s*=\s*["']?([A-Za-z0-9][\w.-]*)""", text, re.M) \
                or re.search(r"""name\s*=\s*["']([A-Za-z0-9][\w.-]*)["']""", text)
            if m:
                claimed = m.group(1)
                ok = _norm_py(claimed) == _norm_py(name)
                break
    if ok:
        out["facts"].append(f"仓库 {repo} 里写的包名就是 {name}")
    elif claimed:
        out["flags"].append(f"仓库 {repo} 里写的包名是 {claimed}，不是 {name}：可能是有人冒用别人的仓库发包")
    else:
        out["flags"].append(f"没法确认 {where} 上的 {name} 就是 {repo} 发的")


# ---------- 判断：自己装，还是先问他 ----------

def risky_kinds(touches: Any, *texts: str) -> list[str]:
    """他说要先问的那几类：她自己说的 + 名字、说明里看着像的。"""
    said = [str(t).strip() for t in (touches or []) if str(t).strip()] if isinstance(touches, (list, tuple)) else \
        ([str(touches).strip()] if touches else [])
    kinds = [k for k in said if k in TOUCHES]
    blob = " ".join(t for t in texts if t)
    for k, rx in _WORD_RE.items():
        if k not in kinds and rx.search(blob):
            kinds.append(k)
    return kinds


def decide(spec: dict, secrets: list, kinds: list[str], report: dict) -> list[str]:
    """要先问他的理由；空列表 = 她可以自己装。"""
    why = []
    if secrets:
        why.append("要用他的账号（要他贴 Token）")
    if str(spec.get("auth") or "").lower() == "oauth":
        why.append("要用他的账号登录")
    for k in kinds:
        why.append("会" + TOUCHES[k])
    why += report.get("flags") or []
    return why


def summary(report: dict) -> list[str]:
    """给他看的几行：查到的事实（可疑的另外列）。"""
    return list(report.get("facts") or [])[:8]


# ---------- 运行时：她装的东西只落在她自己的文件夹里 ----------

def sandbox_env(base: Path) -> dict[str, str]:
    """npx / uvx 运行她装的服务时加的环境变量：不跑安装脚本、只用现成的包，缓存和设置都放在她自己的文件夹里
    （不读他的 ~/.npmrc：里面可能有他的 npm 登录凭证）。"""
    base = Path(base)
    try:
        base.mkdir(parents=True, exist_ok=True)
        rc = base / "npmrc"
        if not rc.exists():
            rc.write_text("", encoding="utf-8")
    except OSError:
        pass
    return {
        "npm_config_ignore_scripts": "true",
        "npm_config_cache": str(base / "npm"),
        "npm_config_userconfig": str(base / "npmrc"),
        "npm_config_update_notifier": "false",
        "npm_config_fund": "false",
        "npm_config_audit": "false",
        "UV_NO_BUILD": "1",
        "UV_CACHE_DIR": str(base / "uv-cache"),
        "UV_TOOL_DIR": str(base / "uv-tools"),
        "UV_NO_CONFIG": "1",
    }
