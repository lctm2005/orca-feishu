"""Build a standalone npx package using the two verified Linux release archives."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="tools/release.py output directory")
    parser.add_argument("output", type=Path, help="destination directory for npm pack")
    args = parser.parse_args()
    package = json.loads((ROOT / "package.json").read_text())
    package.pop("private")
    # The standalone gateway never loads the legacy Node receiver.
    package.pop("dependencies")
    version = "v" + package["version"]
    args.output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        (folder / "package.json").write_text(json.dumps(package, indent=2) + "\n")
        for name in ["npx.cjs", "install.sh", "LICENSE"]:
            shutil.copy2(ROOT / name, folder / name)
        for name in ["README.md", "README.zh-CN.md"]:
            text = (ROOT / name).read_text()
            # npm needs the image itself, not GitHub's file viewer.
            text = re.sub(
                r"(!\[[^\]]*\]\()(docs/[^)]+\.svg)\)",
                r"\1https://raw.githubusercontent.com/lctm2005/orca-feishu/main/\2)",
                text,
            )
            text = re.sub(
                r"\]\((?!https?://|#)([^)]+)\)",
                r"](https://github.com/lctm2005/orca-feishu/blob/main/\1)",
                text,
            )
            (folder / name).write_text(text)
        bundles = folder / "bundles"
        bundles.mkdir()
        sums = (args.release / "SHA256SUMS").read_text().splitlines()
        lines = []
        for arch in ("amd64", "arm64"):
            name = f"orca-feishu-linux-{arch}.tar.gz"
            target = bundles / name
            shutil.copyfile(args.release / name, target)
            line = hashlib.sha256(target.read_bytes()).hexdigest() + "  " + name
            if line not in sums:
                raise ValueError(f"Checksum mismatch for {name}")
            with tarfile.open(target, "r:gz") as archive:
                if archive.extractfile("VERSION").read().decode().strip() != version:
                    raise ValueError(f"Expected {version} for {name}")
            lines.append(line)
        (bundles / "SHA256SUMS").write_text("\n".join(lines) + "\n")
        subprocess.run(
            [
                "npm",
                "pack",
                "--ignore-scripts",
                "--pack-destination",
                str(args.output.resolve()),
            ],
            cwd=folder,
            check=True,
        )


if __name__ == "__main__":
    main()
