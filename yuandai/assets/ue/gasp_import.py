"""把 GASP（Epic 的 Game Animation Sample）里真人动捕的走路 / 站着动画，一次弄到远黛身上。

同一个文件在两个 UE 项目里各跑一次，自己判断该做哪一半：

1. 在 GASP 项目里跑（导出）：按名字挑出往前走的循环、站着待机、站着的小动作、蹲着待机，
   连同它们的骨架和一个 Manny 网格体，迁移（Migrate）到 KpopGirlRyu 的 Content；
   挑了什么写进 KpopGirlRyu/Saved/yuandai_gasp.json，然后关掉这个编辑器。
2. 在 KpopGirlRyu 里跑（重定向）：读那个清单，给 Manny 和她（关卡里叫 YuanDai 的角色的网格体）
   各建一个 IK Rig、建一个重定向器，批量重定向，放进 /Game/YuanDai/Motions 并改成
   walk / pose_stand / pose_stand_2 / idle_1 / pose_squat……；锁住根骨骼；量走路的速度并设好 walk_rate；保存。
   原来 Motions 里同名一类的旧动画（walk*、idle*、pose_stand*、pose_squat*）先挪到 /Game/YuanDai/OldMotions。

最省事：在远黛目录里运行
    .venv\\Scripts\\python -m yuandai.ue_body gasp "<GASP 项目文件夹>" "<KpopGirlRyu 项目文件夹>"
它会装好这个脚本、在后台无界面地跑 GASP 项目做第 1 步（不开窗口），再让开着的 KpopGirlRyu 跑第 2 步。

手动：GASP 项目里，输出日志下面的 Cmd 输入框：py "<KpopGirlRyu>/Content/Python/gasp_import.py"
     KpopGirlRyu 里（或远黛用 ue_python）：import gasp_import; print(gasp_import.run())

这里没有 UE，没在真机上跑过：类名 / 函数名照 UE 5.6 的 Python 文档写的，报错就把报错原文给我。
"""
from __future__ import annotations

import json
import math
import os
import re
import time

try:
    import unreal  # type: ignore
except ImportError:          # 在 UE 外（测试）只用纯函数
    unreal = None

MOTIONS = "/Game/YuanDai/Motions"
OLD = "/Game/YuanDai/OldMotions"
RETARGET = "/Game/YuanDai/Retarget"
ACTOR = "YuanDai"
TAG = "YuanDaiSource"          # 这个脚本做出来的动画带这个元数据（值 GASP），再跑时认得出是自己的
MANIFEST = "yuandai_gasp.json"
REPORT = "yuandai_gasp_report.txt"
WALK_SPEED = 110.0           # 远黛家里走路：每秒 1.1 米（厘米/秒）
MAX_STAND = 3
MAX_IDLE = 4
MAX_IDLE_SECONDS = 15.0

_PREFIXES = ("a_", "am_", "as_")
# 这些字眼出现在名字里就不要（不是“原地站着 / 往前直走”的循环）
_EXCLUDE = ("additive", "aim", "lean", "turn", "pivot", "start", "stop", "trans", "jump", "fall", "land",
            "run", "jog", "sprint", "strafe", "_ik", "pose", "montage", "mirror", "vault", "traverse",
            "climb", "mantle", "hurdle", "slide", "injur", "hit", "death", "crouch", "spin", "circle",
            "hourglass", "offset", "_lean", "rifle", "pistol", "weapon", "push", "pull")
_IDLE_BREAK = ("break", "fidget", "shift", "look", "var", "bored", "stretch", "scratch", "glance")


# ---------------------------------------------------------------- 纯函数（测试里能跑）

def _low(name: str) -> str:
    return str(name).lower()


def _bad(n: str, allow: tuple = ()) -> bool:
    return any(x in n and x not in allow for x in _EXCLUDE)


def _score(n: str) -> float:
    """名字越“普通”分越高：relaxed（放松，在家里更像）> neutral，女性风格优先，短名字优先（变体少）。"""
    s = 0.0
    if "relaxed" in n:
        s += 3.5
    elif "neutral" in n:
        s += 3
    if "fem" in n or n.startswith("f_") or "_f_" in n.replace("_f_l_", "").replace("_f_r_", ""):
        s += 0.5
    if "stand" in n:
        s += 1
    return s - len(n) / 100.0


def _forward(n: str) -> bool:
    return bool(re.search(r"(_f|_fwd|_forward)$", n))


def pick(names) -> dict:
    """GASP 里所有动画的名字 → 挑哪些：{"walk": [名字], "pose_stand": [...], "idle": [...], "pose_squat": [...]}。"""
    names = sorted({str(x) for x in names})
    low = {x: _low(x) for x in names}
    walk = [x for x in names if "walk" in low[x] and "loop" in low[x] and _forward(low[x]) and not _bad(low[x])]
    if not walk:
        walk = [x for x in names if "walk" in low[x] and ("fwd" in low[x] or _forward(low[x])) and not _bad(low[x])]
    stand = [x for x in names if "idle" in low[x] and "loop" in low[x] and "walk" not in low[x] and not _bad(low[x])]
    if not stand:
        stand = [x for x in names if "idle" in low[x] and "walk" not in low[x] and not _bad(low[x])
                 and not any(k in low[x] for k in _IDLE_BREAK)]
    idle = [x for x in names if "idle" in low[x] and "loop" not in low[x] and "walk" not in low[x]
            and any(k in low[x] for k in _IDLE_BREAK) and not _bad(low[x])]
    squat = [x for x in names if "crouch" in low[x] and "idle" in low[x] and "loop" in low[x]
             and not _bad(low[x], allow=("crouch",))]
    by = lambda lst: sorted(lst, key=lambda x: (-_score(low[x]), x))  # noqa: E731
    return {"walk": by(walk)[:1], "pose_stand": by(stand)[:MAX_STAND],
            "idle": by(idle)[:MAX_IDLE], "pose_squat": by(squat)[:1]}


def targets(chosen: dict) -> dict:
    """挑中的 → 在 Motions 里叫什么：{原名字: 新名字}。"""
    out = {}
    for key, lst in chosen.items():
        for i, name in enumerate(lst):
            if key == "idle":
                out[name] = f"idle_{i + 1}"
            else:
                out[name] = key if i == 0 else f"{key}_{i + 1}"
    return out


def replaced(name: str) -> bool:
    """Motions 里这个旧动画会被 GASP 的替换掉吗（walk*、idle*、pose_stand*、pose_squat*）。"""
    n = _low(name)
    for p in _PREFIXES:
        if n.startswith(p):
            n = n[len(p):]
            break
    return n.startswith(("walk", "idle", "pose_stand", "pose_squat"))


def walk_rate(distance_cm: float, seconds: float, want: float = WALK_SPEED) -> float | None:
    """动画一个循环走了多远、多久 → 播放速度（脚步不打滑）。量出来不像走路（太慢 / 太快）就是 None。"""
    if seconds <= 0:
        return None
    v = distance_cm / seconds
    if not 40.0 <= v <= 400.0:
        return None
    return round(want / v, 3)


def project_dir_of_script(path: str) -> str:
    """脚本在 <项目>/Content/Python/ 里 → <项目>。不在就是空。"""
    d = os.path.dirname(os.path.abspath(path))
    parent = os.path.dirname(d)
    if os.path.basename(d).lower() == "python" and os.path.basename(parent).lower() == "content":
        return os.path.dirname(parent)
    return ""


def same_dir(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.abspath(a)).rstrip("\\/") == \
        os.path.normcase(os.path.abspath(b)).rstrip("\\/")


def _here() -> str:
    try:
        return __file__
    except NameError:        # 被 exec 进来时没有 __file__
        return ""


def target_project() -> str:
    """要把动画放进去的项目（KpopGirlRyu）：环境变量 YD_GASP_TARGET，没有就看这个脚本放在哪个项目里。"""
    return os.environ.get("YD_GASP_TARGET") or project_dir_of_script(_here())


# ---------------------------------------------------------------- UE 里的部分

def _log(lines: list, msg: str) -> None:
    lines.append(msg)
    if unreal is not None:
        unreal.log(f"[远黛 GASP] {msg}")


def _current_project() -> str:
    try:
        return os.path.dirname(os.path.abspath(unreal.Paths.convert_relative_path_to_full(
            unreal.Paths.get_project_file_path())))
    except Exception:  # noqa: BLE001
        return os.path.abspath(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()))


def _registry():
    return unreal.AssetRegistryHelpers.get_asset_registry()


_scanned = False


def _assets_of(cls_name: str, path: str = "/Game"):
    global _scanned
    if not _scanned:                       # 无界面（commandlet）跑时资产表可能还没扫完
        _scanned = True
        reg = _registry()
        for f in ("wait_for_completion", "search_all_assets"):
            try:
                getattr(reg, f)(*(() if f == "wait_for_completion" else (True,)))
                break
            except Exception:  # noqa: BLE001
                continue
    f = unreal.ARFilter(class_paths=[unreal.TopLevelAssetPath("/Script/Engine", cls_name)],
                        package_paths=[path], recursive_paths=True)
    return list(_registry().get_assets(f))


def _obj_path(d) -> str:
    try:
        return str(d.get_soft_object_path().to_string() if hasattr(d.get_soft_object_path(), "to_string")
                   else d.get_soft_object_path())
    except Exception:  # noqa: BLE001
        return f"{d.package_name}.{d.asset_name}"


def _skeleton(asset):
    for f in (lambda: asset.get_skeleton(), lambda: asset.get_editor_property("skeleton")):
        try:
            s = f()
            if s is not None:
                return s
        except Exception:  # noqa: BLE001
            continue
    return None


def _length(anim) -> float:
    for f in (lambda: anim.get_play_length(), lambda: unreal.AnimationLibrary.get_sequence_length(anim)):
        try:
            return float(f())
        except Exception:  # noqa: BLE001
            continue
    return 0.0


def export(target: str) -> dict:
    """（在 GASP 项目里）挑动画，迁移到 target 项目，写清单。"""
    lines: list = []
    anims = _assets_of("AnimSequence")
    by_name = {}
    for d in anims:
        by_name.setdefault(str(d.asset_name), d)
    _log(lines, f"这个项目里有 {len(by_name)} 个动画序列")
    chosen = pick(by_name)
    # 站着的小动作太长的不要（多半是一整段表演）
    keep_idle = []
    for name in chosen["idle"]:
        a = by_name[name].get_asset()
        if _length(a) <= MAX_IDLE_SECONDS:
            keep_idle.append(name)
    chosen["idle"] = keep_idle
    if not chosen["walk"]:
        raise RuntimeError("没找到往前走的循环动画（名字里有 Walk、Loop、结尾 _F）。把这个项目里带 Walk 的动画名字列给我："
                           + ", ".join(sorted(n for n in by_name if "walk" in n.lower())[:40]))
    walk = by_name[chosen["walk"][0]].get_asset()
    skel = _skeleton(walk)
    if skel is None:
        raise RuntimeError(f"读不出 {chosen['walk'][0]} 的骨架")
    # 只要同一个骨架的（换了骨架的动画重定向器对不上）
    for key in ("pose_stand", "idle", "pose_squat"):
        chosen[key] = [n for n in chosen[key]
                       if (s := _skeleton(by_name[n].get_asset())) is not None and s.get_path_name() == skel.get_path_name()]
    mesh = None
    best = -1
    for d in _assets_of("SkeletalMesh"):
        m = d.get_asset()
        s = _skeleton(m)
        if s is None or s.get_path_name() != skel.get_path_name():
            continue
        n = str(d.asset_name).lower()
        score = 3 if "manny" in n else 2 if "mannequin" in n or "uefn" in n else 1
        if "simple" in n or "proxy" in n:
            score -= 1
        if score > best:
            mesh, best = m, score
    if mesh is None:
        raise RuntimeError(f"没找到用骨架 {skel.get_name()} 的网格体（重定向要用它当“源”）")

    packages = sorted({str(by_name[n].package_name) for lst in chosen.values() for n in lst}
                      | {skel.get_outermost().get_name(), mesh.get_outermost().get_name()})
    dest = os.path.join(target, "Content")
    if not os.path.isdir(dest):
        raise RuntimeError(f"目标项目没有 Content 文件夹：{dest}")
    # 必须正好是 Content 文件夹本身（子文件夹 UE 会拒绝：“does not appear to be a game Content folder”），用正斜杠、结尾带 /
    dest = dest.replace("\\", "/").rstrip("/") + "/"
    opts = unreal.MigrationOptions()
    for k, v in (("prompt", False), ("ignore_dependencies", True),
                 ("asset_conflict", unreal.AssetMigrationConflict.SKIP)):
        try:
            opts.set_editor_property(k, v)
        except Exception as e:  # noqa: BLE001
            _log(lines, f"迁移选项 {k} 设不上：{e}")
    unreal.AssetToolsHelpers.get_asset_tools().migrate_packages(packages, dest, opts)
    missing = []
    for p in packages:                    # /Game/A/B → Content/A/B.uasset
        f = os.path.join(target, "Content", *p[len("/Game/"):].split("/")) + ".uasset"
        if not os.path.isfile(f):
            missing.append(p)
    manifest = {
        "from": _current_project(), "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "chosen": {k: [_obj_path(by_name[n]) for n in lst] for k, lst in chosen.items()},
        "names": targets(chosen),
        "skeleton": skel.get_path_name(), "source_mesh": mesh.get_path_name(),
        "packages": packages, "missing_after_migrate": missing,
    }
    saved = os.path.join(target, "Saved")
    os.makedirs(saved, exist_ok=True)
    with open(os.path.join(saved, MANIFEST), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    for k, lst in chosen.items():
        _log(lines, f"{k}: {', '.join(lst) or '（没有）'}")
    _log(lines, f"源网格体：{mesh.get_name()}；迁移了 {len(packages)} 个包到 {dest}"
               + (f"；这些没看到文件：{missing}" if missing else ""))
    return {"ok": not missing, "mode": "export", "lines": lines, "manifest": manifest}


def _her_mesh():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in eas.get_all_level_actors():
        if a.get_actor_label() == ACTOR:
            c = a.get_component_by_class(unreal.SkeletalMeshComponent)
            for f in (lambda: c.get_skeletal_mesh_asset(), lambda: c.get_editor_property("skeletal_mesh")):
                try:
                    m = f()
                    if m is not None:
                        return m
                except Exception:  # noqa: BLE001
                    continue
    return None


def _load(path: str):
    return unreal.EditorAssetLibrary.load_asset(path.split(".")[0] if path.count(".") == 1 else path)


def _get_or_create(name: str, cls, factory):
    eal = unreal.EditorAssetLibrary
    path = f"{RETARGET}/{name}"
    if eal.does_asset_exist(path):
        return eal.load_asset(path), False
    a = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, RETARGET, cls, factory)
    if a is None:
        raise RuntimeError(f"建不了 {path}")
    return a, True


def _ik_rig(name: str, mesh, lines: list):
    rig, new = _get_or_create(name, unreal.IKRigDefinition, unreal.IKRigDefinitionFactory())
    if new:
        c = unreal.IKRigController.get_controller(rig)
        c.set_skeletal_mesh(mesh)
        ok = c.apply_auto_generated_retarget_definition()
        fb = c.apply_auto_fbik()
        _log(lines, f"建了 {name}（{mesh.get_name()}）：自动重定向链 {'有' if ok else '没认出骨架！'}，自动全身 IK {'有' if fb else '没有'}")
    else:
        _log(lines, f"{name} 已经有了，直接用")
    return rig


def _retargeter(src_rig, dst_rig, src_mesh, dst_mesh, lines: list):
    rtg, new = _get_or_create("RTG_YD_GASP_to_Her", unreal.IKRetargeter, unreal.IKRetargetFactory())
    if new:
        c = unreal.IKRetargeterController.get_controller(rtg)
        S, T = unreal.RetargetSourceOrTarget.SOURCE, unreal.RetargetSourceOrTarget.TARGET
        c.set_ik_rig(S, src_rig)
        c.set_ik_rig(T, dst_rig)
        c.set_preview_mesh(S, src_mesh)
        c.set_preview_mesh(T, dst_mesh)
        try:
            c.add_default_ops()
        except Exception as e:  # noqa: BLE001
            _log(lines, f"add_default_ops 不行（老版本没有也正常）：{e}")
        c.auto_map_chains(unreal.AutoMapChainType.FUZZY, True)
        try:
            c.auto_align_all_bones(T)
        except Exception as e:  # noqa: BLE001
            _log(lines, f"自动对齐姿势没做成：{e}")
        _log(lines, "建了重定向器 RTG_YD_GASP_to_Her（自动对应链、对齐姿势）")
    else:
        _log(lines, "重定向器 RTG_YD_GASP_to_Her 已经有了，直接用")
    return rtg


def _root_distance(anim, mesh) -> tuple[float, float] | None:
    """动画从头到（几乎）尾根骨骼在水平面上走了多远（厘米）、用了多久（秒）。"""
    try:
        ape = unreal.AnimPoseExtensions
        opts = unreal.AnimPoseEvaluationOptions()
        try:
            opts.set_editor_property("optional_skeletal_mesh", mesh)
        except Exception:  # noqa: BLE001
            pass
        length = _length(anim)

        def at(t):
            r = ape.get_anim_pose_at_time(anim, t, opts)
            if isinstance(r, tuple):
                r = next((x for x in r if type(x).__name__ == "AnimPose"), r[-1])
            return ape.get_bone_pose(r, "root", unreal.AnimPoseSpaces.WORLD).translation

        end = max(0.0, length - 1e-3)       # 正好在结尾有的版本会绕回第一帧
        a, b = at(0.0), at(end)
        return math.hypot(b.x - a.x, b.y - a.y), end
    except Exception:  # noqa: BLE001
        return None


def _set_root_lock(anim, lines: list) -> bool:
    for prop in ("force_root_lock", "b_force_root_lock"):
        try:
            anim.set_editor_property(prop, True)
            return True
        except Exception:  # noqa: BLE001
            continue
    _log(lines, f"{anim.get_name()}：根骨骼锁（Force Root Lock）设不上，要在动画的资产详情里手动勾")
    return False


def _is_ours(asset) -> bool:
    try:
        return unreal.EditorAssetLibrary.get_metadata_tag(asset, TAG) == "GASP"
    except Exception:  # noqa: BLE001
        return False


def _move_old(path: str, name: str, lines: list) -> None:
    eal = unreal.EditorAssetLibrary
    dst = f"{OLD}/{name}"
    if eal.does_asset_exist(dst):
        dst = f"{OLD}/{name}_{int(time.time())}"
    if eal.rename_asset(path, dst):
        _log(lines, f"旧的 {name} 挪到了 {OLD}")
    else:
        raise RuntimeError(f"旧的 {name} 挪不走（{path} → {dst}），为了不覆盖它先停下")


def _param_names(fn) -> list:
    """函数的参数名。UE 自带的函数 inspect 读不出来，就从说明文字第一行
    “duplicate_and_retarget(assets_to_retarget, source_mesh, ...) -> Array[AssetData]” 里抠。"""
    try:
        import inspect
        ps = inspect.signature(fn).parameters.values()
        named = [x.name for x in ps if x.kind not in (x.VAR_POSITIONAL, x.VAR_KEYWORD)]
        if named:
            return named
    except (TypeError, ValueError):
        pass
    m = re.search(r"duplicate_and_retarget\((.*?)\)\s*(?:->|$)", getattr(fn, "__doc__", "") or "", re.S | re.M)
    if not m:
        return []
    names = []
    for part in m.group(1).split(","):
        n = re.split(r"[:=]", part.strip(), maxsplit=1)[0].strip()
        if re.fullmatch(r"[A-Za-z_]\w*", n) and n not in ("self", "cls"):
            names.append(n)
    return names


def _duplicate_and_retarget(datas, src, dst, rtg, prefix: str, lines: list):
    """批量重定向。各版本 UE 的参数不一样：5.8 多了 target_path（放到哪个文件夹），以前按位置传的
    “是否带上引用的资产 False”被当成了 target_path 报错。所以按参数名传：认识的名字给值，其余用默认。"""
    fn = unreal.IKRetargetBatchOperation.duplicate_and_retarget
    names = _param_names(fn)
    known = {
        "assets_to_retarget": datas, "source_mesh": src, "target_mesh": dst,
        "ik_retarget_asset": rtg, "retarget_asset": rtg, "ik_retargeter": rtg,
        "search": "", "replace": "", "prefix": prefix, "suffix": "",
        "include_referenced_assets": False, "b_include_referenced_assets": False,
    }
    tries = []
    if names:
        kw = {n: known[n] for n in names if n in known}
        path_args = [n for n in names if "path" in n or "folder" in n]
        if path_args:
            # 先空着（和源动画放一起），不行再直接放到 Motions
            for folder in ("", MOTIONS):
                tries.append(("参数名：" + ", ".join(names) + f"；{path_args[0]}={folder!r}",
                              lambda f=folder: fn(**kw, **{p: f for p in path_args})))
        else:
            tries.append(("参数名：" + ", ".join(names), lambda: fn(**kw)))
    # 读不出参数名时按位置试：老版本（9 个）→ 5.8（target_path 插在最后一个之前或之后）
    base = [datas, src, dst, rtg, "", "", prefix, ""]
    tries += [("按位置（老版本）", lambda: fn(*base, False)),
              ("按位置（带 target_path，在后）", lambda: fn(*base, False, "")),
              ("按位置（带 target_path，在前）", lambda: fn(*base, "", False))]
    errors = []
    for how, call in tries:
        try:
            made = list(call() or [])
        except TypeError as e:          # 参数不对：换下一种
            errors.append(f"{how}：{str(e).splitlines()[0]}")
            continue
        if made:
            _log(lines, f"重定向调用方式：{how}")
            return made
        errors.append(f"{how}：没有出结果")
    raise RuntimeError("批量重定向（IKRetargetBatchOperation.duplicate_and_retarget）各种方式都没成功：\n  "
                       + "\n  ".join(errors) + f"\n  这个 UE 的参数说明：{(getattr(fn, '__doc__', '') or '').strip()[:400]}")


def retarget(project: str) -> dict:
    """（在 KpopGirlRyu 里）按清单重定向、改名、锁根骨骼、设走路速度、保存。"""
    lines: list = []
    eal = unreal.EditorAssetLibrary
    path = os.path.join(project, "Saved", MANIFEST)
    if not os.path.isfile(path):
        raise RuntimeError(f"没有 {path}：先在 GASP 项目里跑一次这个脚本（导出）")
    with open(path, encoding="utf-8") as f:
        man = json.load(f)
    try:
        folders = sorted({p.rsplit("/", 1)[0] for p in man["packages"]})
        _registry().scan_paths_synchronous(folders, True)
    except Exception as e:  # noqa: BLE001
        _log(lines, f"重新扫描文件夹没做成（一般不影响）：{e}")
    src_mesh = _load(man["source_mesh"])
    her = _her_mesh()
    if src_mesh is None:
        raise RuntimeError(f"读不了源网格体 {man['source_mesh']}（迁移没成功？）")
    if her is None:
        raise RuntimeError(f"关卡里没有叫 {ACTOR} 的角色，或者读不出她的网格体（先打开 YuanDai_Home 关卡）")
    _log(lines, f"源：{src_mesh.get_name()}；她：{her.get_name()}（骨架 {_skeleton(her).get_name() if _skeleton(her) else '?'}）")

    src_rig = _ik_rig("IK_YD_GASP", src_mesh, lines)
    dst_rig = _ik_rig("IK_YD_Her", her, lines)
    rtg = _retargeter(src_rig, dst_rig, src_mesh, her, lines)

    names: dict = man["names"]
    sources = []
    for lst in man["chosen"].values():
        for p in lst:
            a = _load(p)
            if a is None:
                _log(lines, f"读不了 {p}，跳过")
                continue
            sources.append(a)
    if not sources:
        raise RuntimeError("清单里的动画一个都读不了（迁移没成功？看 Saved/yuandai_gasp.json 里的 missing_after_migrate）")

    # 旧的同类动画挪开（不删）；上一次这个脚本做的（带 GASP 标记）删掉重做
    if eal.does_directory_exist(MOTIONS):
        for p in eal.list_assets(MOTIONS, True, False):
            n = p.split(".")[-1]
            if not replaced(n):
                continue
            if _is_ours(eal.load_asset(p.split(".")[0])):
                eal.delete_asset(p.split(".")[0])
            else:
                _move_old(p.split(".")[0], n, lines)
    eal.make_directory(MOTIONS)

    prefix = "YDR_"
    datas = [eal.find_asset_data(a.get_path_name()) for a in sources]
    made = _duplicate_and_retarget(datas, src_mesh, her, rtg, prefix, lines)
    made_by = {str(d.asset_name): d for d in made}
    _log(lines, f"重定向出 {len(made_by)} 个动画")

    out, rate = {}, None
    for a in sources:
        orig = a.get_name()
        new = names.get(orig)
        d = made_by.get(prefix + orig)
        if not new or d is None:
            _log(lines, f"{orig} 没有重定向结果，跳过")
            continue
        dst = f"{MOTIONS}/{new}"
        if eal.does_asset_exist(dst):           # 正常不会有（上面挪走了）；有就挪开，不覆盖
            _move_old(dst, new, lines)
        if not eal.rename_asset(str(d.package_name), dst):
            _log(lines, f"{orig} 改名成 {new} 没成功")
            continue
        anim = eal.load_asset(dst)
        if new == "walk":
            got = _root_distance(anim, her)
            dist, span = got if got else (None, _length(anim))
            rate = walk_rate(dist or 0.0, span)
            _log(lines, f"walk：{span:.2f} 秒走 {round(dist) if dist is not None else '?'} 厘米"
                        + (f" → walk_rate={rate}" if rate else "（量不出来，walk_rate 不改）"))
        _set_root_lock(anim, lines)
        try:
            eal.set_metadata_tag(anim, TAG, "GASP")
        except Exception:  # noqa: BLE001
            pass
        eal.save_loaded_asset(anim)
        out[new] = orig
    for name in ("IK_YD_GASP", "IK_YD_Her", "RTG_YD_GASP_to_Her"):
        try:
            eal.save_asset(f"{RETARGET}/{name}")
        except Exception:  # noqa: BLE001
            pass
    if eal.does_directory_exist(OLD):
        eal.save_directory(OLD, True, True)
    if rate:
        try:
            import yuandai_body  # type: ignore
            yuandai_body.configure(walk_rate=rate)
            _log(lines, f"设好了 walk_rate={rate}")
        except Exception as e:  # noqa: BLE001
            _log(lines, f"walk_rate 没设上（{e}）：在 UE 里运行 import yuandai_body; yuandai_body.configure(walk_rate={rate})")
    for new, orig in sorted(out.items()):
        _log(lines, f"{new} ← {orig}")
    missing = [k for k in ("walk", "pose_stand") if k not in out]
    if missing:
        _log(lines, f"缺：{missing}")
    _log(lines, "好了：点 运行，看她从一个房间走到另一个房间是不是在迈步走、脚不打滑，到了以后站着有没有自然的小动作。")
    return {"ok": not missing, "mode": "retarget", "lines": lines, "motions": out, "walk_rate": rate}


def run() -> str:
    """自己判断在哪个项目里，做对应的一半；返回给人看的结果，也写进 <项目>/Saved/yuandai_gasp_report.txt。"""
    if unreal is None:
        raise RuntimeError("要在 UE 编辑器里运行")
    here = _current_project()
    target = target_project()
    try:
        if target and not same_dir(here, target):
            res = export(target)
        else:
            res = retarget(here)
        text = ("成功" if res["ok"] else "做完了，但有问题") + "\n" + "\n".join(res["lines"])
    except Exception as e:  # noqa: BLE001
        res = {"ok": False}
        text = f"出错了：{type(e).__name__}: {e}"
        unreal.log_error(f"[远黛 GASP] {text}")
    try:
        saved = os.path.join(here, "Saved")
        os.makedirs(saved, exist_ok=True)
        with open(os.path.join(saved, REPORT), "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass
    if target and not same_dir(here, target) and os.environ.get("YD_GASP_QUIT") == "1":
        unreal.SystemLibrary.quit_editor()       # 被 ue_body gasp 打开的 GASP 编辑器：做完自己关
    return text


# 无界面跑（ue_body gasp 用 -run=pythonscript）时由环境变量触发；在编辑器里 import 不会自己跑
if unreal is not None and (__name__ == "__main__" or os.environ.get("YD_GASP_AUTORUN") == "1"):
    print(run())
