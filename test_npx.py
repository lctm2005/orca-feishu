"""Run the published entry point against tiny offline Linux archives."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


@unittest.skipUnless(
    sys.platform == "linux" and shutil.which("node"), "Linux and Node required"
)
class NpxTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "user with spaces"
        self.home.mkdir()
        self.package = self.root / "npm"
        self.package.mkdir()
        for name in ("install.sh", "package.json", "npx.cjs"):
            shutil.copy2(ROOT / name, self.package / name)
        self.version = (
            "v" + json.loads((self.package / "package.json").read_text())["version"]
        )
        bundles = self.package / "bundles"
        bundles.mkdir()
        arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(os.uname().machine)
        if arch is None:
            self.skipTest("unsupported CPU")
        self.archive = bundles / f"orca-feishu-linux-{arch}.tar.gz"
        with tarfile.open(self.archive, "w:gz") as archive:
            for name, data in {
                "VERSION": self.version,
                "bin/cc-connect": "#!/bin/sh\nexit 0",
                "bin/cc-feishu-gateway": "#!/bin/sh\nexit 0",
                "cli.py": "pass",
                "orca-feishu": '#!/bin/sh\nprintf "arg=%s\\n" "$@"',
            }.items():
                blob = data.encode()
                info = tarfile.TarInfo(name)
                info.size = len(blob)
                info.mode = 0o755
                archive.addfile(info, io.BytesIO(blob))
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        (bundles / "SHA256SUMS").write_text(f"{digest}  {self.archive.name}\n")
        self.cmd = self.home / ".local/bin/orca-feishu"

    def invoke(self, *args):
        return subprocess.run(
            ["node", self.package / "npx.cjs", *args],
            cwd=self.root,
            check=False,
            env={
                **os.environ,
                "HOME": str(self.home),
                "ORCA_FEISHU_OFFLINE": "invalid",
            },
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_install_once_and_forward_args(self):
        result = self.invoke("--no-setup")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("arg=", result.stdout)
        self.assertTrue(self.cmd.is_file())
        self.archive.unlink()
        result = self.invoke("start", "Test Bot")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "arg=start\narg=Test Bot\n")
        self.assertEqual(self.invoke().returncode, 0)

    def test_bad_archive_is_rejected(self):
        self.archive.write_bytes(b"broken")
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse(self.cmd.exists())
