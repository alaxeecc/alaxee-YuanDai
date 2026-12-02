"""从 GitHub 链接安装 / 更新 Skills（不用手动下载、解压、拷文件夹）。

支持的链接：
- https://github.com/作者/仓库                      → 仓库里所有的 Skill
- https://github.com/作者/仓库/tree/分支/某个目录    → 这个目录下的 Skill（目录本身是一个 Skill 也行）
- https://github.com/作者/仓库/blob/分支/路径/SKILL.md
装到 data/skills/，来源记在 data/skills-sources.json，以后可以一键更新；更新前旧版本完整存进历史，可以换回来。
只下载文件，不运行任何东西。
"""
from __future__ import annotations

import io
import json
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath

import httpx

from .net import GH_ACCEL, NET
from .skills import SkillLibrary, _load_skill, folder_fingerprint

MAX_ZIP_BYTES = 80 * 1024 * 1024
MAX_SKILL_BYTES = 20 * 1024 * 1024
_URL = re.compile(r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(?:tree|blob)/([^/]+)(/.*)?)?/?$")


def parse_github_url(url: str) -> tuple[str, str, str, str]:
    """返回 (作者, 仓库, 分支或 HEAD, 子目录)。"""
    m = _URL.match((url or "").strip())
    if not m:
        raise ValueError("请粘贴 GitHub 上的链接，例如 https://github.com/anthropics/skills 或其中某个文件夹的链接")
    owner, repo, ref, sub = m.group(1), m.group(2), m.group(3) or "HEAD", (m.group(4) or "").strip("/")
    if sub.endswith("SKILL.md"):
        sub = sub[: -len("SKILL.md")].strip("/")
    return owner, repo, ref, sub


def _download(owner: str, repo: str, ref: str, client: httpx.Client | None = None) -> bytes:
    """下载仓库的 zip。自己下时：直连 / 走代理 / 国内 GitHub 加速，哪个通用哪个（net.py）。"""
    url = f"https://codeload.github.com/{owner}/{repo}/zip/{ref}"
    if client is not None:
        return _download_one(client, url)
    via = NET.route(url)
    tries: list[tuple[str, str | None]] = [(url, via)]
    if NET.proxy():
        tries.append((url, None if via else NET.proxy()))
    tries += [(a + url, None) for a in GH_ACCEL]
    errors = []
    for u, proxy in tries:
        try:
            with NET.client(u, via=proxy or False, timeout=httpx.Timeout(60, connect=10)) as c:
                return _download_one(c, u)
        except ValueError as e:
            if "找不到" in str(e) or "太大" in str(e):
                raise
            errors.append(str(e))
    raise ValueError(errors[0] + "（试过直连、代理和国内加速）" if errors else "连不上 GitHub")


def _download_one(c: httpx.Client, url: str) -> bytes:
    try:
        with c.stream("GET", url) as r:
            if r.status_code == 404:
                raise ValueError("找不到这个仓库或分支（可能是私有仓库，或者链接写错了）")
            if r.status_code != 200:
                raise ValueError(f"下载失败（GitHub 返回 {r.status_code}），请稍后再试")
            buf = io.BytesIO()
            for chunk in r.iter_bytes():
                buf.write(chunk)
                if buf.tell() > MAX_ZIP_BYTES:
                    raise ValueError("这个仓库太大了（超过 80MB），请改用其中某个 Skill 文件夹的链接")
            data = buf.getvalue()
            if not data.startswith(b"PK"):
                raise ValueError("下载到的不是压缩包")
            return data
    except httpx.HTTPError as e:
        raise ValueError(f"连不上 GitHub：{type(e).__name__}") from e


def _extract(data: bytes, sub: str, dest: Path) -> Path:
    """把 zip 里 sub 目录下的文件解到 dest，返回解出来的根目录。跳过符号链接和越界路径。"""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValueError("下载到的不是有效的压缩包") from e
    names = z.namelist()
    top = names[0].split("/")[0] if names else ""
    prefix = f"{top}/{sub}/" if sub else f"{top}/"
    root = dest / "src"
    found = False
    for info in z.infolist():
        if not info.filename.startswith(prefix) or info.is_dir():
            continue
        if (info.external_attr >> 16) & 0o170000 == 0o120000:      # 符号链接
            continue
        rel = PurePosixPath(info.filename[len(prefix):])
        if not rel.parts or ".." in rel.parts or rel.is_absolute() or any(p in (".git", "node_modules") for p in rel.parts):
            continue
        target = root.joinpath(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with z.open(info) as src, open(target, "wb") as out:
            shutil.copyfileobj(src, out)
        found = True
    if not found:
        raise ValueError(f"仓库里没有 {sub or '文件'}" if sub else "仓库是空的")
    return root


def _find_skill_dirs(root: Path, limit: int = 200) -> list[Path]:
    if (root / "SKILL.md").is_file():
        return [root]
    out = []
    # 按层级从浅到深：Windows 上路径比较不分大小写，直接排序会让 nested/SKILL.md 排在
    # SKILL.md 前面，下面的“嵌套在别的 Skill 里”就查不出来，会多装一个 nested。
    for md in sorted(root.rglob("SKILL.md"), key=lambda p: (len(p.relative_to(root).parts), str(p).casefold())):
        rel = md.relative_to(root)
        if len(rel.parts) > 6 or any(p.startswith(".") for p in rel.parts[:-1]):
            continue
        if any(parent in out for parent in md.parents):              # 嵌套在别的 Skill 里：是它的附件
            continue
        out.append(md.parent)
        if len(out) >= limit:
            break
    return out


def _size(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


def _sources_file(library: SkillLibrary) -> Path:
    return library.state_file.parent / "skills-sources.json"


def read_sources(library: SkillLibrary) -> dict:
    try:
        data = json.loads(_sources_file(library).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def install(library: SkillLibrary, url: str, only: list[str] | None = None,
            client: httpx.Client | None = None) -> dict:
    """返回 {installed: [{name, action: new/updated/same}], skipped: [{path, reason}]}。"""
    owner, repo, ref, sub = parse_github_url(url)
    data = _download(owner, repo, ref, client)
    tmp = Path(tempfile.mkdtemp(prefix="yuandai-skill-install-"))
    installed, skipped = [], []
    sources = read_sources(library)
    try:
        root = _extract(data, sub, tmp)
        dirs = _find_skill_dirs(root)
        if not dirs:
            raise ValueError("这个链接里没有找到 Skill（含 SKILL.md 的文件夹）")
        for d in dirs:
            skill, err = _load_skill(d / "SKILL.md", "user")
            rel = d.relative_to(root).as_posix() or "."
            if err:
                skipped.append({"path": rel, "reason": err})
                continue
            name = skill.name
            if only and name not in only:
                continue
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name):
                skipped.append({"path": rel, "reason": f"技能名 {name} 不规范，无法安装"})
                continue
            if _size(d) > MAX_SKILL_BYTES:
                skipped.append({"path": rel, "reason": "这个 Skill 超过 20MB，没有安装"})
                continue
            existing = library.get(name)
            if existing is not None and existing.source == "user" and existing.created_by == "yuandai":
                skipped.append({"path": rel, "reason": f"已经有远黛自己写的 {name}，没有覆盖"})
                continue
            folder = library.user_dir / name
            action = "new"
            if folder.exists():
                if folder_fingerprint(folder) == folder_fingerprint(d):
                    action = "same"
                else:
                    library.archive(name, "updated")
                    shutil.rmtree(folder)
                    action = "updated"
            if action != "same":
                folder.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(d, folder)
            sub_path = "/".join(p for p in (sub, "" if rel == "." else rel) if p)
            sources[name] = {"url": f"https://github.com/{owner}/{repo}" + (f"/tree/{ref}/{sub_path}" if sub_path else ""),
                             "repo": f"{owner}/{repo}", "ref": ref, "path": sub_path,
                             "installed": time.strftime("%Y-%m-%d %H:%M:%S")}
            installed.append({"name": name, "action": action})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if installed:
        p = _sources_file(library)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(sources, ensure_ascii=False, indent=2), encoding="utf-8")
    library.reload()
    return {"installed": installed, "skipped": skipped}


def update(library: SkillLibrary, name: str, client: httpx.Client | None = None) -> dict:
    src = read_sources(library).get(name)
    if not src:
        raise ValueError("这个 Skill 不是从链接装的，没法自动更新")
    return install(library, src["url"], only=[name], client=client)


def forget_source(library: SkillLibrary, name: str) -> None:
    sources = read_sources(library)
    if sources.pop(name, None) is not None:
        _sources_file(library).write_text(json.dumps(sources, ensure_ascii=False, indent=2), encoding="utf-8")
