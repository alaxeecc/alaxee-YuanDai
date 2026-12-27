from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import batch_verify as bv


def _test_env(**overrides: str) -> dict[str, str]:
    # Fixture safety must not depend on the production filter under test.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(overrides)
    return env


def _run_git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = _test_env(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                    GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                          encoding="utf-8", check=check, env=env)


def _git(repo: Path, *args: str) -> str:
    return _run_git(repo, *args).stdout.strip()


def _make_dir_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        bv._create_junction(link, target)
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    (r / "base.txt").write_text("base\n", encoding="utf-8")
    _git(r, "add", "base.txt")
    _git(r, "commit", "-q", "-m", "base")
    base = _git(r, "rev-parse", "HEAD")
    _git(r, "switch", "-q", "-c", "main2")
    (r / "main.txt").write_text("main\n", encoding="utf-8")
    _git(r, "add", "main.txt")
    _git(r, "commit", "-q", "-m", "main")
    main = _git(r, "rev-parse", "HEAD")
    _git(r, "switch", "-q", "-c", "pr", base)
    (r / "pr.txt").write_text("pr\n", encoding="utf-8")
    _git(r, "add", "pr.txt")
    _git(r, "commit", "-q", "-m", "pr")
    pr = _git(r, "rev-parse", "HEAD")
    return r, main, pr


def test_fixture_git_add_leaves_callers_index_untouched(tmp_path, monkeypatch):
    caller, target = tmp_path / "caller", tmp_path / "target"
    for path in (caller, target):
        path.mkdir()
        _git(path, "init", "-q")
    (caller / "keep.txt").write_text("already staged\n", encoding="utf-8")
    _git(caller, "add", "keep.txt")
    index = caller / ".git" / "index"
    before = index.read_bytes()
    (target / "base.txt").write_text("fixture\n", encoding="utf-8")
    with monkeypatch.context() as env:
        env.setenv("GIT_INDEX_FILE", str(index))
        _git(target, "add", "base.txt")
    assert index.read_bytes() == before
    assert _git(caller, "ls-files") == "keep.txt"
    assert _git(target, "ls-files") == "base.txt"


@pytest.mark.parametrize("object_format", ["sha1", "sha256"])
def test_materialize_preserves_source_git_object_format(tmp_path, object_format):
    repo = tmp_path / f"repo-{object_format}"
    repo.mkdir()
    init = _run_git(repo, "init", "-q", f"--object-format={object_format}", check=False)
    if init.returncode:
        pytest.skip(f"installed Git cannot initialize {object_format}: {init.stderr.strip()}")
    (repo / "fixture.txt").write_text("format-safe\n", encoding="utf-8")
    _git(repo, "add", "fixture.txt")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "fixture")
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    out = tmp_path / f"out-{object_format}"
    bv.materialize_tree(tree, out, repo=repo)
    assert (out / "fixture.txt").read_text(encoding="utf-8") == "format-safe\n"
    assert _git(out, "rev-parse", "--show-object-format") == object_format


def test_materialize_overrides_configured_default_object_format(repo, tmp_path, monkeypatch):
    r, main, _pr = repo
    real_git = bv._git

    def git_with_sha256_default(args, **kwargs):
        env = {**kwargs.pop("env", {}), "GIT_CONFIG_COUNT": "1",
               "GIT_CONFIG_KEY_0": "init.defaultObjectFormat",
               "GIT_CONFIG_VALUE_0": "sha256"}
        return real_git(args, env=env, **kwargs)

    monkeypatch.setattr(bv, "_git", git_with_sha256_default)
    out = tmp_path / "configured-output"
    bv.materialize_tree(main, out, repo=r)
    assert (out / "main.txt").read_text(encoding="utf-8") == "main\n"
    assert _git(out, "rev-parse", "--show-object-format") == "sha1"


def test_combine_and_materialize_do_not_touch_worktree(repo, tmp_path):
    r, main, pr = repo
    tree, steps = bv.combine_trees(main, [pr], repo=r)
    assert steps[-1]["tree"] == tree
    assert _git(r, "status", "--porcelain") == ""
    out = tmp_path / "out"
    bv.materialize_tree(tree, out, repo=r)
    assert (out / "base.txt").read_text(encoding="utf-8") == "base\n"
    assert (out / "main.txt").read_text(encoding="utf-8") == "main\n"
    assert (out / "pr.txt").read_text(encoding="utf-8") == "pr\n"


def test_combine_reports_conflict(repo, tmp_path):
    r, main, _pr = repo
    _git(r, "switch", "-q", "main2")
    (r / "base.txt").write_text("changed by main\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "main change")
    main = _git(r, "rev-parse", "HEAD")
    _git(r, "switch", "-q", "-c", "conflict", "pr")
    (r / "base.txt").write_text("changed by pr\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "pr change")
    pr = _git(r, "rev-parse", "HEAD")
    with pytest.raises(SystemExit, match="合并预演冲突"):
        bv.combine_trees(main, [pr], repo=r)


def test_dependent_prs_match_sequential_squash_conflict(repo):
    r, _main, _ = repo
    base = _git(r, "rev-parse", "main")
    _git(r, "switch", "-c", "dependent-pr-1", base)
    shared = r / "base.txt"
    shared.write_text("change by first PR\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "first PR")
    pr1 = _git(r, "rev-parse", "HEAD")
    shared.write_text("change by second PR\n", encoding="utf-8")
    _git(r, "commit", "-q", "-am", "second PR")
    pr2 = _git(r, "rev-parse", "HEAD")

    first_tree = bv.combine_trees(base, [pr1], repo=r)[0]
    first_squash = _git(r, "commit-tree", first_tree, "-p", base, "-m", "squash PR1")
    actual = _run_git(r, "merge-tree", "--write-tree", first_squash, pr2, check=False)
    assert actual.returncode == 1, "顺序 squash 后 PR2 修改同一行应真实冲突"
    # GitHub squash merge leaves PR1's head out of main ancestry; PR2 therefore
    # merges against the original base and conflicts on the same edited line.
    with pytest.raises(SystemExit, match="合并预演冲突"):
        bv.combine_trees(base, [pr1, pr2], repo=r)


def test_dependent_prs_without_conflict_match_sequential_squash(repo):
    r, _main, _ = repo
    base = _git(r, "rev-parse", "main")
    _git(r, "switch", "-c", "dependent-ok-1", base)
    (r / "first.txt").write_text("first\n", encoding="utf-8")
    _git(r, "add", "first.txt")
    _git(r, "commit", "-q", "-m", "first PR")
    pr1 = _git(r, "rev-parse", "HEAD")
    (r / "second.txt").write_text("second\n", encoding="utf-8")
    _git(r, "add", "second.txt")
    _git(r, "commit", "-q", "-m", "second PR")
    pr2 = _git(r, "rev-parse", "HEAD")

    predicted, _ = bv.combine_trees(base, [pr1, pr2], repo=r)
    first_squash = _git(r, "commit-tree", bv.combine_trees(base, [pr1], repo=r)[0],
                        "-p", base, "-m", "squash first")
    actual = _git(r, "merge-tree", "--write-tree", first_squash, pr2).splitlines()[0].strip()
    assert predicted == actual


def test_materialize_validates_all_dependencies_before_creating_output(repo, tmp_path):
    r, main, _pr = repo
    source = tmp_path / "valid venv"
    scripts = source / ("Scripts" if os.name == "nt" else "bin")
    scripts.mkdir(parents=True)
    out = tmp_path / "not-created"
    with pytest.raises(SystemExit, match="找不到 node_modules"):
        bv.materialize_tree(main, out, venv_from=str(source),
                            node_modules_from=str(tmp_path / "missing"), repo=r)
    assert not out.exists()
    assert scripts.is_dir()


@pytest.mark.parametrize("failed_step", ["init", "read-tree", "checkout-index", "venv-link", "node-modules-copy"])
def test_materialize_rolls_back_every_failure(repo, tmp_path, monkeypatch, failed_step):
    r, main, _pr = repo
    out = tmp_path / "output & checks"
    source = tmp_path / "R&D venv"
    (source / ("Scripts" if os.name == "nt" else "bin")).mkdir(parents=True)
    node_root = tmp_path / "source modules"
    node_modules = node_root / "node_modules"
    node_modules.mkdir(parents=True)
    (node_modules / "pkg.js").write_text("pkg", encoding="utf-8")
    real_git = bv._git
    expected = SystemExit
    message = f"simulated {failed_step} failure"

    if failed_step == "venv-link":
        expected = OSError
        message = "simulated link failure"

        def fail_link(_out, _src):
            raise OSError(message)

        monkeypatch.setattr(bv, "_link_venv", fail_link)
    elif failed_step == "node-modules-copy":
        expected = OSError
        message = "simulated copy failure"

        def fail_copy(destination, _source):
            partial = destination / "tests" / "e2e" / "node_modules"
            partial.mkdir(parents=True, exist_ok=True)
            (partial / "partial.txt").write_text("partial", encoding="utf-8")
            raise OSError(message)

        monkeypatch.setattr(bv, "_copy_node_modules", fail_copy)
    else:
        def fail_git(args, **kwargs):
            if args and args[0] == failed_step:
                if failed_step == "checkout-index":
                    real_git(args, **kwargs)
                    readonly = kwargs["cwd"] / "readonly.txt"
                    readonly.write_text("readonly", encoding="utf-8")
                    os.chmod(readonly, 0o444)
                raise SystemExit(message)
            return real_git(args, **kwargs)

        monkeypatch.setattr(bv, "_git", fail_git)

    with pytest.raises(expected, match=message):
        bv.materialize_tree(main, out, venv_from=str(source),
                            node_modules_from=str(node_root), repo=r)
    assert not out.exists()
    assert len(list(tmp_path.glob(".output & checks.materialize-*"))) == 1
    assert (source / ("Scripts" if os.name == "nt" else "bin")).is_dir()
    assert (node_modules / "pkg.js").read_text(encoding="utf-8") == "pkg"


def test_materialize_rejects_shared_node_modules_without_deleting_target(repo, tmp_path, monkeypatch):
    r, main, _pr = repo
    node_root = tmp_path / "source modules"
    source_modules = node_root / "node_modules"
    source_modules.mkdir(parents=True)
    (source_modules / "pkg.js").write_text("pkg", encoding="utf-8")
    shared = tmp_path / "shared deps"
    shared.mkdir()
    (shared / "keep.txt").write_text("keep", encoding="utf-8")
    out = tmp_path / "output"
    real_git = bv._git

    def checkout_with_shared_link(args, **kwargs):
        result = real_git(args, **kwargs)
        if args and args[0] == "checkout-index":
            e2e = Path(kwargs["cwd"]) / "tests" / "e2e"
            e2e.mkdir(parents=True, exist_ok=True)
            _make_dir_link(e2e / "node_modules", shared)
        return result

    monkeypatch.setattr(bv, "_git", checkout_with_shared_link)
    with pytest.raises(SystemExit, match="目标已有 node_modules"):
        bv.materialize_tree(main, out, node_modules_from=str(node_root), repo=r)
    assert not out.exists()
    assert len(list(tmp_path.glob(".output.materialize-*"))) == 1
    assert (shared / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_materialize_rejects_existing_empty_output_without_touching_it(repo, tmp_path):
    r, main, _pr = repo
    out = tmp_path / "already-here"
    out.mkdir()
    with pytest.raises(SystemExit, match="输出目录必须不存在"):
        bv.materialize_tree(main, out, repo=r)
    assert out.is_dir()
    assert list(out.iterdir()) == []


@pytest.mark.parametrize("with_data", [False, True])
def test_publish_rename_does_not_replace_destination_created_in_race(tmp_path, with_data):
    source = tmp_path / "stage"
    source.mkdir()
    (source / "ours.txt").write_text("ours", encoding="utf-8")
    dest = tmp_path / "output"
    dest.mkdir()
    if with_data:
        (dest / "other-process.txt").write_text("other", encoding="utf-8")
    with pytest.raises(FileExistsError):
        bv._rename_noreplace(source, dest)
    assert dest.is_dir()
    if with_data:
        assert (dest / "other-process.txt").read_text(encoding="utf-8") == "other"
    else:
        assert list(dest.iterdir()) == []
    assert (source / "ours.txt").read_text(encoding="utf-8") == "ours"


def test_publish_refuses_source_replaced_after_materializer_check(tmp_path):
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "external.txt").write_text("keep", encoding="utf-8")
    stat_result = stage.lstat()
    expected = (stat_result.st_dev, stat_result.st_ino + 1)
    dest = tmp_path / "output"
    with pytest.raises(SystemExit, match="临时目录身份已变化，拒绝发布"):
        bv._rename_noreplace(stage, dest, expected)
    assert stage.is_dir()
    assert (stage / "external.txt").read_text(encoding="utf-8") == "keep"
    assert not dest.exists()


def test_materialize_reports_newly_created_parents_after_failure(repo, tmp_path, monkeypatch, capsys):
    r, main, _pr = repo
    nested = tmp_path / "new parent"
    out = nested / "deeper" / "output"
    real_git = bv._git

    def fail_init(args, **kwargs):
        if args and args[0] == "init":
            raise SystemExit("simulated init failure")
        return real_git(args, **kwargs)

    monkeypatch.setattr(bv, "_git", fail_init)
    with pytest.raises(SystemExit, match="simulated init failure"):
        bv.materialize_tree(main, out, repo=r)
    assert nested.is_dir()
    assert list(nested.rglob(".output.materialize-*"))
    assert str(nested) in capsys.readouterr().err


def test_materialize_reports_parent_created_before_later_parent_failure(repo, tmp_path, monkeypatch, capsys):
    r, main, _pr = repo
    created_parent = tmp_path / "created"
    out = created_parent / "blocked" / "output"
    real_mkdir = Path.mkdir

    def mkdir_with_parent_failure(path, *args, **kwargs):
        if path.name == "blocked":
            raise OSError("simulated parent creation failure")
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir_with_parent_failure)
    with pytest.raises(OSError, match="simulated parent creation failure"):
        bv.materialize_tree(main, out, repo=r)
    assert created_parent.is_dir()
    assert "保留本次创建的父目录" in capsys.readouterr().err


def test_materialize_reports_parent_path_changed_after_creation(repo, tmp_path, monkeypatch, capsys):
    r, main, _pr = repo
    parent = tmp_path / "created"
    out = parent / "output"
    real_git = bv._git

    def replace_parent_before_failure(args, **kwargs):
        if args and args[0] == "init":
            parent.rename(tmp_path / "moved-parent")
            raise SystemExit("simulated parent replacement")
        return real_git(args, **kwargs)

    monkeypatch.setattr(bv, "_git", replace_parent_before_failure)
    with pytest.raises(SystemExit, match="simulated parent replacement"):
        bv.materialize_tree(main, out, repo=r)
    assert not parent.exists()
    assert (tmp_path / "moved-parent").is_dir()
    assert "本次创建的父目录路径已变化" in capsys.readouterr().err


def test_materialize_preserves_output_created_during_materialization(repo, tmp_path, monkeypatch):
    r, main, _pr = repo
    out = tmp_path / "output"
    real_git = bv._git

    def create_racing_output(args, **kwargs):
        result = real_git(args, **kwargs)
        if args and args[0] == "checkout-index":
            out.mkdir()
            (out / "external.txt").write_text("keep me", encoding="utf-8")
        return result

    monkeypatch.setattr(bv, "_git", create_racing_output)
    with pytest.raises(SystemExit, match="输出目录已被其他进程创建"):
        bv.materialize_tree(main, out, repo=r)
    assert (out / "external.txt").read_text(encoding="utf-8") == "keep me"
    assert len(list(tmp_path.glob(".output.materialize-*"))) == 1


def test_materialize_preserves_replaced_stage_directory_on_failure(repo, tmp_path, monkeypatch, capsys):
    r, main, _pr = repo
    out = tmp_path / "output"
    real_git = bv._git
    moved = tmp_path / "moved-stage"
    sentinel = "other process data"

    def replace_stage_then_fail(args, **kwargs):
        if args and args[0] == "init":
            stage = Path(kwargs["cwd"])
            stage.rename(moved)
            stage.mkdir()
            (stage / "sentinel.txt").write_text(sentinel, encoding="utf-8")
            raise SystemExit("simulated stage replacement")
        return real_git(args, **kwargs)

    monkeypatch.setattr(bv, "_git", replace_stage_then_fail)
    with pytest.raises(SystemExit, match="simulated stage replacement"):
        bv.materialize_tree(main, out, repo=r)
    staged = next(tmp_path.glob(".output.materialize-*"))
    assert (staged / "sentinel.txt").read_text(encoding="utf-8") == sentinel
    assert "临时目录身份已变化" in capsys.readouterr().err


def test_materialize_reports_stage_when_initial_identity_read_fails(repo, tmp_path, monkeypatch, capsys):
    r, main, _pr = repo
    out = tmp_path / "output"
    original_lstat = Path.lstat
    failed = False

    def fail_first_stage_lstat(path):
        nonlocal failed
        if not failed and path.name.startswith(".output.materialize-"):
            failed = True
            raise OSError("simulated stage identity failure")
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", fail_first_stage_lstat)
    with pytest.raises(OSError, match="simulated stage identity failure"):
        bv.materialize_tree(main, out, repo=r)
    assert failed
    assert "临时目录身份未能建立" in capsys.readouterr().err
    assert len(list(tmp_path.glob(".output.materialize-*"))) == 1


def test_materialize_refuses_stage_replaced_at_rename_entry(repo, tmp_path, monkeypatch):
    r, main, _pr = repo
    out = tmp_path / "output"
    real_rename = bv._rename_noreplace
    moved = tmp_path / "moved-stage"

    def replace_before_rename(stage, dest, expected_identity):
        stage.rename(moved)
        stage.mkdir()
        (stage / "external.txt").write_text("keep", encoding="utf-8")
        return real_rename(stage, dest, expected_identity)

    monkeypatch.setattr(bv, "_rename_noreplace", replace_before_rename)
    with pytest.raises(SystemExit, match="临时目录身份已变化，拒绝发布"):
        bv.materialize_tree(main, out, repo=r)
    assert not out.exists()
    stage = next(tmp_path.glob(".output.materialize-*"))
    assert (stage / "external.txt").read_text(encoding="utf-8") == "keep"


def test_materialize_fails_if_published_output_disappears(repo, tmp_path, monkeypatch):
    r, main, _pr = repo
    out = tmp_path / "output"
    real_rename = bv._rename_noreplace

    def remove_after_publish(stage, dest, expected_identity):
        real_rename(stage, dest, expected_identity)
        shutil.rmtree(dest)

    monkeypatch.setattr(bv, "_rename_noreplace", remove_after_publish)
    with pytest.raises(SystemExit, match="发布目标无法复核身份"):
        bv.materialize_tree(main, out, repo=r)
    assert not out.exists()


def test_materialize_preserves_replaced_dangling_stage_link(repo, tmp_path, monkeypatch, capsys):
    if os.name == "nt":
        pytest.skip("dangling directory symlink requires POSIX symlink privileges")
    r, main, _pr = repo
    out = tmp_path / "output"
    real_git = bv._git
    moved = tmp_path / "moved-stage"

    def replace_stage_then_fail(args, **kwargs):
        if args and args[0] == "init":
            stage = Path(kwargs["cwd"])
            stage.rename(moved)
            stage.symlink_to(tmp_path / "missing-target", target_is_directory=True)
            raise SystemExit("simulated dangling stage replacement")
        return real_git(args, **kwargs)

    monkeypatch.setattr(bv, "_git", replace_stage_then_fail)
    with pytest.raises(SystemExit, match="simulated dangling stage replacement"):
        bv.materialize_tree(main, out, repo=r)
    staged = next(tmp_path.glob(".output.materialize-*"))
    assert staged.is_symlink()
    assert "临时目录身份已变化" in capsys.readouterr().err


def test_failure_reports_retained_stage_without_deleting_it(tmp_path):
    stage = tmp_path / ".stage"
    stage.mkdir()
    (stage / "owned.txt").write_text("owned", encoding="utf-8")
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_text("external", encoding="utf-8")
    errors = []
    stage_stat = stage.lstat()
    bv._report_retained_stage(stage, (stage_stat.st_dev, stage_stat.st_ino), errors)
    assert (stage / "owned.txt").exists()
    assert sentinel.read_text(encoding="utf-8") == "external"
    assert errors and "保留" in errors[0]


def test_materialize_rejects_link_output_without_touching_target(repo, tmp_path):
    r, main, _pr = repo
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "out link"
    _make_dir_link(link, target)
    with pytest.raises(SystemExit, match="输出路径不能经过链接/junction"):
        bv.materialize_tree(main, link, repo=r)
    assert list(target.iterdir()) == []


def test_materialize_rejects_output_inside_worktree(repo):
    r, main, _pr = repo
    out = r / "temporary-output"
    with pytest.raises(SystemExit, match="不能位于 Git 工作树内"):
        bv.materialize_tree(main, out, repo=r)
    assert not out.exists()


def test_materialize_rejects_symlinked_missing_parent_without_creating_under_target(repo, tmp_path):
    r, main, _pr = repo
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "linked-parent"
    _make_dir_link(link, target)
    out = link / "new" / "out"
    with pytest.raises(SystemExit, match="输出路径不能经过链接/junction"):
        bv.materialize_tree(main, out, repo=r)
    assert list(target.iterdir()) == []


def test_cleanup_removes_links_and_readonly_files_without_entering_target(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "keep.txt").write_text("keep", encoding="utf-8")
    out = tmp_path / "out"
    nested = out / "nested"
    nested.mkdir(parents=True)
    _make_dir_link(out / "linked", shared)
    readonly = nested / "readonly.txt"
    readonly.write_text("readonly", encoding="utf-8")
    os.chmod(readonly, 0o444)
    out_stat = out.lstat()
    errors = []
    bv._report_retained_stage(out, (out_stat.st_dev, out_stat.st_ino), errors)
    assert errors and out.exists()
    assert (shared / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_materialize_surfaces_cleanup_failure_and_keeps_original_error(repo, tmp_path, monkeypatch, capsys):
    r, main, _pr = repo
    out = tmp_path / "out"
    real_git = bv._git

    def fail_checkout(args, **kwargs):
        if args and args[0] == "checkout-index":
            raise SystemExit("simulated checkout failure")
        return real_git(args, **kwargs)

    monkeypatch.setattr(bv, "_git", fail_checkout)
    with pytest.raises(SystemExit, match="simulated checkout failure"):
        bv.materialize_tree(main, out, repo=r)
    assert "保留失败的临时树" in capsys.readouterr().err


def test_junction_supports_literal_brackets_on_windows(tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junction behavior")
    src = tmp_path / "source [1] & venv"
    (src / "Scripts").mkdir(parents=True)
    dest = tmp_path / "output [2] & checks" / ".venv"
    dest.parent.mkdir()
    bv._create_junction(dest, src)
    try:
        assert dest.is_dir()
        assert (dest / "Scripts").is_dir()
        assert dest.samefile(src)
    finally:
        os.rmdir(dest)


def test_digest_preserves_command_and_selection_whitespace():
    a = bv.suite_digest("L3", "python scripts/verify.py --ui", "tests + UI")
    assert a != bv.suite_digest("L3", "python scripts/verify.py --ui", "tests  +  UI")
    assert bv.suite_digest("L0", '''python -c "assert len('  ') == 2"''', "a") != bv.suite_digest(
        "L0", '''python -c "assert len(' ') == 2"''', "a")
    assert a != bv.suite_digest("L2", "python scripts/verify.py --ui", "tests + UI")
    assert a != bv.suite_digest("L3", "python scripts/verify.py", "tests + UI")
    assert a != bv.suite_digest("L3", "python scripts/verify.py --ui", "tests")


def test_ledger_reuses_only_same_tree_suite_and_platform(repo, tmp_path):
    r, main, pr = repo
    tree, _ = bv.combine_trees(main, [pr], repo=r)
    ledger = tmp_path / "evidence.json"
    kw = dict(tree=tree, suite="L3", command="python scripts/verify.py --ui",
              selection="tests + UI", ledger=ledger, platform_name="test-os")
    assert bv.check_evidence(**kw, repo=r) is None
    bv.record_evidence(**kw, result="fail", summary="failed", repo=r)
    assert bv.check_evidence(**kw, repo=r) is None
    bv.record_evidence(**kw, result="pass", summary="all good", pr="462", repo=r)
    row = bv.check_evidence(**kw, repo=r)
    assert row and row["summary"] == "all good" and row["pr"] == "462"
    assert bv.check_evidence(**{**kw, "selection": "tests"}, repo=r) is None
    assert bv.check_evidence(**{**kw, "platform_name": "other-os"}, repo=r) is None
    other_tree = _git(r, "rev-parse", "HEAD^{tree}")
    assert bv.check_evidence(**{**kw, "tree": other_tree}, repo=r) is None


def test_cli_record_and_check_roundtrip(repo, tmp_path):
    r, main, pr = repo
    tree, _ = bv.combine_trees(main, [pr], repo=r)
    env = _test_env(YD_VERIFY_LEDGER=str(tmp_path / "ledger.json"))
    script = str(ROOT / "scripts" / "batch_verify.py")
    rec = subprocess.run([sys.executable, script, "record", "--tree", tree, "--suite", "L1",
                          "--command", "pytest tests/test_batch_verify.py",
                          "--selection", "tests/test_batch_verify.py",
                          "--result", "pass", "--summary", "ok"],
                         cwd=r, env=env, capture_output=True, text=True, encoding="utf-8")
    assert rec.returncode == 0, rec.stderr
    chk = subprocess.run([sys.executable, script, "check", "--tree", tree, "--suite", "L1",
                          "--command", "pytest tests/test_batch_verify.py",
                          "--selection", "tests/test_batch_verify.py"],
                         cwd=r, env=env, capture_output=True, text=True, encoding="utf-8")
    assert chk.returncode == 0, chk.stdout + chk.stderr


def test_cli_materialize_ignores_inherited_index_and_repository_state(repo, tmp_path):
    r, main, pr = repo
    tree, _ = bv.combine_trees(main, [pr], repo=r)
    (r / "staged.txt").write_text("keep staged\n", encoding="utf-8")
    _git(r, "add", "staged.txt")
    before = _git(r, "ls-files", "--stage")
    index_before = (r / ".git" / "index").read_bytes()
    out = tmp_path / "isolated-output"
    script = str(ROOT / "scripts" / "batch_verify.py")
    env = _test_env(GIT_INDEX_FILE=str(r / ".git" / "index"))
    proc = subprocess.run([sys.executable, script, "materialize", "--tree", tree, "--out", str(out)],
                          cwd=r, env=env, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _git(r, "ls-files", "--stage") == before
    assert (r / ".git" / "index").read_bytes() == index_before
    assert (out / "pr.txt").read_text(encoding="utf-8") == "pr\n"


def test_cli_materialize_ignores_inherited_repository_overrides(repo, tmp_path):
    r, main, pr = repo
    tree, _ = bv.combine_trees(main, [pr], repo=r)
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    _git(decoy, "init", "-q")
    (decoy / "decoy.txt").write_text("decoy\n", encoding="utf-8")
    _git(decoy, "add", "decoy.txt")
    _git(decoy, "commit", "-q", "-m", "decoy")
    out = tmp_path / "isolated-output"
    script = str(ROOT / "scripts" / "batch_verify.py")
    env = _test_env(GIT_DIR=str(decoy / ".git"), GIT_WORK_TREE=str(decoy),
                    GIT_COMMON_DIR=str(decoy / ".git"),
                    GIT_OBJECT_DIRECTORY=str(tmp_path / "wrong-objects"))
    proc = subprocess.run([sys.executable, script, "materialize", "--tree", tree, "--out", str(out)],
                          cwd=r, env=env, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (out / "pr.txt").read_text(encoding="utf-8") == "pr\n"
    assert not (out / "decoy.txt").exists()
    assert (decoy / "decoy.txt").read_text(encoding="utf-8") == "decoy\n"


def test_git_env_discards_repository_state_but_keeps_explicit_overrides(monkeypatch):
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                 "GIT_COMMON_DIR", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS", "GIT_PREFIX"):
        monkeypatch.setenv(name, "caller-value")
    monkeypatch.setenv("YD_TEST_NON_GIT", "keep")
    env = bv._git_env({"GIT_ALTERNATE_OBJECT_DIRECTORIES": "owned"})
    assert not any(key.startswith("GIT_") and key != "GIT_ALTERNATE_OBJECT_DIRECTORIES"
                   for key in env)
    assert env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] == "owned"
    assert env["YD_TEST_NON_GIT"] == "keep"


def test_ledger_resolves_tree_expressions_to_full_tree_oid(repo, tmp_path):
    r, main, _ = repo
    tree_a = _git(r, "rev-parse", "HEAD^{tree}")
    ledger = tmp_path / "evidence.json"
    args = dict(tree="HEAD^{tree}", suite="L0", command="check", selection="tree expr",
                ledger=ledger, platform_name="test", repo=r)
    bv.record_evidence(**args, result="pass")
    row = bv.check_evidence(**args)
    assert row and row["tree"] == tree_a

    _git(r, "switch", "--detach", main)
    (r / "new.txt").write_text("different tree\n", encoding="utf-8")
    _git(r, "add", "new.txt")
    _git(r, "commit", "-q", "-m", "new tree")
    assert bv.check_evidence(**args) is None


def test_ledger_lock_serializes_read_modify_write_transactions(tmp_path, monkeypatch):
    ledger = tmp_path / "evidence.json"
    events = []

    class FakeLock:
        def __enter__(self):
            events.append("lock")
        def __exit__(self, *exc):
            events.append("unlock")

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "f").write_text("x", encoding="utf-8")
    _git(repo, "add", "f")
    _git(repo, "commit", "-q", "-m", "tree")
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    monkeypatch.setattr(bv, "_ledger_lock", lambda _path: FakeLock())
    # Verify the lock encloses the complete read-modify-write transaction.
    bv.record_evidence(tree=tree, suite="L0", command="cmd", selection="sel",
                       result="pass", ledger=ledger, repo=repo)
    assert events == ["lock", "unlock"]
    assert bv.check_evidence(tree=tree, suite="L0", command="cmd", selection="sel",
                             ledger=ledger, repo=repo)


def test_concurrent_ledger_writers_preserve_both_records(repo, tmp_path):
    r, main, pr = repo
    tree_a = _git(r, "rev-parse", f"{main}^{{tree}}")
    tree_b = _git(r, "rev-parse", f"{pr}^{{tree}}")
    assert tree_a != tree_b
    ledger = tmp_path / "shared-evidence.json"
    script = str(ROOT / "scripts" / "batch_verify.py")
    env = _test_env(YD_VERIFY_LEDGER=str(ledger))
    commands = [
        [sys.executable, script, "record", "--tree", tree, "--suite", "L0",
         "--command", f"verify tree {index}", "--selection", f"case {index}",
         "--result", "pass", "--pr", str(index)]
        for index, tree in enumerate((tree_a, tree_b))
    ]
    processes = [subprocess.Popen(cmd, cwd=r, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8")
                 for cmd in commands]
    for proc in processes:
        stdout, stderr = proc.communicate(timeout=30)
        assert proc.returncode == 0, stdout + stderr
    data = json.loads(ledger.read_text(encoding="utf-8"))
    assert len(data["records"]) == 2
    assert {row["tree"] for row in data["records"].values()} == {tree_a, tree_b}
