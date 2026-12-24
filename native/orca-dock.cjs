// Orca bf576cf67d6fdef3cbe7ed931af20c9fce2825f1 display functions. MIT license in orca-dock.LICENSE.
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// run.ts
var run_exports = {};
__export(run_exports, {
  project: () => project,
  provider: () => provider
});
module.exports = __toCommonJS(run_exports);

// src/renderer/src/components/native-chat/tools/tasks/dock/worker-dock-labels.ts
function workerDockStateLabel(t, state) {
  switch (state) {
    case "waiting":
    case "coordinator":
      return t("components.native-chat.workerDock.coordinator", "Waiting on coordinator");
    case "starting":
      return t("components.native-chat.workerDock.starting", "Starting");
    case "running":
      return t("components.native-chat.workerDock.running", "Running");
    case "idle":
      return t("components.native-chat.workerDock.idle", "Idle");
    case "saving":
      return t("components.native-chat.workerDock.saving", "Saving result\u2026");
    case "failed":
      return t("components.native-chat.workerDock.failed", "Failed");
    case "unexpected":
      return t("components.native-chat.workerDock.unexpected", "Stopped unexpectedly");
    case "stopping":
      return t("components.native-chat.workerDock.stopping", "Stopping\u2026");
    case "unavailable":
      return t("components.native-chat.workerDock.unavailableState", "Status unavailable");
    case "needs-you":
      return t("components.native-chat.workerDock.needsYou", "Waiting on you");
  }
}
function workerDockKindLabel(t, kind) {
  switch (kind) {
    case "worker":
      return t("components.native-chat.workerDock.worker", "Worker");
    case "command":
      return t("components.native-chat.workerDock.command", "Command");
    case "workflow":
      return t("components.native-chat.workerDock.workflow", "Workflow");
    case "monitor":
      return t("components.native-chat.workerDock.monitor", "Monitor");
    case "agent":
      return t("components.native-chat.workerDock.agent", "Subagent");
    default:
      return t("components.native-chat.workerDock.task", "Task");
  }
}
function workerDockIsSubagentKind(kind) {
  return kind === "agent";
}
function workerDockIsAgentKind(kind) {
  return kind === void 0 || kind === "worker" || kind === "agent";
}
function workerDockWorkerCount(t, count) {
  return t("components.native-chat.workerDock.workerCount", "{{count}} workers", {
    count,
    defaultValue_one: "{{count}} worker"
  });
}
function workerDockSubagentCount(t, count) {
  return t("components.native-chat.workerDock.subagentCount", "{{count}} subagents", {
    count,
    defaultValue_one: "{{count}} subagent"
  });
}
function workerDockBackgroundCommandCount(t, count) {
  return t(
    "components.native-chat.workerDock.backgroundCommandCount",
    "{{count}} background commands",
    {
      count,
      defaultValue_one: "{{count}} background command"
    }
  );
}
function workerDockCommandCount(t, count) {
  return t("components.native-chat.workerDock.commandCount", "{{count}} commands", {
    count,
    defaultValue_one: "{{count}} command"
  });
}
function workerDockMixedCount(t, workers, commands, spoken) {
  return spoken ? t("components.native-chat.workerDock.mixedCountSpoken", "{{workers}}, {{commands}}", {
    workers,
    commands
  }) : t("components.native-chat.workerDock.mixedCount", "{{workers}} \xB7 {{commands}}", {
    workers,
    commands
  });
}
function workerDockJoinCounts(t, parts, spoken) {
  if (parts.length === 0) {
    return "";
  }
  return parts.reduce((acc, part) => workerDockMixedCount(t, acc, part, spoken));
}
function workerDockEmptyCopy(t, unlisted) {
  return unlisted ? {
    title: t("components.native-chat.workerDock.unlisted", "Background work running"),
    note: t(
      "components.native-chat.workerDock.unlistedDetail",
      "Some background work isn\u2019t listed here"
    )
  } : {
    title: t("components.native-chat.workerDock.unread", "Workers couldn\u2019t load"),
    note: t(
      "components.native-chat.workerDock.unreadDetail",
      "Workers will show here once they load"
    )
  };
}

// src/renderer/src/components/native-chat/tools/tasks/dock/worker-dock-summary.ts
function workerDockCountText(t, workers, subagents, commands) {
  if (!workers && !subagents && !commands) {
    return { chip: "", spoken: "" };
  }
  const chipParts = [];
  const spokenParts = [];
  if (workers) {
    const text = workerDockWorkerCount(t, workers);
    chipParts.push(text);
    spokenParts.push(text);
  }
  if (subagents) {
    const text = workerDockSubagentCount(t, subagents);
    chipParts.push(text);
    spokenParts.push(text);
  }
  if (commands) {
    const background = workerDockBackgroundCommandCount(t, commands);
    spokenParts.push(background);
    chipParts.push(workers || subagents ? workerDockCommandCount(t, commands) : background);
  }
  return {
    chip: workerDockJoinCounts(t, chipParts, false),
    spoken: workerDockJoinCounts(t, spokenParts, true)
  };
}
function workerDockSummary(identities, rows, t) {
  let failures = 0;
  let needsYou = 0;
  let running = 0;
  let workers = 0;
  let subagents = 0;
  const kinds = /* @__PURE__ */ new Set();
  for (const row of identities) {
    const kind = row.kind ?? rows.get(row.id)?.kind ?? "worker";
    kinds.add(kind);
    if (workerDockIsSubagentKind(kind)) {
      subagents++;
    } else if (workerDockIsAgentKind(kind)) {
      workers++;
    }
    if (row.state === "failed" || row.state === "unexpected") {
      failures++;
    } else if (row.state === "needs-you") {
      needsYou++;
    } else if (row.state === "running" || row.state === "starting" || row.state === "stopping") {
      running++;
    }
  }
  const total = identities.length;
  const commands = total - workers - subagents;
  const { chip, spoken } = workerDockCountText(t, workers, subagents, commands);
  const status = failures ? t("components.native-chat.workerDock.failedCount", "{{count}} failed", { count: failures }) : needsYou ? t("components.native-chat.workerDock.needsYouCount", "{{count}} needs you", {
    count: needsYou
  }) : running ? t("components.native-chat.workerDock.runningCount", "{{count}} running", {
    count: running
  }) : "";
  return {
    failures,
    needsYou,
    running,
    mixed: kinds.size > 1,
    total,
    workers,
    subagents,
    commands,
    label: chip,
    spoken,
    count: [spoken, status].filter(Boolean).join(" \xB7 ")
  };
}
function workerDockChipLabel(t, {
  summary,
  rows,
  empty
}) {
  if (empty !== null) {
    return empty;
  }
  if (!summary.total) {
    return workerDockCountText(t, rows.workers, rows.subagents, rows.commands).chip;
  }
  if (summary.failures === summary.total) {
    return t("components.native-chat.workerDock.failedCount", "{{count}} failed", {
      count: summary.failures
    });
  }
  const singleAgentCategory = !(summary.workers > 0 && summary.subagents > 0);
  const attention = summary.failures + summary.needsYou;
  if (attention) {
    const needsYou = t("components.native-chat.workerDock.needsYouCount", "{{count}} needs you", {
      count: attention
    });
    return attention === summary.total && !summary.commands && singleAgentCategory ? needsYou : [needsYou, summary.label].join(" \xB7 ");
  }
  return summary.running && !summary.commands && singleAgentCategory ? t("components.native-chat.workerDock.runningCount", "{{count}} running", {
    count: summary.running
  }) : summary.label;
}

// src/renderer/src/components/native-chat/tools/tasks/dock/worker-dock-card-order.ts
function workerDockGlyph(row) {
  if (row.retired) {
    return "done";
  }
  switch (row.state) {
    case "needs-you":
      return "ask";
    case "failed":
    case "unexpected":
      return "failed";
    case "starting":
    case "running":
    case "saving":
    case "stopping":
      return "running";
    case "waiting":
    case "coordinator":
    case "unavailable":
      return "queued";
    case "idle":
      return "done";
  }
}
var TIER = { ask: 0, failed: 1, running: 2, queued: 3, done: 4 };
function compareWorkerDockCardRows(a, b) {
  const aChanged = a.changedAt ?? null;
  const bChanged = b.changedAt ?? null;
  return TIER[workerDockGlyph(a)] - TIER[workerDockGlyph(b)] || Number(aChanged === null) - Number(bChanged === null) || (bChanged ?? 0) - (aChanged ?? 0) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
}

// src/shared/time-format/short-time-ago.ts
var shortUnit = { minute: "m", hour: "h", day: "d" };
function formatEnglishAge(value, unit) {
  return unit === "second" ? "now" : `${value}${shortUnit[unit]}`;
}
function formatShortTimeAgo(ts, now = Date.now(), format = formatEnglishAge) {
  const delta = now - ts;
  if (delta < 6e4) {
    return format(0, "second");
  }
  const minutes = Math.floor(delta / 6e4);
  if (minutes < 60) {
    return format(minutes, "minute");
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    return format(hours, "hour");
  }
  return format(Math.floor(hours / 24), "day");
}

// src/shared/collections/grouped-by.ts
function groupedBy(items, keyOf) {
  const groups = /* @__PURE__ */ new Map();
  for (const item of items) {
    const key = keyOf(item);
    const group = groups.get(key);
    if (group) {
      group.push(item);
    } else {
      groups.set(key, [item]);
    }
  }
  return groups;
}

// src/shared/agent-status/child-work/agent-status-child-work-freshness.ts
function resolveAgentChildWorkFreshness(input) {
  if (input.membership === "settled" || input.state === "idle" || input.state === "done") {
    return input.state;
  }
  return input.parentEvidenceFresh && input.transportObservation === "live" ? input.state : "unverifiable";
}

// src/shared/agent-status/lifecycle/agent-lead-status-fold.ts
function foldAgentLeadStatus(input) {
  if (input.leadState === "waiting" || input.leadState === "blocked") {
    return { stateName: input.leadState };
  }
  if (input.childWorkLiveness === "waiting") {
    return { stateName: "waiting" };
  }
  if (input.leadState !== "done") {
    return { stateName: input.leadState };
  }
  if (input.childWorkLiveness === "working") {
    return { stateName: "working" };
  }
  if (input.childWorkLiveness === "monitoring") {
    return { stateName: "working", workingMode: "monitoring" };
  }
  return { stateName: "done" };
}

// src/shared/file-access/wsl-paths.ts
var SLASH_CHAR_CODE = "/".charCodeAt(0);
var BACKSLASH_CHAR_CODE = "\\".charCodeAt(0);

// src/shared/file-access/cross-platform-path.ts
var SLASH_CHAR_CODE2 = "/".charCodeAt(0);

// src/shared/git/paths/git-cquoted-path.ts
var utf8Decoder = new TextDecoder("utf-8", { ignoreBOM: true });

// src/shared/native-chat/tools/native-chat-begin-patch.ts
var END = "*** End Patch";
var END_LINE = `
${END}`;
var FILE_HEADER = /^\*\*\* (Add|Update|Delete) File: (.+)$/;
var FIRST_FILE_HEADER = new RegExp(FILE_HEADER.source, "m");

// src/shared/text/regex-escaping.ts
function escapeRegex(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// src/shared/cli/orca-cli-display-command.ts
var ORCA_CLI_SHELL_LAUNCHER = '"${ORCA_CLI_COMMAND:-orca}"';
var RUN_PREFIX = String.raw`(?:^|[;&|(\n])(?:[ \t]*(?:(?:if|then|elif|else|do|while|until|!|\{)(?=[ \t])|[A-Za-z_]\w*=(?:[^\s;&|()'"\\]|\\.|'[^']*'|"(?:\\[\s\S]|[^"\\])*")*(?=[ \t])|timeout[ \t]+[^\s;&|()'"]+(?=[ \t])))*[ \t]*`;
var LAUNCHER_AT_RUN_POSITION = new RegExp(
  String.raw`(${RUN_PREFIX})${escapeRegex(ORCA_CLI_SHELL_LAUNCHER)}|'[^']*(?:'|$)|"(?:\\[\s\S]|[^"\\])*(?:"|$)|\\[\s\S]`,
  "g"
);

// src/shared/cli/orca-cli-invocations.ts
var ORCA_ORCHESTRATION_WAIT_COMMAND = "orca orchestration check --wait";

// src/shared/agent-status/child-work/agent-status-child-work-liveness.ts
function isAgentChildWorkKind(kind) {
  return kind === "agent";
}
function isAgentChildWork(child) {
  return isAgentChildWorkKind(child.kind) || child.operation?.input === ORCA_ORCHESTRATION_WAIT_COMMAND;
}
function isLiveChildWork(child) {
  return child.state !== "done" && child.state !== "idle";
}
function isWaitingChildWork(child) {
  return child.state === "waiting";
}
function agentChildWorkLivenessFromEvidence(evidence) {
  if (evidence.hasWaitingChildWork) {
    return "waiting";
  }
  if (evidence.hasLiveAgentWork) {
    return "working";
  }
  return evidence.hasLiveNonAgentWork ? "monitoring" : null;
}
function agentChildWorkLiveness(children) {
  let hasWaitingChildWork = false;
  let hasLiveAgentWork = false;
  let hasLiveNonAgentWork = false;
  for (const child of children ?? []) {
    if (!isLiveChildWork(child)) {
      continue;
    }
    hasWaitingChildWork ||= isWaitingChildWork(child);
    const agentWork = isAgentChildWork(child);
    hasLiveAgentWork ||= agentWork;
    hasLiveNonAgentWork ||= !agentWork;
  }
  return agentChildWorkLivenessFromEvidence({
    hasWaitingChildWork,
    hasLiveAgentWork,
    hasLiveNonAgentWork
  });
}

// src/shared/agent-status/child-work/agent-status-child-work-display.ts
function agentChildWorkOwnedLiveness(ownedByOwner, ownerId) {
  const direct = ownedByOwner.get(ownerId);
  if (!direct || direct.length === 0) {
    return null;
  }
  const seen = /* @__PURE__ */ new Set([ownerId]);
  const frontier = [ownerId];
  const liveDescendants = [];
  for (let owner = frontier.pop(); owner !== void 0; owner = frontier.pop()) {
    for (const view of ownedByOwner.get(owner) ?? []) {
      if (!seen.has(view.id)) {
        seen.add(view.id);
        frontier.push(view.id);
        if (view.membership === "live") {
          liveDescendants.push(view);
        }
      }
    }
  }
  return agentChildWorkLiveness(liveDescendants);
}
var SETTLED_DISPLAY_STATE = {
  succeeded: "done",
  failed: "failed",
  cancelled: "interrupted",
  // Neutral: an ending the lane cannot classify asserts nothing.
  unknown: "idle"
};
function deriveAgentChildDisplayState(view, ownedLiveness) {
  if (view.state === "unverifiable") {
    return "unverifiable";
  }
  if (view.state === "monitoring") {
    return "monitoring";
  }
  const leadState = view.membership === "settled" || view.state === "done" || view.state === "idle" ? "done" : view.state;
  const foldInput = { leadState, childWorkLiveness: ownedLiveness, interrupted: false };
  const folded = foldAgentLeadStatus(foldInput);
  if (folded.stateName !== "done") {
    return folded.workingMode ?? folded.stateName;
  }
  return view.membership === "live" ? "idle" : SETTLED_DISPLAY_STATE[view.outcome ?? "unknown"];
}
function agentChildRunStateFor(displayState) {
  switch (displayState) {
    case "failed":
      return "blocked";
    case "interrupted":
      return "idle";
    case "working":
    case "monitoring":
    case "waiting":
    case "blocked":
    case "done":
    case "idle":
    case "unverifiable":
      return displayState;
  }
}

// src/shared/agent-status/child-work/agent-child-work-stop-targets.ts
function agentChildWorkViewOffersStop(view) {
  return view.membership !== "settled" && view.stoppable && view.providerId !== void 0;
}

// src/shared/agent-status/contracts/agent-status-freshness.ts
var AGENT_STATUS_STALE_AFTER_MS = 30 * 60 * 1e3;
var AGENT_STATUS_HYDRATE_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1e3;

// src/shared/agent-status/presentation/agent-child-row-name.ts
var PLACEHOLDER_LABELS = /* @__PURE__ */ new Set(["unknown", "untitled", "task", "subagent"]);
function usableAgentChildLabel(value) {
  const trimmed = value?.trim();
  return trimmed && !PLACEHOLDER_LABELS.has(trimmed.toLowerCase()) ? trimmed : void 0;
}
function childName(source) {
  const label = usableAgentChildLabel(source.description) ?? (source.name === source.agentType ? void 0 : usableAgentChildLabel(source.name));
  const idSuffix = label || source.kind !== "agent" ? void 0 : source.id.split("-").at(-1)?.trim().slice(-12);
  return {
    name: label ?? usableAgentChildLabel(source.agentType) ?? "",
    ...idSuffix ? { idSuffix } : {}
  };
}

// src/shared/agent-status/presentation/agent-child-row-model.ts
function withFreshness(displayState, context) {
  if (displayState === "done" || displayState === "failed" || displayState === "interrupted" || displayState === "idle") {
    return displayState;
  }
  return resolveAgentChildWorkFreshness({
    state: displayState,
    membership: "live",
    parentEvidenceFresh: context.parentEvidenceFresh,
    transportObservation: context.transportObservation
  });
}
function roleDetail(source) {
  if (source.kind !== "agent") {
    return null;
  }
  const agentType = source.agentType ?? "unknown";
  return agentType.trim() === "default" || source.name.trim() === agentType.trim() ? null : { kind: "role", agentType };
}
function messageOrRole(source) {
  const text = source.lastMessage?.trim();
  return text ? { kind: "message", text } : roleDetail(source);
}
function agentChildRowDetail(source, displayState) {
  if (source.evidence === "run-state") {
    return displayState === "waiting" || displayState === "blocked" || displayState === "unverifiable" ? { kind: "reason", state: displayState } : null;
  }
  switch (displayState) {
    case "unverifiable":
      return { kind: "no-update" };
    case "monitoring":
      return source.kind === "agent" ? { kind: "monitoring" } : null;
    case "working":
    case "waiting":
      return source.operation ? {
        kind: "operation",
        toolName: source.operation.toolName,
        ...source.operation.input !== void 0 ? { input: source.operation.input } : {}
      } : messageOrRole(source);
    case "blocked":
    case "done":
    case "failed":
      return messageOrRole(source);
    case "interrupted":
      return roleDetail(source);
    case "idle":
      return source.settled ? { kind: "ended" } : roleDetail(source);
  }
}
function rowFromView(view, ownedByOwner, context, path) {
  const displayState = withFreshness(
    deriveAgentChildDisplayState(view, agentChildWorkOwnedLiveness(ownedByOwner, view.id)),
    context
  );
  const settled = view.membership === "settled";
  const named = childName({ ...view, id: view.providerId ?? view.id });
  const ownedChildren = ownedByOwner.get(view.id);
  let owned = [];
  if (ownedChildren && ownedChildren.length > 0) {
    const nextPath = new Set(path).add(view.id);
    owned = ownedChildren.filter((ownedChild) => !nextPath.has(ownedChild.id)).map((ownedChild) => rowFromView(ownedChild, ownedByOwner, context, nextPath));
  }
  return {
    id: view.id,
    ...view.providerId !== void 0 ? { providerId: view.providerId } : {},
    kind: view.kind,
    displayState,
    ...named,
    ...view.agentType !== void 0 ? { agentType: view.agentType } : {},
    ...view.model !== void 0 ? { model: view.model } : {},
    detail: agentChildRowDetail(
      {
        evidence: "child",
        kind: view.kind,
        name: named.name,
        agentType: view.agentType,
        operation: view.operation,
        lastMessage: view.lastMessage,
        settled
      },
      displayState
    ),
    firstObservedAt: view.firstObservedAt,
    observedAt: view.observedAt,
    recencyAt: view.observedAt + context.hostClockOffsetMs,
    ...view.settledAt !== void 0 ? { settledAt: view.settledAt } : {},
    ...view.totalTokens !== void 0 ? { totalTokens: view.totalTokens } : {},
    canStop: agentChildWorkViewOffersStop(view),
    settled,
    owned
  };
}
function buildAgentChildRowModels(views, context) {
  const ownedByOwner = groupedBy(views, (view) => view.parentChildWorkId);
  return (ownedByOwner.get(void 0) ?? []).map(
    (view) => rowFromView(view, ownedByOwner, context, /* @__PURE__ */ new Set())
  );
}
function legacyTaskDisplayState(task, settled) {
  if (task.state) {
    return task.state;
  }
  if (settled) {
    return "done";
  }
  return task.kind === "monitor" ? "monitoring" : "working";
}
function legacyTaskRow(task, settled) {
  const displayState = legacyTaskDisplayState(task, settled);
  const named = childName({ ...task, agentType: task.name });
  const name = named.name;
  const startedAt = task.startedAt ?? 0;
  return {
    id: task.id,
    providerId: task.id,
    kind: task.kind,
    displayState,
    ...name ? named : { name },
    detail: agentChildRowDetail(
      { evidence: "run-state", kind: task.kind, name, settled },
      displayState
    ),
    firstObservedAt: startedAt,
    recencyAt: startedAt,
    ...task.totalTokens !== void 0 ? { totalTokens: task.totalTokens } : {},
    // Absent means stoppable: a host predating the field published only rows its stop could act on.
    canStop: task.stoppable !== false,
    settled,
    owned: []
  };
}
function buildLegacyTaskRowModels(tasks, settledTasks) {
  const rows = /* @__PURE__ */ new Map();
  for (const [roster, settled] of [
    [settledTasks, true],
    [tasks, false]
  ]) {
    for (const task of roster) {
      rows.set(task.id, legacyTaskRow(task, settled));
    }
  }
  return [...rows.values()];
}

// src/shared/agent-status/presentation/background-tasks/background-task-roster.ts
var KIND_ORDER = ["agent", "command", "monitor", "workflow", "unknown"];
function backgroundTaskKindLabel(kind, say) {
  switch (kind) {
    case "agent":
      return say("agent");
    case "workflow":
      return say("workflow");
    case "command":
      return say("command");
    case "monitor":
      return say("monitor");
    case "unknown":
      return say("task");
  }
}
function groupRosterEntries(entries) {
  entries.sort((left, right) => {
    const startDelta = left.row.firstObservedAt - right.row.firstObservedAt;
    return startDelta !== 0 ? startDelta : left.row.id < right.row.id ? -1 : 1;
  });
  return KIND_ORDER.map((kind) => ({
    kind,
    tasks: entries.filter((entry) => entry.row.kind === kind)
  })).filter((group) => group.tasks.length > 0);
}
function rosterEntries(rows) {
  return groupRosterEntries(
    rows.map((row) => ({ row, state: agentChildRunStateFor(row.displayState) }))
  );
}
function buildBackgroundTaskGroups(tasks, settledTasks, say) {
  return rosterEntries(
    buildLegacyTaskRowModels(tasks, settledTasks).map(
      (row) => row.name ? row : { ...row, name: backgroundTaskKindLabel(row.kind, say) }
    )
  );
}
var REPORTED_ROW_CONTEXT = {
  parentEvidenceFresh: true,
  transportObservation: "live",
  parentObservedAt: 0,
  hostClockOffsetMs: 0
};
function buildBackgroundTaskGroupsFromViews(views, context = REPORTED_ROW_CONTEXT) {
  return rosterEntries(buildAgentChildRowModels(views, context));
}

// parts.ts
function workerDockElsewhereChip(t, own, ownShown, running) {
  if (!running) {
    return { ...own, elsewhereSpoken: "" };
  }
  const elsewhereSpoken = t(
    "components.native-chat.workerDock.elsewhereSpoken",
    "{{count}} workers running in other chats",
    { count: running, defaultValue_one: "{{count}} worker running in other chats" }
  );
  if (ownShown) {
    return {
      ...own,
      label: `${own.label} \xB7 +${running}`,
      spoken: `${own.spoken}, ${elsewhereSpoken}`,
      elsewhereSpoken
    };
  }
  const label = t("components.native-chat.workerDock.runningCount", "{{count}} running", {
    count: running
  });
  return { ...own, label, spoken: elsewhereSpoken, elsewhereSpoken };
}
function providerRowState(row) {
  switch (row.displayState) {
    case "failed":
      return "failed";
    case "interrupted":
      return "unexpected";
    case "idle":
    case "done":
      return "idle";
    case "unverifiable":
      return "unavailable";
    case "waiting":
    case "blocked":
      return "coordinator";
    case "monitoring":
    case "working":
      return "running";
  }
}

// run.ts
var tr = (_, fallback, o = {}) => (o.count === 1 && o.defaultValue_one || fallback).replace(
  /{{(\w+)}}/g,
  (_2, k) => String(o[k])
);
function provider(raw) {
  if (!raw || raw.state && raw.state !== "monitoring") return [];
  const groups = Array.isArray(raw.children) ? buildBackgroundTaskGroupsFromViews(raw.children) : buildBackgroundTaskGroups(raw.tasks ?? [], [], (x) => x);
  function expand(row) {
    return [
      {
        id: row.id,
        kind: row.kind,
        state: providerRowState(row),
        changedAt: row.settledAt ?? row.firstObservedAt ?? null
      },
      ...row.owned.flatMap(expand)
    ];
  }
  return groups.flatMap((g) => g.tasks.flatMap(({ row }) => expand(row)));
}
function project(rows, now, incomplete = false, unavailable = false, other = 0) {
  const list = rows.map((r) => {
    const state = workerDockStateLabel(tr, r.state) ? r.state : "unavailable";
    return { ...r, kind: r.kind ?? "worker", state };
  });
  const summary = workerDockSummary(list, /* @__PURE__ */ new Map(), tr);
  const shown = !!(list.length || incomplete || unavailable);
  const empty = !list.length && shown ? workerDockEmptyCopy(tr, incomplete).title : null;
  const own = workerDockChipLabel(tr, { summary, rows: summary, empty });
  const label = workerDockElsewhereChip(
    tr,
    { label: own, spoken: own },
    shown,
    other
  ).label;
  list.sort(compareWorkerDockCardRows);
  const glyph = list.length ? workerDockGlyph(list[0]) : incomplete || other ? "running" : "unknown";
  const terminal = summary.commands > 0 && !summary.subagents && !summary.workers;
  const isCommand = (r) => r.kind !== "worker" && r.kind !== "agent";
  const children = list.sort((a, b) => Number(isCommand(a)) - Number(isCommand(b))).map((r) => ({
    ...r.index != null ? { index: r.index } : {},
    kind: r.kind,
    state: r.state,
    glyph: workerDockGlyph(r),
    label: workerDockStateLabel(tr, r.state),
    type: workerDockKindLabel(tr, r.kind),
    age: r.changedAt ? formatShortTimeAgo(r.changedAt, now) : ""
  }));
  return {
    label,
    other,
    shown: !!(shown || other),
    glyph: terminal && glyph === "running" ? "terminal" : glyph,
    running: summary.running,
    needs: summary.needsYou,
    failed: summary.failures,
    children
  };
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  project,
  provider
});
