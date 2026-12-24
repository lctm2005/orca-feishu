"use strict";
// Only typed operations from a private pipe. No RPC method, session path or host from a card.
const sdk = require("./orca-api.cjs");
const { openConnection } = require("./client.cjs");
const crypto = require("node:crypto");
const tray = require("./orca-dock.cjs");
const caps = [
  "agent-session.structured.v1",
  "agent-session.current-requests.v1",
  "agent-session.queued-messages.v2",
  "agent-session.question-answers.v1",
  "agent-session.prompt-cancel.v1",
  "agent-session.attachments.v1",
  "orchestration.person-approvals.v1",
];
const digest = (x) =>
  crypto.createHash("sha256").update(JSON.stringify(x)).digest("hex");
function insist(ok, reason = "stale") {
  if (!ok) throw Object.assign(new Error(reason), { reason });
}
function transport(conn) {
  const call = async (method, p) => {
    const envelope = method.startsWith("orchestration.")
      ? {
          orchestrationContractVersion: 1,
          orchestrationRequestId: crypto.randomUUID(),
        }
      : undefined;
    const r = await sdk.sendRemoteRuntimeRequestOnSocket(
      conn,
      method,
      p,
      method === "agentSession.send" ? 26000 : 6500,
      envelope,
      undefined,
      undefined,
      caps,
    );
    insist(r.ok, "refused");
    return r.result;
  };
  call.approvals = async (sid) => {
    const found = [];
    let finish, fail, sub;
    const pending = new Promise((res, rej) => {
      finish = res;
      fail = rej;
    });
    const controller = new AbortController();
    const timer = setTimeout(() => {
      controller.abort();
      fail(Error("timeout"));
    }, 3500);
    try {
      const opening = sdk.subscribeRemoteRuntimeTransport(
        conn,
        "orchestration.workerApprovalsSubscribe",
        { party: "orca_session_id:" + sid },
        3200,
        {
          onResponse(r) {
            if (!r.ok) return fail(Error("unavailable"));
            const f = r.result;
            if (f?.type === "approval") found.push(f.entry.approval);
            if (f?.type === "complete") finish(found);
          },
          onError: fail,
          onClose: () => fail(Error("closed")),
        },
        { clientCapabilities: caps, signal: controller.signal },
      );
      opening.then((s) => {
        sub = s;
        if (controller.signal.aborted) s.close();
      }, fail);
      return await pending;
    } finally {
      clearTimeout(timer);
      controller.abort();
      sub?.close();
    }
  };
  return call;
}
async function page(call, sid) {
  const h = await call("agentSession.history", {
    sessionId: sid,
    direction: "tail",
    limit: 12,
  });
  insist(h.ok && h.page?.sessionId === sid && h.page.epoch, "unavailable");
  return h.page;
}
function stamp(p) {
  const t = p.latestTurn?.turn;
  return {
    sid: p.sessionId,
    epoch: p.epoch,
    fence: p.fence,
    turn: t?.turnId || null,
  };
}
function running(p) {
  return (
    p.working &&
    p.latestTurn?.turn?.state === "running" &&
    Boolean(p.latestTurn.turn.turnId)
  );
}
function same(p, b) {
  const now = stamp(p);
  return Object.keys(now).every((k) => now[k] === b[k]);
}
function prompt(row, p, source) {
  const b = row.body;
  if (
    b?.resolution?.state !== "pending" ||
    !["approval", "question"].includes(b.kind)
  )
    return null;
  const ticket = {
    ...stamp(p),
    id: row.itemId,
    rev: row.revision,
    type: b.kind,
    hash: digest(b),
    source,
  };
  if (b.kind === "approval") {
    const details = [
      b.displayName || b.toolName,
      b.title,
      b.description,
      b.detail,
      b.blockedPath,
      b.decisionReason,
      b.subject ? JSON.stringify(b.subject) : null,
    ].filter(Boolean);
    const choices = b.options
      .filter(
        (x) =>
          ["reject_once", "allow_once"].includes(x.intent) ||
          (!x.intent && x.id === "cancel" && x.label === "Stop"),
      )
      .map((x) => ({ id: x.id, label: x.label, intent: x.intent || "stop" }));
    return { ...ticket, details: [...new Set(details)].join("\n"), choices };
  }
  const questions = (
    b.questions || [{ ...b, id: b.freeTextQuestionId || "q1" }]
  ).map((q) => ({
    id: q.id,
    question: q.question,
    multi: !!q.multiSelect,
    free: !!q.freeTextQuestionId,
    options: q.options.map((o) => ({ id: o.id, label: o.label })),
  }));
  return { ...ticket, questions };
}
async function prompts(call, p, source) {
  const result = [];
  for (const id of p.actionablePromptIds || []) {
    let item = p.items.find((i) => i.itemId === id);
    if (!item || !item.body?.options)
      item = (
        await call("agentSession.item", { sessionId: p.sessionId, itemId: id })
      ).item;
    if (!item || item.itemId !== id) continue;
    let a = prompt(item, p, source);
    if (a) result.push(a);
  }
  return result;
}
function queue(p) {
  return (p.queuedMessages || []).map((q, i) => {
    const owned =
      !q.body?.from &&
      !q.itemOwner &&
      !q.body?.itemOwner &&
      !q.body?.automationRun &&
      !q.body?.connectorConversation &&
      q.body?.role === "user" &&
      (!q.body?.origin || q.body.origin === "user");
    return {
      id: q.messageId,
      position: i + 1,
      allow: owned,
      hash: digest(q.body),
      text: owned
        ? q.body.blocks
            .filter((b) => b.type === "text")
            .map((b) => b.text)
            .join(" ")
            .slice(0, 140)
        : "系统或协作消息",
      paused: !!q.paused,
    };
  });
}
function describe(p) {
  const t = p.latestTurn?.turn || {};
  const rows = p.items.filter(
    (x) => !x.subagent && (!t.startedAt || x.observedAt >= t.startedAt),
  );
  const tool = rows.filter((x) => x.body.kind === "tool-call").at(-1)?.body;
  const warning = rows
    .filter(
      (x) =>
        x.body.kind === "status" ||
        (x.body.kind === "message" && x.body.role === "assistant"),
    )
    .map(
      (x) =>
        x.body.text ||
        x.body.blocks
          ?.filter((b) => b.type === "text")
          .map((b) => b.text)
          .join("") ||
        "",
    )
    .find((x) => /^API Error:.*(?:429|usage limit)/i.test(x));
  const limit = warning?.match(
    /resets\s+(\d{1,2}:\d\d(?:am|pm)?\s*\([A-Za-z0-9_\/.+-]+\))/i,
  );
  return {
    ...stamp(p),
    running: running(p),
    working: !!p.working,
    state: t.state,
    outcome: t.outcome,
    start: t.startedAt || t.requestedAt,
    end: t.completedAt,
    last: Math.max(t.startedAt || 0, ...rows.map((x) => x.observedAt || 0)),
    tool: tool?.name?.slice(0, 72),
    toolState: tool?.state,
    queue: queue(p),
    paused: p.queuePause?.reason,
    limit: warning ? limit?.[1] || "unknown" : null,
    now: p.hostNow || Date.now(),
  };
}
// The dock reports agent activity. After a turn ends it can be idle while
// the same live dispatch is waiting for commands it started in the background.
function workerState(row, worker) {
  if (
    row.state !== "idle" ||
    row.settlement != null ||
    !worker ||
    worker.state !== "working" ||
    worker.liveness !== "live" ||
    worker.settledAt != null
  )
    return row.state;
  if (worker.pendingQuestion) return "coordinator";
  if (worker.backgroundWait) return "background";
  return worker.activity === "working" ? "running" : row.state;
}

async function workers(call, sid, meta = {}) {
  const [dock, workers] = await Promise.all([
    call("orchestration.workerDockRead", {
      party: "orca_session_id:" + sid,
      includeRows: true,
      currentOnly: true,
    }),
    call("orchestration.sessionWorkers", { session: sid }).catch(() => ({
      workers: [],
      partial: true,
    })),
  ]);
  insist(Array.isArray(dock.rows) && !dock.unavailable, "workers_unavailable");
  meta.elsewhere = (dock.elsewhere || []).reduce(
    (n, r) =>
      n + (Number.isSafeInteger(r.running) && r.running > 0 ? r.running : 0),
    0,
  );
  meta.partial = Boolean(workers.partial);
  // Identities can be newer than the detail page. Join only the same dispatch.
  const byId = new Map(dock.rows.map((r) => [r.id, r]));
  const current = Array.isArray(dock.identities)
    ? dock.identities.map((i) => {
        const d = byId.get(i.id);
        if (!d || d.dispatchId !== i.dispatchId)
          return { ...i, missing: true, stoppable: false };
        return { ...d, ...i };
      })
    : dock.rows;
  meta.extra = current
    .filter((r) => r.kind && r.kind !== "worker")
    .map((r) => ({
      kind: r.kind,
      state: r.state,
      id: r.id,
      changedAt: r.changedAt,
    }));
  return current
    .filter((r) => (!r.kind || r.kind === "worker") && r.dispatchId)
    .map((r) => {
      const w = workers.workers.find((w) => w.dispatchId === r.dispatchId);
      // Only explicit progress reports. Never use commands, tool output or transcripts.
      const note = String(r.progressNote || w?.progressNote || "")
        .replace(/\s+/g, " ")
        .trim();
      const safeNote =
        /(?:bearer\s+|(?:token|password|secret|api[_-]?key)\s*[:=]|sk-[a-z0-9_-]{18,}|PRIVATE KEY)/i.test(
          note,
        )
          ? ""
          : note.slice(0, 180);
      return {
        id: r.dispatchId,
        note: safeNote,
        noteAt: safeNote
          ? r.progressUpdatedAt || w?.progressUpdatedAt || r.changedAt
          : null,
        agent: r.agent || w?.agent,
        title: r.title || r.name || "Worker",
        orderId: r.id || r.dispatchId,
        settled:
          r.state === "failed" ||
          r.state === "saving" ||
          (r.state === "unexpected" && Boolean(r.settlement)),
        dockState: r.state,
        state: workerState(r, w),
        start: r.startedAt,
        updated: r.changedAt,
        stop:
          r.stoppable &&
          r.ownerActionsAvailable !== false &&
          Boolean(r.startedAt),
        sid: w?.settledAt == null ? w?.chatSessionId : null,
        selectable: Boolean(
          !r.missing &&
            w?.chatSessionId &&
            w.settledAt == null &&
            w.liveness === "live" &&
            r.settlement == null &&
            w.chatSessionId !== sid &&
            !["failed", "unavailable", "unexpected", "stopping"].includes(
              r.state,
            ),
        ),
      };
    });
}
function escalation(a, sid, w) {
  if (
    a.state !== "open" ||
    a.worker.dispatchId !== w.id ||
    !a.allowedActions.length
  )
    return null;
  if (a.expiresAt && Date.parse(a.expiresAt) <= Date.now()) return null;
  return {
    type: "worker",
    id: a.approvalId,
    dispatch: w.id,
    sid,
    source: w.title,
    hash: digest(a),
    details: [
      a.summary.tool,
      a.summary.title,
      a.summary.detail,
      a.summary.reason,
    ]
      .filter(Boolean)
      .join("\n"),
    choices: a.allowedActions.map((id) => ({
      id,
      label: id === "allow" ? "仅本次允许" : "拒绝",
      intent: id === "allow" ? "allow_once" : "reject_once",
    })),
  };
}
async function snapshot(call, sid) {
  const p = await page(call, sid);
  const data = describe(p);
  data.prompts = await prompts(call, p, "Home Chat");
  // Never export command text, arguments, invocation metadata or child transcripts.
  data.background = (p.backgroundTasks?.tasks || [])
    .filter((t) => !["idle", "done"].includes(t.state))
    .map((t) => ({
      kind: t.kind === "agent" ? "agent" : "command",
      start: t.startedAt,
    }));
  const meta = {};
  data.workers = [];
  data.dockAvailable = false;
  data.partial = false;
  try {
    data.workers = await workers(call, sid, meta);
    data.partial = meta.partial;
    data.dockAvailable = true;
  } catch {
    data.partial = true;
  }
  const open = data.workers.filter(
    (w) =>
      !["failed", "stopping", "unavailable", "unexpected"].includes(w.state),
  );
  if (open.length) {
    const seen = new Set();
    try {
      for (const a of await call.approvals(sid)) {
        const w = open.find((w) => w.id === a.worker.dispatchId);
        if (
          w &&
          !w.settled &&
          w.dockState !== "stopping" &&
          a.state === "open"
        ) {
          w.dockState = "needs-you";
          const at = Date.parse(a.askedAt || a.at);
          if (Number.isFinite(at)) w.updated = at;
        }
        const q = w && escalation(a, sid, w);
        if (q) {
          seen.add(q.id);
          data.prompts.push(q);
        }
      }
    } catch {
      data.partial = true;
    }
    for (const w of open.filter((w) => w.sid && w.sid !== sid)) {
      try {
        const child = await page(call, w.sid);
        for (const ask of await prompts(call, child, w.title)) {
          if (!seen.has(ask.id)) data.prompts.push({ ...ask, dispatch: w.id });
        }
      } catch {
        data.partial = true;
      }
    }
  }
  let provider = [];
  try {
    provider = tray.provider(p.backgroundTasks);
  } catch {
    data.partial = true;
    meta.providerUnavailable = true;
  }
  const rows = data.workers.map((w, index) => ({
    id: w.orderId,
    index,
    kind: "worker",
    state: w.dockState,
    changedAt: w.updated,
  }));
  data.dock = tray.project(
    [...rows, ...(meta.extra || []), ...provider],
    data.now,
    p.backgroundTasks?.incomplete === true,
    !data.dockAvailable || meta.providerUnavailable,
    meta.elsewhere || 0,
  );
  return data;
}
async function mutate(call, p, method, fields, operation, fpMethod = method) {
  insist(Number.isInteger(p.fence) && p.fence > 0, "offline");
  const sessionId = p.sessionId;
  const envelope = {
    sessionId,
    clientOperationId: operation,
    expectedRuntimeFence: p.fence,
    payloadFingerprint: sdk.structuredAgentSessionPayloadFingerprint({
      method: fpMethod,
      sessionId,
      fields,
    }),
  };
  const r = await call(method, { envelope, ...fields });
  insist(r.ok === true, "refused");
  return r.value;
}
function answerFields(q, a) {
  const base = { itemId: q.id, expectedRevision: q.rev };
  if (q.type === "approval") {
    const chosen = q.choices.find((o) => o.id === a);
    insist(
      chosen && ["reject_once", "allow_once", "stop"].includes(chosen.intent),
    );
    return { ...base, optionId: chosen.id };
  }
  insist(
    q.type === "question" &&
      Array.isArray(a) &&
      a.length === q.questions.length,
  );
  const answers = q.questions.map((x, i) => {
    const val = a[i];
    if (!x.options.length) {
      insist(x.free && typeof val === "string" && val.trim());
      return { questionId: x.id, optionIds: [], other: val };
    }
    const custom = val && typeof val === "object" && !Array.isArray(val);
    const picks = custom ? val.picks : val;
    if (custom) {
      insist(
        x.free &&
          Object.keys(val).length === 2 &&
          typeof val.other === "string" &&
          val.other.trim() &&
          val.other.length <= 500 &&
          !val.other.includes("\x00"),
        "invalid",
      );
    }
    insist(
      Array.isArray(picks) &&
        (picks.length || custom) &&
        new Set(picks).size === picks.length &&
        (x.multi || picks.length + Number(!!custom) === 1) &&
        picks.every((id) => x.options.some((o) => o.id === id)),
    );
    return {
      questionId: x.id,
      optionIds: picks,
      ...(custom ? { other: val.other.trim() } : {}),
    };
  });
  return { ...base, answers };
}
async function upload(call, sid, img) {
  const bytes = Buffer.from(img.data, "base64");
  insist(
    bytes.length > 0 &&
      bytes.length <= 10 * 1024 * 1024 &&
      ["png", "jpeg", "webp", "gif"].includes(img.ext),
  );
  const { uploadId } = await call("agentSessionAttachment.uploadStart", {
    sessionId: sid,
    name: "screenshot." + img.ext,
    byteLength: bytes.length,
  });
  insist(uploadId, "upload");
  try {
    const chunk = 384 * 1024;
    for (let offset = 0; offset < bytes.length; offset += chunk) {
      await call("agentSessionAttachment.uploadAppend", {
        uploadId,
        offset,
        contentBase64: bytes
          .subarray(offset, offset + chunk)
          .toString("base64"),
      });
    }
    const result = await call("agentSessionAttachment.uploadCommit", {
      uploadId,
    });
    insist(result.path && result.byteLength === bytes.length, "upload");
    return { type: "image-ref", path: result.path };
  } catch (e) {
    await call("agentSessionAttachment.uploadAbort", { uploadId }).catch(
      () => {},
    );
    throw e;
  }
}
async function verifyPath(call, root, path, destination) {
  insist(Array.isArray(path) && path.length > 0 && path.length <= 6 && root);
  let parent = root;
  const seen = new Set([root]);
  for (const edge of path) {
    insist(
      edge.parent === parent &&
        edge.sid &&
        edge.dispatch &&
        !seen.has(edge.sid),
    );
    const current = await page(call, parent);
    insist(current.epoch === edge.epoch);
    const links = await workers(call, parent);
    insist(
      links.some(
        (w) =>
          w.selectable &&
          w.id === edge.dispatch &&
          w.sid === edge.sid &&
          (w.start ?? null) === edge.start,
      ),
    );
    seen.add(edge.sid);
    parent = edge.sid;
  }
  insist(parent === destination);
}
async function handle(call, input) {
  const { home, op, target, answer } = input;
  insist(typeof home === "string" && home);
  if (input.path) {
    await verifyPath(call, input.root, input.path, home);
    if (input.epoch) insist((await page(call, home)).epoch === input.epoch);
  }
  if (op === "verifyPath") {
    insist(input.path && input.epoch);
    return { ok: true };
  }
  if (op === "snapshot") {
    const view = await snapshot(call, home);
    if (input.path && input.epoch) insist(view.epoch === input.epoch);
    return view;
  }
  const oid = sdk.createStructuredAgentSessionOperationId(crypto.randomUUID);
  if (op === "taskMessage" || op === "images") {
    if (op === "taskMessage") {
      insist(
        input.path &&
          input.epoch &&
          typeof input.text === "string" &&
          input.text.trim() &&
          Buffer.byteLength(input.text) <= 24000 &&
          !input.text.includes("\0"),
      );
      if (input.steer) insist(input.turn);
    } else {
      insist(
        input.images?.length > 0 &&
          input.images.length <= 6 &&
          typeof input.text === "string",
      );
      const opts = await call("agentSession.options", { sessionId: home });
      insist(opts.acceptsImages === true, "unsupported");
    }
    const blocks = [];
    if (input.text.trim()) blocks.push({ type: "text", text: input.text });
    if (op === "images")
      for (const img of input.images)
        blocks.push(await upload(call, home, img));
    if (op === "images" && input.path)
      await verifyPath(call, input.root, input.path, home);
    const p = await page(call, home);
    if (input.path) insist(p.epoch === input.epoch);
    if (input.steer)
      insist(running(p) && p.latestTurn.turn.turnId === input.turn);
    let r;
    try {
      r = await mutate(
        call,
        p,
        "agentSession.send",
        {
          body: { kind: "message", role: "user", blocks },
          ...(input.steer ? {} : { delivery: "queue-if-active" }),
        },
        oid,
      );
    } catch (err) {
      // Lost acknowledgement: recover only a matching journal record. Never replay.
      if (err.reason) throw err;
      const current = await page(call, home);
      const queued = current.queuedMessages?.find(
        (row) => row.messageId === oid,
      );
      const submission = current.submissions?.find(
        (row) => row.clientMessageId === oid,
      );
      insist(
        queued?.state === "waiting" || submission?.dispatchState === "accepted",
        "unconfirmed",
      );
      r = { clientMessageId: oid, queued, submission };
    }
    insist(
      r?.clientMessageId &&
        !["unknown", "rejected"].includes(r.submission?.dispatchState),
      "unconfirmed",
    );
    return {
      message: r.clientMessageId,
      queued: r.queued?.state === "waiting",
    };
  }
  insist(target && typeof target === "object");
  if (op === "workerStop" || target.dispatch) {
    const w = (await workers(call, home)).find((x) => x.id === target.dispatch);
    insist(w);
    if (op === "workerStop") {
      insist(w.stop && w.start === target.start && target.sid === home);
      const r = await call("orchestration.workerDockStop", {
        party: "orca_session_id:" + home,
        dispatch: w.id,
        requestId: oid,
      });
      insist(
        r?.dispatchId === w.id && r.state === "stopped" && !r.alreadySettled,
        "unconfirmed",
      );
      return { requested: true };
    }
    if (op === "resolve" && target.type === "worker") {
      const found = (await call.approvals(home)).find(
        (x) => x.approvalId === target.id && x.worker.dispatchId === w.id,
      );
      const q = found && escalation(found, home, w);
      insist(
        q &&
          q.hash === target.hash &&
          q.choices.some((o) => o.id === answer) &&
          target.sid === home,
      );
      const r = await call("orchestration.approvalAnswer", {
        dispatch: w.id,
        prompt: q.id,
        decision: answer,
      });
      insist(r?.dispatchId === w.id && r.decision === answer, "unconfirmed");
      return { resolved: true };
    }
    insist(w.sid === target.sid && op === "resolve");
  } else insist(target.sid === home);
  const p = await page(call, target.sid);
  insist(same(p, target));
  if (op === "stop") {
    insist(running(p));
    const r = await mutate(
      call,
      p,
      "agentSession.cancel",
      { turnId: target.turn },
      oid,
    );
    insist(r?.cancelled && r.turnId === target.turn, "unconfirmed");
    return { requested: true };
  }
  if (op === "withdraw") {
    insist(
      queue(p).some(
        (x) => x.id === target.id && x.hash === target.hash && x.allow,
      ),
    );
    const r = await mutate(
      call,
      p,
      "agentSession.queuedMessageDelete",
      { messageId: target.id },
      oid,
    );
    insist(r?.deleted && r.messageId === target.id, "unconfirmed");
    return { deleted: true };
  }
  insist(op === "resolve");
  const q = (await prompts(call, p, "")).find(
    (x) =>
      x.id === target.id &&
      x.hash === target.hash &&
      x.rev === target.rev &&
      x.type === target.type,
  );
  insist(q);
  const method =
    q.type === "approval"
      ? "agentSession.respondToApproval"
      : "agentSession.respondToQuestion";
  const r = await mutate(
    call,
    p,
    method,
    answerFields(q, answer),
    oid,
    "agentSession.respondTo:" + q.type,
  );
  insist(
    r?.itemId === q.id && r.resolution?.state === "resolved",
    "unconfirmed",
  );
  return { resolved: true };
}
async function run(input) {
  const conn = openConnection();
  try {
    return { ok: true, result: await handle(transport(conn), input) };
  } catch (e) {
    return { ok: false, error: e.reason || "unknown" };
  }
}
if (require.main === module) {
  const lines = require("node:readline").createInterface({
    input: process.stdin,
  });
  (async () => {
    for await (const line of lines) {
      try {
        console.log(JSON.stringify(await run(JSON.parse(line))));
      } catch {
        console.log('{"ok":false,"error":"unavailable"}');
      }
    }
  })();
}
module.exports = { handle, snapshot, answerFields, describe, transport, run };
