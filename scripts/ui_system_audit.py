"""Audit the UI source graph and state coverage without starting the product.

The browser snapshot commands live under ``tests/e2e``.  This module keeps the
source inventory, local asset checks, generated v8 freshness check, and page
state coverage in one offline entry point so a snapshot run and its source
preflight use the same scope.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import re
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
WEBUI = ROOT / "yuandai" / "webui"
V8 = ROOT / "design" / "ui" / "mockups" / "v8"
KIT = ROOT / "design" / "alaxee-kit"

PRODUCTION_FILES = (
    "index.html",
    "style.css",
    "flow.css",
    "light.css",
    "app.js",
)
V8_FILES = ("index.html", "room.html", "room.css", "room.js", "build.py")
KIT_FILES = (
    "ui/alaxee-ui.css",
    "ui/light.css",
    "ui/alaxee-ui.js",
    "tokens/tokens.css",
    "tokens/tokens.json",
)
PAGES = ("chat", "memory", "room", "tasks", "settings")
SNAPSHOT_WIDTHS = (1568, 1180, 760, 390, 320)
PERIODS = ("night", "day", "morning", "noon")
EMPTY_MARKERS = (
    "#empty",
    ".empty-list",
    ".mem-empty",
    "#history-search-status",
    "#mg-models-empty",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _check_files(base: Path, names: tuple[str, ...]) -> list[str]:
    return [name for name in names if not (base / name).is_file()]


def _local_asset_refs(path: Path) -> list[str]:
    source = _read(path)
    refs = re.findall(r"(?:src|href)\s*=\s*['\"]([^'\"]+)['\"]", source, re.IGNORECASE)
    refs += re.findall(r"url\(\s*['\"]?([^)'\"\s]+)", source, re.IGNORECASE)
    return refs


def _resolve_asset(ref: str, source: Path) -> Path | None:
    ref = html.unescape(ref).split("?", 1)[0].split("#", 1)[0]
    if not ref or ref.startswith(("data:", "blob:", "#", "http:", "https:", "//")):
        return None
    if ref.startswith("/static/"):
        return WEBUI / ref.removeprefix("/static/")
    if ref.startswith("/"):
        return None
    return source.parent / ref


def _check_production_assets() -> list[str]:
    failures: list[str] = []
    for name in ("index.html", "style.css", "flow.css", "light.css"):
        source = WEBUI / name
        if not source.is_file():
            continue
        for ref in _local_asset_refs(source):
            if "${" in ref or ref.endswith(("url", "file", "blob")):
                continue
            if ref.startswith("/static/icons/icon-") and not ref.endswith((".svg", ".png", ".ico")):
                continue
            target = _resolve_asset(ref, source)
            if target is not None and not target.is_file():
                failures.append(f"{name}: missing local asset {ref}")
    return failures


def _build_v8() -> str:
    build_path = V8 / "build.py"
    spec = importlib.util.spec_from_file_location("yuandai_v8_build", build_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {build_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build()


def _normalise_newlines(value: bytes) -> bytes:
    return value.replace(b"\r\n", b"\n")


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()[:12]


def run_checks() -> dict[str, Any]:
    production_missing = _check_files(WEBUI, PRODUCTION_FILES)
    v8_missing = _check_files(V8, V8_FILES)
    kit_missing = _check_files(KIT, KIT_FILES)

    html_source = _read(WEBUI / "index.html") if not production_missing else ""
    css_source = "\n".join(
        _read(WEBUI / name) for name in ("style.css", "flow.css", "light.css") if (WEBUI / name).is_file()
    )
    nav_pages = sorted(set(re.findall(r'<button[^>]+data-view=["\']([^"\']+)', html_source)))
    section_pages = sorted(set(re.findall(r'<section[^>]+id=["\']view-([a-z]+)', html_source)))
    settings_tabs = sorted(set(re.findall(r'data-tab=["\']([^"\']+)', html_source)))
    empty_markers = {
        marker: (
            bool(re.search(rf'id=["\']{re.escape(marker[1:])}["\']', html_source))
            if marker.startswith("#")
            else marker in html_source + css_source
        )
        for marker in EMPTY_MARKERS
    }
    local_asset_failures = _check_production_assets() if not production_missing else []

    generated_matches = False
    generated_hashes = {"checked": None, "built": None}
    generated_error = ""
    if not v8_missing:
        try:
            checked = _normalise_newlines((V8 / "index.html").read_bytes())
            built = _normalise_newlines(_build_v8().encode("utf-8"))
            generated_matches = checked == built
            generated_hashes = {"checked": _sha(checked), "built": _sha(built)}
        except Exception as exc:  # noqa: BLE001
            generated_error = f"{type(exc).__name__}: {exc}"

    checks = [
        {"name": "production files", "ok": not production_missing, "detail": production_missing or "all present"},
        {"name": "v8 source files", "ok": not v8_missing, "detail": v8_missing or "all present"},
        {"name": "alaxee-kit source files", "ok": not kit_missing, "detail": kit_missing or "all present"},
        {"name": "production local assets", "ok": not local_asset_failures,
         "detail": local_asset_failures or "all referenced files present"},
        {"name": "v8 generated index", "ok": generated_matches and not generated_error,
         "detail": generated_error or generated_hashes},
        {"name": "page/nav coverage", "ok": set(nav_pages) == set(section_pages) == set(PAGES),
         "detail": {"nav": nav_pages, "sections": section_pages}},
        {"name": "settings tab coverage", "ok": len(settings_tabs) >= 19,
         "detail": {"count": len(settings_tabs), "tabs": settings_tabs}},
        {"name": "empty-state markers", "ok": all(empty_markers.values()), "detail": empty_markers},
        {"name": "offline v8 references", "ok": not any(
            url.startswith(("http:", "https:")) and "www.w3.org" not in url
            for url in re.findall(r"https?://[^\s'\"`]+", _read(V8 / "index.html"))
        ) if not v8_missing else False, "detail": "no external runtime URL"},
    ]
    return {
        "ok": all(item["ok"] for item in checks),
        "checks": checks,
        "coverage": {
            "pages": list(PAGES),
            "settings_tabs": settings_tabs,
            "empty_markers": list(EMPTY_MARKERS),
            "snapshot_widths": list(SNAPSHOT_WIDTHS),
            "periods": list(PERIODS),
        },
        "sources": {
            "production": [str(Path("yuandai/webui") / name) for name in PRODUCTION_FILES],
            "v8": [str(Path("design/ui/mockups/v8") / name) for name in V8_FILES],
            "kit": [str(Path("design/alaxee-kit") / name) for name in KIT_FILES],
        },
    }


def render_report(result: dict[str, Any]) -> str:
    lines = ["# UI system audit", "", f"结果：{'通过' if result['ok'] else '需处理'}", ""]
    for item in result["checks"]:
        detail = item["detail"]
        if isinstance(detail, (dict, list)):
            detail = json.dumps(detail, ensure_ascii=False, sort_keys=True)
        lines.append(f"- [{'x' if item['ok'] else ' '}] {item['name']}：{detail}")
    coverage = result["coverage"]
    lines += [
        "",
        "## 覆盖范围",
        "",
        f"- 页面：{'、'.join(coverage['pages'])}",
        f"- 设置页签：{len(coverage['settings_tabs'])} 个",
        f"- 空状态标记：{'、'.join(coverage['empty_markers'])}",
        f"- 快照宽度：{', '.join(map(str, coverage['snapshot_widths']))}",
        f"- 天色：{'、'.join(coverage['periods'])}",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print machine-readable output")
    parser.add_argument("--quiet", action="store_true", help="print nothing, only set the exit code")
    args = parser.parse_args()
    result = run_checks()
    if not args.quiet:
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render_report(result), end="")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
