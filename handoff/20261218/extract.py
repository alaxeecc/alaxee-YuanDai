"""校验交接归档。仅向不存在的新目录导出源文件，不复制 .git 或自动覆盖/运行它们。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
INDEX = json.loads((HERE / "index.json").read_text("utf-8"))
GROUPS = INDEX["groups"]


def require(cond, detail):
    if not cond:
        raise ValueError(detail)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(root, path):
    require(re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", path), path)
    require(all(not part.startswith(".") for part in path.split("/")), path)
    target = (root / path).resolve()
    require(target.is_relative_to(root.resolve()), path)
    return target


def load(group, path):
    want = GROUPS[group]["files"][path]
    src = checked(HERE / "source", group + "/" + path + ".source")
    data = src.read_bytes()
    require(digest(data) == want, path)
    return data


def materialize(group, voice):
    files = {s: load(group, s) for s in GROUPS[group]["files"]}
    if voice:
        require(group in ("voice-before", "voice-after"), "voice only")
        manifest = json.loads(load("voice-proof", "manifest.json"))
        part = manifest[group.split("-")[1]]
        ref = manifest["baseline"]
        require(ref == INDEX["baseline"] and re.fullmatch("[0-9a-f]{40}", ref), "base")
        require(set(files) <= set(part["files"]), "unexpected path")
        missing = []
        for path in sorted(part["files"]):
            checked(HERE / "source", path)
            if path not in files:
                missing.append(path)
        stream = subprocess.run(
            ["git", "-C", str(ROOT), "cat-file", "--batch"],
            input="".join(ref + ":" + s + "\n" for s in missing).encode(),
            check=True, capture_output=True,
        ).stdout
        cursor = 0
        for path in missing:
            end = stream.index(b"\n", cursor)
            info = stream[cursor:end].split()
            require(len(info) == 3 and info[1] == b"blob", path)
            size = int(info[2])
            files[path] = stream[end+1:end+1+size]
            cursor = end + 2 + size
        require({s: digest(b) for s, b in files.items()} == part["files"], group)
        tree = "".join(s + " " + digest(files[s]) + "\n" for s in sorted(files))
        require(digest(tree.encode()) == part["sha256"], "voice fingerprint")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", nargs="?", choices=sorted(GROUPS))
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--voice-tree", action="store_true")
    args = parser.parse_args()
    if not args.group:
        require(not args.output and not args.voice_tree, "missing group")
        expected = set()
        for group in GROUPS:
            files = materialize(group, False)
            expected.update(group + "/" + s + ".source" for s in files)
            print(group, len(files), GROUPS[group]["base"][:10])
        actual = {p.relative_to(HERE / "source").as_posix()
                  for p in (HERE / "source").rglob("*") if p.is_file()}
        require(actual == expected, "extra/missing payload")
        manifest = json.loads(load("voice-proof", "manifest.json"))
        require(digest(load("voice-proof", "handoff.patch")) == manifest["delta"]["sha256"], "patch")
        print("SHA256 OK:", len(actual))
        return
    files = materialize(args.group, args.voice_tree)
    if args.output:
        out = args.output.resolve()
        require(not out.is_relative_to(ROOT), "choose an unused destination outside this repository")
        out.mkdir(exist_ok=False)
        for path, data in files.items():
            dst = checked(out, path)
            dst.parent.mkdir(exist_ok=True, parents=True)
            with dst.open("xb") as out_file:
                out_file.write(data)
            require(dst.read_bytes() == data, path)
    print("OK", args.group, len(files), GROUPS[args.group]["base"])


if __name__ == "__main__":
    main()
