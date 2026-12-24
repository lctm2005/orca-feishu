const test = require("node:test");
const assert = require("node:assert/strict");
const rt = require("./runtime.cjs");
const sdk = require("./orca-api.cjs");
function fixture() {
  const page = {
    sessionId: "home",
    epoch: "e",
    fence: 2,
    items: [],
    working: true,
    actionablePromptIds: [],
    queuedMessages: [],
    latestTurn: { turn: { state: "running", turnId: "t", startedAt: 1 } },
  };
  const calls = [],
    workers = [],
    dock = [],
    alerts = [];
  const api = async (m, p) => {
    if (m === "agentSession.history")
      return { ok: true, page: { ...page, sessionId: p.sessionId } };
    if (m === "orchestration.workerDockRead") return { rows: dock };
    if (m === "orchestration.sessionWorkers") return { workers };
    calls.push([m, p]);
    if (m === "orchestration.workerDockStop")
      return { dispatchId: p.dispatch, state: "stopped" };
    if (m === "orchestration.approvalAnswer")
      return { dispatchId: p.dispatch, decision: p.decision };
    if (m === "agentSession.cancel")
      return { ok: true, value: { cancelled: true, turnId: p.turnId } };
    if (m === "agentSession.queuedMessageDelete")
      return { ok: true, value: { deleted: true, messageId: p.messageId } };
    if (m === "agentSession.options") return { acceptsImages: true };
    if (m === "agentSessionAttachment.uploadStart") return { uploadId: "up" };
    if (m === "agentSessionAttachment.uploadAppend")
      return { receivedBytes: 5 };
    if (m === "agentSessionAttachment.uploadCommit")
      return { byteLength: 5, path: "/test/owned.png" };
    if (m === "agentSession.send")
      return {
        ok: true,
        value: {
          clientMessageId: p.envelope.clientOperationId,
          submission: { dispatchState: "accepted" },
        },
      };
    if (m.startsWith("agentSession.respondTo"))
      return {
        ok: true,
        value: { itemId: p.itemId, resolution: { state: "resolved" } },
      };
    throw Error(m);
  };
  api.approvals = async () => alerts;
  const read = () => rt.handle(api, { op: "snapshot", home: "home" });
  const write = (op, target, answer) =>
    rt.handle(api, { op, home: "home", target, answer });
  return { api, read, write, calls, page, dock, workers, alerts };
}
test("stop is bound to exactly the displayed turn, epoch, runtime fence and chat", async () => {
  const { read, write, calls } = fixture();
  const snapshot = await read();
  for (const bad of [
    { turn: "different" },
    { epoch: "changed" },
    { fence: 3 },
    { sid: "foreign" },
    { turn: null },
  ])
    await assert.rejects(write("stop", { ...snapshot, ...bad }));
  assert.equal(calls.length, 0);
  await write("stop", snapshot);
  assert.equal(calls[0][0], "agentSession.cancel");
  assert.equal(calls[0][1].turnId, "t");
});
test("fresh approval only, no broader permission choices", async () => {
  const { page, calls, read, write } = fixture();
  const body = {
    kind: "approval",
    title: "Run?",
    detail: "date",
    options: [
      { id: "once", intent: "allow_once", label: "Allow" },
      { id: "always", intent: "allow_always", label: "Allow forever" },
    ],
    resolution: { state: "pending" },
  };
  page.items = [{ itemId: "a", revision: 3, body }];
  page.actionablePromptIds = ["a"];
  const [q] = (await read()).prompts;
  assert.equal(q.choices.length, 1);
  await assert.rejects(write("resolve", q, "always"));
  await assert.rejects(write("resolve", { ...q, rev: 1 }, "once"));
  body.detail = "changed";
  await assert.rejects(write("resolve", q, "once"));
  body.detail = "date";
  assert.equal(calls.length, 0);
  await write("resolve", q, "once");
  const [method, p] = calls[0];
  assert.equal(method, "agentSession.respondToApproval");
  assert.equal(
    p.envelope.payloadFingerprint,
    sdk.structuredAgentSessionPayloadFingerprint({
      method: "agentSession.respondTo:approval",
      sessionId: "home",
      fields: { itemId: "a", expectedRevision: 3, optionId: "once" },
    }),
  );
});
test("questions preserve structured IDs and validate multi-select", async () => {
  const { page, calls, read, write } = fixture();
  page.items = [
    {
      itemId: "q",
      revision: 1,
      body: {
        kind: "question",
        resolution: { state: "pending" },
        options: [],
        questions: [
          {
            id: "first",
            question: "pick",
            multiSelect: true,
            options: [
              { id: "a", label: "A" },
              { id: "b", label: "B" },
            ],
          },
          {
            id: "second",
            question: "type",
            options: [],
            freeTextQuestionId: "second",
          },
        ],
      },
    },
  ];
  page.actionablePromptIds = ["q"];
  const [q] = (await read()).prompts;
  await assert.rejects(write("resolve", q, [["other"], "yes"]));
  await write("resolve", q, [["a", "b"], "yes"]);
  assert.equal(calls[0][0], "agentSession.respondToQuestion");
  assert.deepEqual(calls[0][1].answers[1], {
    questionId: "second",
    optionIds: [],
    other: "yes",
  });
});
test("reject withdrawing changed drafts or system mail", async () => {
  const { page, calls, read, write } = fixture();
  const draft = {
    messageId: "q",
    body: { role: "user", blocks: [{ type: "text", text: "abc" }] },
  };
  page.queuedMessages = [draft];
  const s = await read();
  const target = { ...s, ...s.queue[0] };
  draft.body.from = "worker";
  await assert.rejects(write("withdraw", target));
  delete draft.body.from;
  await assert.rejects(write("withdraw", { ...target, hash: "other" }));
  assert.equal(calls.length, 0);
  await write("withdraw", target);
  assert.equal(calls[0][0], "agentSession.queuedMessageDelete");
});
test("worker ownership and live approval rechecked", async () => {
  const { read, write, calls, dock, alerts } = fixture();
  dock.push({
    kind: "worker",
    dispatchId: "d",
    title: "demo",
    state: "running",
    startedAt: 1,
    stoppable: true,
  });
  alerts.push({
    state: "open",
    approvalId: "a",
    worker: { dispatchId: "d" },
    allowedActions: ["deny"],
    summary: { title: "test" },
  });
  const [a] = (await read()).prompts;
  await assert.rejects(write("resolve", a, "allow"));
  await assert.rejects(
    write("workerStop", { sid: "home", dispatch: "foreign", start: 1 }),
  );
  await assert.rejects(
    write("workerStop", { sid: "home", dispatch: "d", start: 2 }),
  );
  assert.equal(calls.length, 0);
  await write("resolve", a, "deny");
  assert.equal(calls[0][0], "orchestration.approvalAnswer");
  await write("workerStop", { sid: "home", dispatch: "d", start: 1 });
  assert.equal(calls[1][0], "orchestration.workerDockStop");
});
test("image transfer uses an uploaded host path, never an input path", async () => {
  const { api, calls } = fixture();
  await rt.handle(api, {
    op: "images",
    home: "home",
    text: "read",
    images: [{ ext: "png", data: "AQIDBAU=", path: "forbidden" }],
  });
  const [m, p] = calls.at(-1);
  assert.equal(m, "agentSession.send");
  assert.deepEqual(p.body.blocks, [
    { type: "text", text: "read" },
    { type: "image-ref", path: "/test/owned.png" },
  ]);
  assert.equal(p.delivery, "queue-if-active");
});

test("a live dispatch can keep working in the background after its agent goes idle", async () => {
  const { read, workers, dock } = fixture();
  const row = {
    kind: "worker",
    dispatchId: "a",
    state: "idle",
    startedAt: 100,
    stoppable: true,
  };
  dock.push(row, { ...row, dispatchId: "b", state: "running" });
  const worker = {
    dispatchId: "a",
    state: "working",
    activity: "working",
    liveness: "live",
    settledAt: null,
    backgroundWait: { since: 500, commands: ["never emit arguments"] },
  };
  workers.push(
    { ...worker, dispatchId: "b", backgroundWait: undefined },
    worker,
  );
  const s = await read();
  assert.deepEqual(
    s.workers.map((w) => w.state),
    ["background", "running"],
  );
  assert.deepEqual(
    s.workers.map((w) => w.dockState),
    ["idle", "running"],
  );
  assert.equal(s.dockAvailable, true);
  assert.equal(s.workers[0].start, 100);
  assert.equal(s.workers[0].id, "a");
  assert.equal(s.workers[0].stop, true);
  assert.doesNotMatch(JSON.stringify(s), /never emit arguments/);
  worker.backgroundWait = undefined;
  assert.equal((await read()).workers[0].state, "running");
  worker.activity = "done";
  assert.equal((await read()).workers[0].state, "idle");
  worker.pendingQuestion = true;
  assert.equal((await read()).workers[0].state, "coordinator");
});

test("unmatched, stale or terminal workers cannot turn an idle row into background work", async () => {
  const { read, workers, dock } = fixture();
  const row = { kind: "worker", dispatchId: "a", state: "idle", startedAt: 1 };
  dock.push(row);
  const live = {
    dispatchId: "a",
    state: "working",
    activity: "working",
    backgroundWait: { since: 100, commands: [] },
    liveness: "live",
  };
  for (const changed of [
    { dispatchId: "x" },
    { liveness: "exited" },
    { liveness: "unverifiable" },
    { state: "completed" },
    { settledAt: 123 },
  ]) {
    workers[0] = { ...live, ...changed };
    assert.equal((await read()).workers[0].state, "idle");
  }
  workers[0] = live;
  for (const state of [
    "stopping",
    "failed",
    "needs-you",
    "waiting",
    "unexpected",
    "unavailable",
  ]) {
    row.state = state;
    assert.equal((await read()).workers[0].state, state);
  }
});

test("only bounded, explicit worker progress is shared with the folded card", async () => {
  const { dock, workers, read } = fixture();
  dock.push({
    kind: "worker",
    dispatchId: "test",
    state: "idle",
    changedAt: 2,
  });
  workers.push({
    dispatchId: "test",
    state: "working",
    activity: "working",
    liveness: "live",
    backgroundWait: { commands: ["internal text"] },
    progressNote: "Public\nupdate",
    progressUpdatedAt: 8,
  });
  const s = await read();
  assert.equal(s.workers[0].note, "Public update");
  assert.equal(s.workers[0].noteAt, 8);
  assert.ok(!JSON.stringify(s).includes("internal text"));
  dock[0].progressNote = "token=secret";
  assert.equal((await read()).workers[0].note, "");
  dock[0].progressNote = "x".repeat(300);
  assert.equal((await read()).workers[0].note.length, 180);
});

test("freeTextQuestionId gates Other for runtime choices", () => {
  const row = { id: "test", options: [{ id: "a" }], multi: false, free: true };
  const q = { id: "x", rev: 1, type: "question", questions: [row] };
  const extra = { picks: [], other: "custom" };
  assert.deepEqual(rt.answerFields(q, [extra]).answers, [
    { questionId: "test", optionIds: [], other: "custom" },
  ]);
  assert.throws(() => rt.answerFields(q, [{ picks: ["a"], other: "bad" }]));
  row.multi = true;
  assert.deepEqual(rt.answerFields(q, [{ picks: ["a"], other: "B" }]).answers, [
    { questionId: "test", optionIds: ["a"], other: "B" },
  ]);
  row.free = false;
  assert.throws(() => rt.answerFields(q, [extra]));
});

test("child route uses verified dispatch, never the parent or an unrelated session", async () => {
  const { api, dock, workers, page, calls } = fixture();
  dock.push({
    kind: "worker",
    dispatchId: "job",
    title: "x",
    startedAt: 13,
    state: "idle",
  });
  workers.push({
    dispatchId: "job",
    chatSessionId: "child",
    liveness: "live",
    state: "working",
    settledAt: null,
  });
  const edge = {
    parent: "home",
    epoch: "e",
    sid: "child",
    dispatch: "job",
    start: 13,
  };
  const payload = {
    op: "taskMessage",
    path: [edge],
    root: "home",
    home: "child",
    epoch: "e",
    text: "only here",
  };
  for (const change of [
    { home: "home" },
    { epoch: "older" },
    { root: "other" },
    { path: [{ ...edge, start: 8 }] },
    { path: [{ ...edge, dispatch: "other" }] },
    { path: [] },
    { text: " " },
    { steer: true, turn: "stale" },
  ]) {
    await assert.rejects(rt.handle(api, { ...payload, ...change }));
  }
  assert.equal(calls.length, 0);
  const r = await rt.handle(api, payload);
  assert.ok(r.message);
  assert.equal(calls[0][1].envelope.sessionId, "child");
  assert.equal(calls[0][1].delivery, "queue-if-active");
  assert.equal(calls[0][1].body.blocks[0].text, "only here");
  workers[0].settledAt = 17;
  await assert.rejects(rt.handle(api, payload));
  assert.equal(calls.length, 1);
});
test("background work supplies only a kind and clock to the menu", async () => {
  const { page, read } = fixture();
  page.backgroundTasks = {
    tasks: [
      {
        kind: "workflow",
        state: "working",
        startedAt: 15,
        description: "private commands",
      },
      { kind: "agent", state: "done" },
    ],
  };
  const s = await read();
  assert.deepEqual(s.background, [{ kind: "command", start: 15 }]);
  assert.doesNotMatch(JSON.stringify(s), /private commands/);
});
