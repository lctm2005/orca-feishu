import {
  workerDockSummary,
  workerDockChipLabel,
} from "@dock/worker-dock-summary";
import {
  workerDockStateLabel,
  workerDockKindLabel,
  workerDockEmptyCopy,
} from "@dock/worker-dock-labels";
import {
  workerDockGlyph,
  compareWorkerDockCardRows,
} from "@dock/worker-dock-card-order";
import { formatShortTimeAgo } from "./src/shared/time-format/short-time-ago";
import {
  buildBackgroundTaskGroups,
  buildBackgroundTaskGroupsFromViews,
} from "./src/shared/agent-status/presentation/background-tasks/background-task-roster";
import { workerDockElsewhereChip, providerRowState } from "./parts";

const tr = (_, fallback, o = {}) =>
  ((o.count === 1 && o.defaultValue_one) || fallback).replace(
    /{{(\w+)}}/g,
    (_, k) => String(o[k]),
  );
export function provider(raw) {
  if (!raw || (raw.state && raw.state !== "monitoring")) return [];
  const groups = Array.isArray(raw.children)
    ? buildBackgroundTaskGroupsFromViews(raw.children)
    : buildBackgroundTaskGroups(raw.tasks ?? [], [], (x) => x);
  function expand(row) {
    return [
      {
        id: row.id,
        kind: row.kind,
        state: providerRowState(row),
        changedAt: row.settledAt ?? row.firstObservedAt ?? null,
      },
      ...row.owned.flatMap(expand),
    ];
  }
  return groups.flatMap((g) => g.tasks.flatMap(({ row }) => expand(row)));
}
export function project(
  rows,
  now,
  incomplete = false,
  unavailable = false,
  other = 0,
) {
  const list = rows.map((r) => {
    const state = workerDockStateLabel(tr, r.state) ? r.state : "unavailable";
    return { ...r, kind: r.kind ?? "worker", state };
  });
  const summary = workerDockSummary(list, new Map(), tr);
  const shown = !!(list.length || incomplete || unavailable);
  const empty =
    !list.length && shown ? workerDockEmptyCopy(tr, incomplete).title : null;
  const own = workerDockChipLabel(tr, { summary, rows: summary, empty });
  const label = workerDockElsewhereChip(
    tr,
    { label: own, spoken: own },
    shown,
    other,
  ).label;
  list.sort(compareWorkerDockCardRows);
  const glyph = list.length
    ? workerDockGlyph(list[0])
    : incomplete || other
      ? "running"
      : "unknown";
  const terminal =
    summary.commands > 0 && !summary.subagents && !summary.workers;
  const isCommand = (r) => r.kind !== "worker" && r.kind !== "agent";
  const children = list
    .sort((a, b) => Number(isCommand(a)) - Number(isCommand(b)))
    .map((r) => ({
      ...(r.index != null ? { index: r.index } : {}),
      kind: r.kind,
      state: r.state,
      glyph: workerDockGlyph(r),
      label: workerDockStateLabel(tr, r.state),
      type: workerDockKindLabel(tr, r.kind),
      age: r.changedAt ? formatShortTimeAgo(r.changedAt, now) : "",
    }));
  return {
    label,
    other,
    shown: !!(shown || other),
    glyph: terminal && glyph === "running" ? "terminal" : glyph,
    running: summary.running,
    needs: summary.needsYou,
    failed: summary.failures,
    children,
  };
}
