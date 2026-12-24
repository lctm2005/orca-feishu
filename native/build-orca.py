"""Bundle only pure MIT display helpers from the pinned Orca source."""

from pathlib import Path
import tempfile, sys, subprocess, re, os

root = Path(__file__).resolve().parent
repo = Path(os.environ["ORCA_SRC"]).resolve()
rev = sys.argv[1] if len(sys.argv) > 1 else "bf576cf67d6fdef3cbe7ed931af20c9fce2825f1"


def show(path):
    return subprocess.check_output(
        ["git", "-C", str(repo), "show", rev + ":" + path], text=True
    )


dock = "src/renderer/src/components/native-chat/tools/tasks/dock/"


def select(path, key):
    s = show(path)
    pos = s.index("function " + key)
    return "export " + s[pos : s.index("\n}", pos) + 2] + "\n"


with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    (root / "orca-dock.LICENSE").write_text(show("LICENSE"))

    # Include code only on demand, resolving relative imports from the pinned commit.
    def copy(path):
        dest = t / path
        if dest.is_file():
            return
        s = show(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(s)
        for m in re.finditer(r"^import (?!type )[^']*? from '([.][^']+)'", s, re.M):
            dependency = (
                os.path.normpath(os.path.join(os.path.dirname(path), m[1])) + ".ts"
            )
            copy(dependency)

    for src in [
        dock + "worker-dock-summary.ts",
        dock + "worker-dock-card-order.ts",
        "src/shared/time-format/short-time-ago.ts",
        "src/shared/agent-status/presentation/background-tasks/background-task-roster.ts",
    ]:
        copy(src)
    (t / "parts.ts").write_text(
        select(dock + "WorkerDockElsewhereRows.tsx", "workerDockElsewhereChip")
        + select(dock[:-5] + "NativeChatBackgroundTasksStatus.tsx", "providerRowState")
    )
    (t / "run.ts").write_text(
        (root / "projection.ts").read_text().replace("@dock/", "./" + dock)
    )
    subprocess.run(
        [
            os.environ.get("ESBUILD", str(root / "node_modules/.bin/esbuild")),
            "run.ts",
            "--bundle",
            "--format=cjs",
            "--platform=node",
            "--target=node20",
            "--banner:js=// Orca "
            + rev
            + " display functions. MIT license in orca-dock.LICENSE.",
            "--outfile=" + str(root / "orca-dock.cjs"),
        ],
        cwd=t,
        check=True,
    )
