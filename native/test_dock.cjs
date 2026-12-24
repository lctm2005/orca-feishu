const { test } = require("node:test"),
  assert = require("node:assert/strict");
const dock = require("./orca-dock.cjs");
const now = 200000000;
const row = (state, kind = "worker", i = 0) => ({
  state,
  kind,
  id: "x" + i,
  changedAt: now - i * 60000,
});
const statuses = [
  "starting",
  "running",
  "stopping",
  "saving",
  "waiting",
  "coordinator",
  "idle",
  "needs-you",
  "failed",
  "unexpected",
  "unavailable",
];
const kinds = ["agent", "worker", "command", "monitor", "workflow", "unknown"];
test("all 11 states and 6 kinds, alone and in every ordered pair", () => {
  let count = 0;
  for (const a of statuses)
    for (const k of kinds) {
      const first = row(a, k);
      for (const b of statuses)
        for (const l of kinds) {
          const second = row(b, l, 1),
            pair = dock.project([first, second], now);
          assert.equal(pair.children.length, 2);
          assert.ok(
            pair.label && pair.glyph && !pair.label.includes("0 running"),
          );
          assert.ok(pair.children.every((x) => x.label && x.type && x.glyph));
          assert.equal(
            pair.running,
            [a, b].filter((v) =>
              ["running", "starting", "stopping"].includes(v),
            ).length,
          );
          assert.equal(
            pair.failed,
            [a, b].filter((v) => ["failed", "unexpected"].includes(v)).length,
          );
          assert.equal(
            pair.needs,
            [a, b].filter((v) => v === "needs-you").length,
          );
          if (
            ["failed", "unexpected"].includes(a) &&
            ["failed", "unexpected"].includes(b)
          )
            assert.equal(pair.label, "2 failed");
          if (a === "needs-you" || b === "needs-you")
            assert.equal(pair.glyph, "ask");
          if (a === "idle" && b === "idle") assert.equal(pair.glyph, "done");
          count++;
        }
    }
  assert.equal(count, 4356);
});
test("native thresholds, age, ordering and summary", () => {
  const pair = dock.project(
    [row("idle", "worker", 138), row("idle", "worker", 51)],
    now,
  );
  assert.equal(pair.label, "2 workers");
  assert.deepEqual(
    pair.children.map((x) => [x.label, x.age]),
    [
      ["Idle", "51m"],
      ["Idle", "2h"],
    ],
  );
  const sample = (...states) =>
    dock.project(
      states.map((s, i) => row(s, "worker", i)),
      now,
    );
  assert.equal(sample("running", "idle").label, "1 running");
  assert.equal(sample("saving").label, "1 worker");
  assert.equal(sample("saving").glyph, "running");
  assert.equal(
    sample("needs-you", "failed", "idle").label,
    "2 needs you · 3 workers",
  );
  assert.deepEqual(
    sample("waiting", "idle", "failed", "starting", "needs-you").children.map(
      (v) => v.state,
    ),
    ["needs-you", "failed", "starting", "waiting", "idle"],
  );
  assert.equal(sample("future").children[0].state, "unavailable");
  assert.equal(
    dock.project([], now, false, true).label,
    "Workers couldn’t load",
  );
  assert.equal(dock.project([], now, true).label, "Background work running");
  assert.equal(dock.project([], now).shown, false);
  assert.equal(dock.project([], now, false, false, 4).label, "4 running");
  assert.equal(
    dock.project([row("idle")], now, false, false, 4).label,
    "1 worker · +4",
  );
  assert.equal(
    dock.project([row("running", "command")], now).glyph,
    "terminal",
  );
  assert.equal(
    dock.project(
      [row("running"), row("running", "agent"), row("idle", "command")],
      now,
    ).label,
    "1 worker · 1 subagent · 1 command",
  );
});
test("a current identity overrides stale detail and child commands stay private", async () => {
  const api = async (m) => {
    if (m === "agentSession.history")
      return {
        ok: true,
        page: {
          sessionId: "home",
          epoch: "e",
          items: [],
          working: false,
          actionablePromptIds: [],
          queuedMessages: [],
          backgroundTasks: {
            state: "monitoring",
            tasks: [
              {
                id: "z",
                kind: "command",
                state: "working",
                description: "PRIVATE COMMAND",
              },
            ],
          },
        },
      };
    if (m === "orchestration.sessionWorkers") return { workers: [] };
    if (m === "orchestration.workerDockRead")
      return {
        identities: [{ id: "x", dispatchId: "1", state: "idle" }],
        rows: [
          {
            id: "x",
            kind: "worker",
            dispatchId: "1",
            state: "running",
            title: "example",
          },
        ],
      };
  };
  api.approvals = async () => [];
  const rt = require("./runtime.cjs");
  const x = await rt.handle(api, { op: "snapshot", home: "home" });
  assert.equal(x.dock.label, "1 worker · 1 command");
  assert.equal(x.workers[0].dockState, "idle");
  assert.ok(!JSON.stringify(x).includes("PRIVATE COMMAND"));
  api.approvals = async () => [
    { state: "open", worker: { dispatchId: "1" }, allowedActions: [] },
  ];
  const y = await rt.handle(api, { op: "snapshot", home: "home" });
  assert.equal(y.dock.glyph, "ask");
  assert.equal(y.dock.children[0].state, "needs-you");
});
test("provider rows use only current child views without double counting", () => {
  const tasks = [{ id: "t", kind: "agent", state: "working" }];
  const raw = {
    state: "monitoring",
    tasks,
    children: [
      {
        id: "a",
        kind: "workflow",
        state: "working",
        membership: "live",
        firstObservedAt: 55,
        observedAt: 60,
        invocation: {},
      },
      {
        id: "b",
        kind: "agent",
        state: "done",
        membership: "settled",
        outcome: "failed",
        firstObservedAt: 70,
        observedAt: 75,
        invocation: {},
      },
    ],
  };
  const view = dock.project(dock.provider(raw), now);
  assert.equal(view.label, "1 needs you · 1 subagent · 1 command");
  assert.equal(view.children.length, 2);
});
