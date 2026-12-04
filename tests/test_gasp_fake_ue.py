"""GASP 脚本的两半在一个假的 unreal 模块上从头跑到尾（抓拼写错误和流程问题；真 UE 的行为以真机为准）。"""
from __future__ import annotations

import importlib.util
import json
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Obj:
    def __init__(self, path, **props):
        self.path, self.props = path, dict(props)

    def get_path_name(self):
        return self.path

    def get_name(self):
        return self.path.rsplit(".", 1)[-1]

    def get_outermost(self):
        return types.SimpleNamespace(get_name=lambda: self.path.split(".")[0])

    def get_editor_property(self, k):
        return self.props[k]

    def set_editor_property(self, k, v):
        self.props[k] = v


class Anim(Obj):
    def get_play_length(self):
        return self.props.get("length", 1.0)

    def get_skeleton(self):
        return self.props["skeleton"]


def make_fake(tmp: Path, project: Path, assets: dict, actor_mesh=None):
    u = types.ModuleType("unreal")
    logs = []
    u.log = u.log_error = u.log_warning = logs.append

    class Paths:
        get_project_file_path = staticmethod(lambda: str(next(project.glob("*.uproject"))))
        convert_relative_path_to_full = staticmethod(lambda p: p)
        project_dir = staticmethod(lambda: str(project))
    u.Paths = Paths

    class AD:
        def __init__(self, path):
            self.package_name, self.asset_name = path.split(".")[0], path.rsplit(".", 1)[-1]
            self._p = path

        def get_asset(self):
            return assets[self._p]

        def get_soft_object_path(self):
            return self._p

    class Reg:
        def get_assets(self, f):
            cls = f.class_paths[0]
            want = {"AnimSequence": "Anim"}.get(cls, cls)
            return [AD(p) for p, a in list(assets.items()) if type(a).__name__ == want]

        def scan_paths_synchronous(self, *a):
            pass
    u.AssetRegistryHelpers = types.SimpleNamespace(get_asset_registry=lambda: Reg())
    u.ARFilter = lambda **k: types.SimpleNamespace(**k)
    u.TopLevelAssetPath = lambda pkg, name: name
    migrated = []

    class Tools:
        def migrate_packages(self, pkgs, dest, opts):
            assert dest.endswith("/Content/") and "\\" not in dest       # UE 只认 Content 文件夹本身
            migrated.extend(pkgs)
            for p in pkgs:
                f = Path(dest, *p[len("/Game/"):].split("/"))
                f = f.with_name(f.name + ".uasset")
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("", encoding="utf-8")

        def create_asset(self, name, path, cls, factory):
            a = cls(f"{path}/{name}.{name}")
            assets[a.path] = a
            return a
    u.AssetToolsHelpers = types.SimpleNamespace(get_asset_tools=lambda: Tools())

    class MigrationOptions(Obj):
        def __init__(self):
            super().__init__("opts")
    u.MigrationOptions = MigrationOptions
    u.AssetMigrationConflict = types.SimpleNamespace(SKIP="skip")
    u.SystemLibrary = types.SimpleNamespace(quit_editor=lambda: logs.append("QUIT"))

    def find(path):
        p = path if "." in path.rsplit("/", 1)[-1] else f"{path}.{path.rsplit('/', 1)[-1]}"
        return p if p in assets else None

    class EAL:
        @staticmethod
        def load_asset(path):
            p = find(path)
            return assets[p] if p else None

        does_asset_exist = staticmethod(lambda path: find(path) is not None)
        does_directory_exist = staticmethod(lambda d: any(p.startswith(d + "/") for p in assets))
        make_directory = staticmethod(lambda d: True)

        @staticmethod
        def list_assets(d, recursive, folders):
            return [p for p in assets if p.startswith(d + "/")]

        @staticmethod
        def rename_asset(src, dst):
            p = find(src)
            a = assets.pop(p)
            a.path = f"{dst}.{dst.rsplit('/', 1)[-1]}"
            assets[a.path] = a
            return True

        @staticmethod
        def delete_asset(path):
            assets.pop(find(path))
            return True

        find_asset_data = staticmethod(lambda path: AD(find(path)))
        get_metadata_tag = staticmethod(lambda a, tag: a.props.get("meta_" + tag, ""))
        set_metadata_tag = staticmethod(lambda a, tag, v: a.props.__setitem__("meta_" + tag, v))
        save_loaded_asset = staticmethod(lambda a: True)
        save_asset = staticmethod(lambda p: True)
        save_directory = staticmethod(lambda *a: True)
    u.EditorAssetLibrary = EAL

    class Comp:
        def get_skeletal_mesh_asset(self):
            return actor_mesh

    class Actor:
        get_actor_label = staticmethod(lambda: "YuanDai")
        get_component_by_class = staticmethod(lambda c: Comp())
    u.get_editor_subsystem = lambda c: types.SimpleNamespace(get_all_level_actors=lambda: [Actor()])
    u.EditorActorSubsystem = u.SkeletalMeshComponent = object

    class IKRigDefinition(Obj):
        pass

    class IKRetargeter(Obj):
        pass
    u.IKRigDefinition, u.IKRetargeter = IKRigDefinition, IKRetargeter
    u.IKRigDefinitionFactory = u.IKRetargetFactory = lambda: None
    calls = []

    class RigC:
        def __init__(self, rig):
            self.rig = rig

        def set_skeletal_mesh(self, m):
            calls.append(("rig_mesh", self.rig.get_name(), m.get_name()))

        apply_auto_generated_retarget_definition = lambda self: True  # noqa: E731
        apply_auto_fbik = lambda self: True  # noqa: E731
    u.IKRigController = types.SimpleNamespace(get_controller=RigC)

    class RtgC:
        def __getattr__(self, name):
            return lambda *a: calls.append((name,) + a)
    u.IKRetargeterController = types.SimpleNamespace(get_controller=lambda r: RtgC())
    u.RetargetSourceOrTarget = types.SimpleNamespace(SOURCE="S", TARGET="T")
    u.AutoMapChainType = types.SimpleNamespace(FUZZY="fuzzy")

    def dup(datas, src, dst, rtg, search, replace, prefix, suffix, inc):
        out = []
        for d in datas:
            a = assets[d._p]
            folder = d.package_name.rsplit("/", 1)[0]
            new = Anim(f"{folder}/{prefix}{d.asset_name}.{prefix}{d.asset_name}",
                       skeleton=dst.props["skeleton"], length=a.props.get("length", 1.0), root=a.props.get("root"))
            assets[new.path] = new
            out.append(AD(new.path))
        return out
    u.IKRetargetBatchOperation = types.SimpleNamespace(duplicate_and_retarget=dup)
    u.AnimationLibrary = types.SimpleNamespace(get_sequence_length=lambda a: a.get_play_length())

    class Pose:
        def __init__(self, a, t):
            self.a, self.t = a, t

    def bone_pose(pose, bone, space):
        speed = pose.a.props.get("root") or 0.0
        return types.SimpleNamespace(translation=types.SimpleNamespace(x=0.0, y=speed * pose.t, z=0.0))
    u.AnimPoseExtensions = types.SimpleNamespace(get_anim_pose_at_time=lambda a, t, o: Pose(a, t),
                                                 get_bone_pose=bone_pose)
    u.AnimPoseEvaluationOptions = lambda: Obj("o")
    u.AnimPoseSpaces = types.SimpleNamespace(WORLD="w")
    u.AnimSequence = Anim
    return u, logs, migrated, calls


def _load(fake):
    spec = importlib.util.spec_from_file_location("gasp_import_fake", ROOT / "yuandai/assets/ue/gasp_import.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.unreal = fake
    return m


def _proj(root: Path, name: str) -> Path:
    d = root / name
    (d / "Content").mkdir(parents=True)
    (d / f"{name}.uproject").write_text("{}", encoding="utf-8")
    return d


class SkeletalMesh(Obj):
    pass


class Dup58:
    """UE 5.8 的样子：inspect 读不出参数，只有说明文字；多了 target_path（字符串），传 bool 就报错。"""
    __doc__ = ('X.duplicate_and_retarget(assets_to_retarget, source_mesh, target_mesh, ik_retarget_asset, '
               'search="", replace="", prefix="", suffix="", target_path="", include_referenced_assets=True) '
               '-> Array[AssetData]')
    NAMES = ["assets_to_retarget", "source_mesh", "target_mesh", "ik_retarget_asset", "search", "replace",
             "prefix", "suffix", "target_path", "include_referenced_assets"]

    def __init__(self, old):
        self.old, self.calls = old, []

    def __call__(self, *a, **k):
        v = dict(zip(self.NAMES, a))
        v.update(k)
        self.calls.append(v)
        if not isinstance(v.get("target_path", ""), str):
            raise TypeError("IKRetargetBatchOperation: Failed to convert parameter 'target_path'\n"
                            "  TypeError: Nativize: Cannot nativize 'bool' as 'String'")
        return self.old(v["assets_to_retarget"], v["source_mesh"], v["target_mesh"], v["ik_retarget_asset"],
                        v.get("search", ""), v.get("replace", ""), v.get("prefix", ""), v.get("suffix", ""),
                        v.get("include_referenced_assets", True))


def test_param_names_from_ue_doc():
    m = _load(types.SimpleNamespace())
    assert m._param_names(Dup58(None)) == Dup58.NAMES


@pytest.mark.parametrize("ue58", [False, True])
def test_export_then_retarget_end_to_end(tmp_path, monkeypatch, ue58):
    gasp, kpop = _proj(tmp_path, "GASP"), _proj(tmp_path, "KpopGirlRyu")
    manny_skel = Obj("/Game/Characters/Mannequins/SK_Mannequin.SK_Mannequin")
    A = "/Game/Characters/UEFN_Mannequin/Animations/"
    g_assets = {
        A + "M_Neutral_Walk_Loop_F.M_Neutral_Walk_Loop_F": Anim("", skeleton=manny_skel, length=1.2, root=150.0),
        A + "M_Neutral_Run_Loop_F.M_Neutral_Run_Loop_F": Anim("", skeleton=manny_skel),
        A + "M_Neutral_Stand_Idle_Loop.M_Neutral_Stand_Idle_Loop": Anim("", skeleton=manny_skel, length=6.0),
        A + "M_Neutral_Stand_Idle_Break_01.M_Neutral_Stand_Idle_Break_01": Anim("", skeleton=manny_skel, length=4.0),
        A + "M_Neutral_Stand_Idle_Break_02.M_Neutral_Stand_Idle_Break_02": Anim("", skeleton=manny_skel, length=40.0),
        A + "M_Neutral_Crouch_Idle_Loop.M_Neutral_Crouch_Idle_Loop": Anim("", skeleton=manny_skel, length=3.0),
        "/Game/Characters/Mannequins/SKM_Manny.SKM_Manny": SkeletalMesh("", skeleton=manny_skel),
        "/Game/Characters/Mannequins/SKM_Quinn_Simple.SKM_Quinn_Simple": SkeletalMesh("", skeleton=manny_skel),
    }
    for p, a in g_assets.items():
        a.path = p
    fake, logs, migrated, _ = make_fake(tmp_path, gasp, g_assets)
    m = _load(fake)
    monkeypatch.setenv("YD_GASP_TARGET", str(kpop))
    text = m.run()
    assert text.startswith("成功"), text
    assert "QUIT" not in logs
    man = json.loads((kpop / "Saved" / "yuandai_gasp.json").read_text(encoding="utf-8"))
    assert man["source_mesh"].endswith("SKM_Manny")
    assert man["names"] == {"M_Neutral_Walk_Loop_F": "walk", "M_Neutral_Stand_Idle_Loop": "pose_stand",
                            "M_Neutral_Stand_Idle_Break_01": "idle_1", "M_Neutral_Crouch_Idle_Loop": "pose_squat"}
    assert "/Game/Characters/Mannequins/SK_Mannequin" in migrated
    assert not any("Run" in p or "Break_02" in p for p in migrated)
    assert (gasp / "Saved" / "yuandai_gasp_report.txt").is_file()

    # 第 2 步：她的项目里有迁过来的资产、她自己、旧的 Mixamo walk 和一个挥手
    ryu_skel = Obj("/Game/KPOP_RYU/UE4_Mannequin_Skeleton.UE4_Mannequin_Skeleton")
    her = SkeletalMesh("/Game/KPOP_RYU/SK_RYU_LINGERIE.SK_RYU_LINGERIE", skeleton=ryu_skel)
    k_assets = {p: a for p, a in g_assets.items() if p.split(".")[0] in man["packages"]}
    k_assets[her.path] = her
    for old in ("walk", "wave_01"):
        k_assets[f"/Game/YuanDai/Motions/{old}.{old}"] = Anim(f"/Game/YuanDai/Motions/{old}.{old}", skeleton=ryu_skel)
    monkeypatch.delenv("YD_GASP_TARGET")
    fake2, logs2, _, calls = make_fake(tmp_path, kpop, k_assets, actor_mesh=her)
    if ue58:
        dup58 = Dup58(fake2.IKRetargetBatchOperation.duplicate_and_retarget)
        fake2.IKRetargetBatchOperation = types.SimpleNamespace(duplicate_and_retarget=dup58)
    m2 = _load(fake2)
    monkeypatch.setattr(m2, "target_project", lambda: str(kpop))
    configured = {}
    yb = types.ModuleType("yuandai_body")
    yb.configure = lambda **k: configured.update(k)
    monkeypatch.setitem(__import__("sys").modules, "yuandai_body", yb)
    text2 = m2.run()
    assert text2.startswith("成功"), text2
    motions = sorted(p.split(".")[-1] for p in k_assets if p.startswith("/Game/YuanDai/Motions/"))
    assert motions == ["idle_1", "pose_squat", "pose_stand", "walk", "wave_01"]
    assert "/Game/YuanDai/OldMotions/walk.walk" in k_assets            # 旧的挪开了，没删
    assert k_assets["/Game/YuanDai/Motions/walk.walk"].props["force_root_lock"] is True
    assert k_assets["/Game/YuanDai/Motions/walk.walk"].props["skeleton"] is ryu_skel
    assert configured["walk_rate"] == round(110 / 150, 3)
    assert ("auto_map_chains", "fuzzy", True) in calls
    assert "QUIT" not in logs2
    if ue58:   # 按名字传：一次就对，target_path 是字符串，没带引用的资产
        assert len(dup58.calls) == 1 and dup58.calls[0]["target_path"] == ""
        assert dup58.calls[0]["include_referenced_assets"] is False

    # 再跑一次：IK Rig / 重定向器直接用已有的，结果一样
    text3 = m2.run()
    assert text3.startswith("成功"), text3
    assert sorted(p.split(".")[-1] for p in k_assets if p.startswith("/Game/YuanDai/Motions/")) == motions
    assert sorted(p for p in k_assets if p.startswith("/Game/YuanDai/OldMotions/")) == \
        ["/Game/YuanDai/OldMotions/walk.walk"]                          # 自己做的没被当成旧的挪走
    assert "已经有了" in text3
