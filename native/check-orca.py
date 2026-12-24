"""Compare installed reference source contracts without changing the checkout."""

import re, subprocess, sys, os
from pathlib import Path

repo = Path(os.environ["ORCA_SRC"]).resolve()


def read(tag, p):
    return subprocess.check_output(
        ["git", "-C", str(repo), "show", tag + ":" + p], text=True
    )


host = "03d73f1932d9edb85841a0f37ae602948c528900"
client = "bf576cf67d6fdef3cbe7ed931af20c9fce2825f1"
dock = "src/renderer/src/components/native-chat/tools/tasks/dock/"
schema = "src/shared/orchestration/dock/worker-dock.ts"


def members(body):
    return set(re.findall(r"'([a-z-]+)'", body.split("]", 1)[0]))


test = Path(__file__).with_name("test_dock.cjs").read_text().replace('"', "'").replace(" = ", "=")
states = members(test.split("const statuses=")[1])
kinds = members(test.split("const kinds=")[1])
assert len(states) == 11 and len(kinds) == 6
for rev in dict.fromkeys([host, client, *sys.argv[1:]]):
    s = read(rev, schema)
    for desc, field, want in (
        ("states", "export const WorkerDockState =", states),
        ("kinds", "export const WorkerDockEntry =", kinds),
    ):
        got = members(s.split(field)[1].split("enum([")[1])
        if got != want:
            raise SystemExit(f"Review {desc} in {rev}: changed {sorted(got ^ want)}")
    for f in (
        "worker-dock-summary.ts",
        "worker-dock-labels.ts",
        "worker-dock-card-order.ts",
    ):
        if read(client, dock + f) != read(rev, dock + f):
            raise SystemExit(f"Review {f} at {rev} before updating the bundle")
    print(rev[:10], "schema / order / summary / labels OK")
