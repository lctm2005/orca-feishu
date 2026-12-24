"""Run the same native summary even in Python fixture tests."""

import json, subprocess
from pathlib import Path


def project(frame):
    src = Path(__file__).parent / "native/orca-dock.cjs"
    rows = [
        dict(
            id=str(i),
            state=w.get("dockState", w["state"]),
            kind="worker",
            index=i,
            changedAt=w.get("updated", w.get("start")),
        )
        for i, w in enumerate(frame["workers"])
    ]
    rows.extend(
        dict(id="p" + str(i), kind=w["kind"], state="running", changedAt=w.get("start"))
        for i, w in enumerate(frame.get("background", []))
    )
    args = [
        rows,
        frame.get("now", 1000),
        frame.get("incomplete", False),
        not frame.get("dockAvailable", True),
    ]
    f = dict(frame)
    f["dock"] = json.loads(
        subprocess.check_output(
            [
                "node",
                "-e",
                "console.log(JSON.stringify(require(process.argv[1]).project(...JSON.parse(process.argv[2]))))",
                str(src),
                json.dumps(args),
            ]
        )
    )
    return f
