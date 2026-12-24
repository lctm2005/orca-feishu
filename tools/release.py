"""Create standalone Linux distributions from the pinned public upstream trees."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REV = "4105ea7920a59da6de14f034214597d065a886f9"


def check(*cmd, **kw):
    return subprocess.check_output(cmd, text=True, **kw).strip()


def notices(folder, modules):
    folder.mkdir()
    gomod = Path(check("go", "env", "GOMODCACHE"))
    goroot = Path(check("go", "env", "GOROOT"))
    shutil.copyfile(goroot / "LICENSE", folder / "Go.txt")
    (folder / "cc-connect.txt").write_text(
        "cc-connect · Copyright chenhg5 and contributors\nhttps://github.com/chenhg5/cc-connect/tree/"
        + REV
        + "\n\n"
        + (ROOT / "LICENSE").read_text().split("Copyright (c) 2026 lctm2005")[-1]
    )
    for name, version in sorted(modules):
        source = gomod / (
            re.sub("[A-Z]", lambda m: "!" + m[0].lower(), name) + "@" + version
        )
        texts = [f"{name} {version}"]
        for parent in (source, *source.parents):
            if parent == gomod:
                break
            for f in parent.glob("*"):
                if f.is_file() and f.name.upper().split(".")[0] in (
                    "LICENSE",
                    "NOTICE",
                    "LICENCE",
                    "COPYING",
                    "COPYRIGHT",
                ):
                    texts.append(f.read_text(errors="replace"))
            if len(texts) > 1:
                break
        if len(texts) == 1:
            raise RuntimeError("Missing upstream notice: " + name)
        (folder / (name.replace("/", "-") + ".txt")).write_text("\n\n".join(texts))


def package(opts, arch):
    env = dict(os.environ, CGO_ENABLED="0", GOOS="linux", GOARCH=arch, GOWORK="off")
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp)
        native = app / "native"
        native.mkdir()
        for f in ROOT.glob("*.py"):
            if not f.name.startswith("test_") and f.name != "dock_fixture.py":
                shutil.copyfile(f, app / f.name)
        shutil.copytree(ROOT / "assets/menu", app / "assets/menu")
        for f in (
            "orca-dock.cjs",
            "orca-dock.LICENSE",
            "client.cjs",
            "runtime.cjs",
            "orca-api.cjs",
            "orca-api.LICENSE",
        ):
            shutil.copyfile(ROOT / "native" / f, native / f)
        for pkg in json.loads((ROOT / "native/package.json").read_text())[
            "dependencies"
        ]:
            shutil.copytree(
                ROOT / "native/node_modules" / pkg, native / "node_modules" / pkg
            )
        for name in ["LICENSE", "SECURITY.md", "README.md", "README.zh-CN.md"]:
            shutil.copyfile(ROOT / name, app / name)
        for name in ("CHANGELOG.md", "CHANGELOG.zh-CN.md"):
            shutil.copyfile(ROOT / name, app / name)
        (app / "docs").mkdir()
        for pattern in ("*.md", "*.svg", "orca-feishu-review@.*"):
            for doc in (ROOT / "docs").glob(pattern):
                shutil.copyfile(doc, app / "docs" / doc.name)
        (app / "VERSION").write_text(opts.version + "\n")
        (app / "orca-feishu").write_text(
            '#!/bin/sh\nset -eu\nexec python3 -B "$(dirname "$(readlink -f "$0")")/cli.py" "$@"\n'
        )
        (app / "orca-feishu").chmod(0o755)
        tools = app / "bin"
        tools.mkdir()
        subprocess.run(
            [
                "python3",
                str(ROOT / "gateway/build.py"),
                str(opts.cc),
                str(tools / "cc-feishu-gateway"),
                "--linux",
                "--arch",
                arch,
            ],
            check=True,
        )
        tags = []
        for f in (opts.cc / "cmd/cc-connect").glob("plugin_*.go"):
            found = re.match(r"//go:build !(no_\w+)\s", f.read_text())
            if found and found[1] not in ("no_feishu", "no_codex"):
                tags.append(found[1])
        subprocess.run(
            [
                "go",
                "build",
                "-trimpath",
                "-mod=readonly",
                "-tags",
                ",".join(sorted(tags)),
                "-ldflags",
                f"-s -w -X main.commit={REV} -X main.version=public-{REV[:7]}",
                "-o",
                str(tools / "cc-connect"),
                "./cmd/cc-connect",
            ],
            env=env,
            cwd=opts.cc,
            check=True,
        )
        modules = set()
        for f in tools.iterdir():
            for s in check("go", "version", "-m", str(f)).splitlines():
                parts = s.split()
                if parts and parts[0] == "dep":
                    modules.add(tuple(parts[1:3]))
        notices(app / "licenses", modules)
        target = opts.output / f"orca-feishu-linux-{arch}.tar.gz"

        def clean(info):
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            if info.issym():
                raise ValueError("unexpected symlink")
            return info

        with tarfile.open(target, "w:gz", compresslevel=6) as tar:
            for path in sorted(app.iterdir()):
                tar.add(path, arcname=path.name, filter=clean)
        return hashlib.sha256(target.read_bytes()).hexdigest() + "  " + target.name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("cc", type=Path)
    parser.add_argument("orca", type=Path)
    parser.add_argument("output", type=Path)
    opts = parser.parse_args()
    opts.cc = opts.cc.resolve()
    assert check("git", "rev-parse", "HEAD", cwd=opts.cc) == REV
    assert not check("git", "status", "--porcelain", cwd=opts.cc)
    subprocess.run(
        [
            "npm",
            "ci",
            "--prefix",
            "native",
            "--ignore-scripts",
            "--no-fund",
            "--no-audit",
        ],
        cwd=ROOT,
        check=True,
    )
    subprocess.run(
        ["bash", "native/build.sh", str(opts.orca.resolve())], cwd=ROOT, check=True
    )
    opts.output.mkdir(parents=True, exist_ok=True)
    lines = [package(opts, a) for a in ("amd64", "arm64")]
    (opts.output / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    shutil.copyfile(ROOT / "install.sh", opts.output / "install.sh")


if __name__ == "__main__":
    main()
