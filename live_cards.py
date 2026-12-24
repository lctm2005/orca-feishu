"""Feishu Card 2.0 views. Only opaque references and indices leave the host."""

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import panel
from cards import (
    OtherAnswerError,
    add_other,
    parse_picks,
    block,
    compact_text,
    md,
    prose,
    pt,
)
from richtext import wire_size


def plain(s):
    return {"tag": "div", "text": pt(str(s).strip() or "—")}


def duration(secs):
    s = int(max(0, secs))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s // 60 % 60:02d}m"


class View:
    def __init__(self, name, title, theme="blue", *, compact=False):
        self.compact = compact
        self.name = name
        self.title = title
        self.theme = theme
        self.elements = []
        self.actions = {}
        self.form = None

    def buttons(self, *entries):
        row = []
        for label, action, style in entries:
            key = "a" + str(len(self.actions))
            self.actions[key] = action
            row.append(
                dict(
                    tag="button",
                    type=style,
                    width="fill",
                    text=pt(label),
                    behaviors=[dict(type="callback", value={"action": key})],
                )
            )
        if row:
            self.elements.append(block(row))

    def render(self, ref):
        def bind(element):
            for behavior in element.get("behaviors", []):
                if behavior.get("type") == "callback":
                    behavior["value"]["ref"] = ref
            if element.get("tag") == "form":
                element["elements"][-1]["name"] = "submit_" + ref
            for child in element.get("columns", []) + element.get("elements", []):
                bind(child)

        for el in self.elements:
            bind(el)
        card = dict(
            schema="2.0",
            config={"update_multi": True, "width_mode": "default"},
            header=dict(template=self.theme, title=pt(f"{self.name} · {self.title}")),
            body={
                "direction": "vertical",
                "vertical_spacing": "8px",
                "elements": self.elements,
            },
        )
        if self.compact:
            del card["header"]
        return card


def identity(s):
    return {k: s.get(k) for k in ("sid", "epoch", "turn", "fence")}


def dock_running(worker):
    # Preserve idle dock state even when a subprocess is still outstanding.
    return (
        worker.get("dockState", worker.get("state"))
        in ("starting", "running", "stopping")
        if "dockState" in worker
        else worker.get("state") == "running"
    )


def dock_activity(workers, sep="/"):
    if any("dockState" in w for w in workers):
        return f"{sum(dock_running(w) for w in workers)} running · 共 {len(workers)}"
    return f"活跃 {sum(active_worker(w) for w in workers)}{sep}{len(workers)}"


def display_row(frame, v):
    if "index" in v:
        w = frame["workers"][v["index"]]
    else:
        w = dict(id=None, title=v["type"], agent=v["type"], stop=False)
    return dict(
        w,
        state=v["state"],
        dockLabel=v["label"],
        dockAge=v.get("age", ""),
        glyph=v["glyph"],
    )


def display_rows(s):
    dock = s.get("dock")
    if dock is None:
        return ordered_workers(s.get("workers", []))
    return [display_row(s, v) for v in dock["children"]]


def display_label(s, rows, sep="/"):
    return s["dock"]["label"] if s.get("dock") else dock_activity(rows, sep)


def active_worker(worker):
    if "dockState" in worker:
        return worker["dockState"] in ("starting", "running", "stopping", "saving")
    return worker["state"] in (
        "running",
        "background",
        "starting",
        "waiting",
        "saving",
        "needs-you",
        "stopping",
    )


def workers_active(s):
    if s.get("dock"):
        return any(v["glyph"] == "running" for v in s["dock"]["children"]) or s["dock"][
            "glyph"
        ] in ("running", "terminal")
    return any(active_worker(w) for w in s.get("workers", []))


def reset_label(s):
    value = s["limit"]
    if value == "unknown":
        return "暂未提供恢复时间"
    match = re.fullmatch(r"(\d{1,2}:\d{2}(?:am|pm)?)\s*\(([^)]+)\)", value, re.I)
    if match:
        try:
            hour, zone = match.groups()
            base = datetime.fromtimestamp(
                (s.get("start") or s["now"]) / 1000, ZoneInfo(zone)
            )
            clock = datetime.strptime(
                hour, "%I:%M%p" if hour[-1].isalpha() else "%H:%M"
            )
            target = base.replace(
                hour=clock.hour, minute=clock.minute, second=0, microsecond=0
            )
            if target < base - timedelta(minutes=1):
                target += timedelta(days=1)
            return (
                "预计恢复 "
                + target.astimezone(timezone(timedelta(hours=8))).strftime(
                    "%m/%d %H:%M"
                )
                + "（北京时间）"
            )
        except (ValueError, ZoneInfoNotFoundError):
            pass
    return "预计恢复 " + value


BACKGROUND = "后台执行中"


def state(s):
    if s.get("prompts"):
        return "等待你处理", "orange"
    if s.get("running"):
        if (s["now"] - s["last"]) >= 300000:
            return "超过 5 分钟无新活动", "orange"
        return "执行中", "blue"
    if s.get("working"):
        return "正在准备", "blue"
    if s.get("limit"):
        return "额度受限", "orange"
    if s.get("queue"):
        return ("队列已暂停", "orange") if s.get("paused") else ("排队中", "blue")
    if s.get("outcome") == "failure":
        return "执行失败", "red"
    if (
        s.get("outcome") in ("cancellation", "superseded")
        or s.get("state") == "interrupted"
    ):
        return "已中断", "grey"
    dock = s.get("dock")
    if dock and dock.get("shown"):
        return dock["label"], {
            "running": "blue",
            "terminal": "blue",
            "ask": "orange",
            "failed": "red",
            "queued": "orange",
            "done": "green",
        }.get(dock["glyph"], "grey")
    if workers_active(s):
        return BACKGROUND, "blue"
    if s.get("outcome") == "success":
        return "本轮完成", "green"
    return ("本轮已结束", "grey") if s.get("turn") else ("空闲", "grey")


def worker_target(w, s):
    return {
        "op": "workerStop",
        "target": {"sid": s["sid"], "dispatch": w["id"], "start": w["start"]},
    }


def phase_clock(s, label):
    """The background clock belongs to the oldest active worker, never a finished turn."""
    if s.get("dock") and label == s["dock"]["label"]:
        return None, None
    if label == BACKGROUND:
        start = min(
            (w["start"] for w in s["workers"] if active_worker(w) and w.get("start")),
            default=None,
        )
        return start, s["now"]
    return s.get("start"), s["now"] if s["running"] or s["working"] else s.get("end")


WORKER_LABELS = {
    "running": "执行中",
    "starting": "启动中",
    "waiting": "等待中",
    "idle": "空闲",
    "background": BACKGROUND,
    "coordinator": "等待协调者",
    "needs-you": "待确认",
    "saving": "保存中",
    "stopping": "停止中",
    "failed": "子任务执行失败",
    "unavailable": "不可用",
    "unexpected": "异常",
}

PAGE_SIZE = 5


def ordered_workers(workers):
    return sorted(
        workers,
        key=lambda w: (
            (0, w.get("start") or float("inf")) if active_worker(w) else (1, 0)
        ),
    )


def _column(width, *elements):
    col = dict(
        tag="column",
        width=width,
        vertical_align="center",
        vertical_spacing="2px",
        elements=list(elements),
    )
    if width == "weighted":
        col["weight"] = 1
    return col


def _line(text, color=None, small=False):
    result = plain(" ".join(text.split()))
    result["text"]["lines"] = 1
    if color:
        result["text"]["text_color"] = color
    if small:
        result["text"]["text_size"] = "notation"
    return result


def _fold_row(v, s, worker, index, stopping):
    state = worker["state"]
    agent = (worker.get("agent") or "Worker").lower()
    icon, color = {"claude": ("✳\ufe0e", "orange"), "codex": ("◈", "blue")}.get(
        agent, ("◉", "grey")
    )
    title = worker.get("title") or agent
    status = worker.get("dockLabel") or WORKER_LABELS.get(state, state)
    if worker["id"] in stopping:
        status = stopping[worker["id"]]
    elif "dockLabel" not in worker and active_worker(worker) and worker.get("start"):
        status += " " + duration((s["now"] - worker["start"]) / 1000)
    note = worker.get("note")
    if note and active_worker(worker) and worker["id"] not in stopping:
        status += " · " + compact_text(note)
    cols = [
        _column("16px", panel.single(icon, "center", color)),
        _column(
            "weighted", _line(compact_text(title)[:170]), _line(status, "grey", True)
        ),
    ]
    at = (
        worker.get("noteAt")
        if note and active_worker(worker)
        else worker.get("updated")
    )
    if "dockAge" in worker:
        if worker["dockAge"]:
            cols.append(_column("auto", _line(worker["dockAge"], "grey", True)))
    elif at:
        sec = max(0, (s["now"] - at) // 1000)
        ago = (
            "刚刚"
            if sec < 60
            else f"{sec // 60}m前"
            if sec < 3600
            else f"{sec // 3600}h前"
            if sec < 86400
            else f"{sec // 86400}d前"
        )
        cols.append(_column("auto", _line(ago, "grey", True)))
    if worker.get("stop") and worker.get("start") and worker["id"] not in stopping:
        key = "worker_stop_" + str(index)
        v.actions[key] = {"stop_one": worker_target(worker, s)["target"]}
        cols.append(
            _column(
                "auto",
                dict(
                    tag="button",
                    size="small",
                    type="danger_text",
                    text=pt("停止"),
                    behaviors=[dict(type="callback", value={"action": key})],
                ),
            )
        )
    return dict(
        tag="column_set", flex_mode="none", horizontal_spacing="8px", columns=cols
    )


def fold_workers(s):
    if s.get("dock"):
        return display_rows(s)
    # A failed dispatch can remain in the dock long after its item moves on.
    # Keep that history in /status, never infer an item state from a worker title.
    return [w for w in s.get("workers", []) if w["state"] != "failed" or w.get("stop")]


def fold_size(s):
    return len(s.get("items") or []) + len(fold_workers(s))


def worker_fold(v, s, line, page, stopping):
    items = s.get("items") or []
    workers = display_rows(s) if s.get("dock") else ordered_workers(fold_workers(s))
    pages = (len(items) + len(workers) + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(page, pages - 1)
    opened = page >= 0
    marker = "▴" if opened else "▾"
    activity = display_label(s, workers)
    summary = f"事项 {len(items)}" if items else ("" if activity in line else activity)
    v.actions["fold"] = {"fold": -1 if opened else 0}
    v.elements.append(
        dict(
            tag="interactive_container",
            width="fill",
            padding="3px 0px 3px 0px",
            behaviors=[dict(type="callback", value={"action": "fold"})],
            elements=[
                dict(
                    tag="column_set",
                    flex_mode="none",
                    horizontal_spacing="4px",
                    columns=[
                        _column("weighted", _line(line)),
                        _column(
                            "auto",
                            _line(f"{summary}　{marker}", "grey", True),
                        ),
                    ],
                )
            ],
        )
    )
    if not opened:
        return
    start = page * PAGE_SIZE
    end = start + PAGE_SIZE
    if start < len(items):
        v.elements.append(_line("Orca 事项", "grey", True))
        v.elements.extend(panel.item_line(i) for i in items[start:end])
    elif "items" in s and s["items"] is None:
        v.elements.append(_line("事项暂不可用", "grey", True))
    visible = workers[max(0, start - len(items)) : max(0, end - len(items))]
    if visible:
        v.elements.append(_line(f"子任务 · {activity}", "grey", True))
    for index, w in enumerate(visible):
        v.elements.append(_fold_row(v, s, w, index, stopping))
    if pages > 1:
        buttons = []
        if page:
            buttons.append(("上一页", {"fold": page - 1}, "default"))
        if page + 1 < pages:
            buttons.append(("下一页", {"fold": page + 1}, "default"))
        v.buttons(*buttons)


def heartbeat(name, s, *, page=-1, stopping=None):
    """One live line per turn. Keep controls and worker names in explicit views."""
    label, theme = state(s)
    now = s["now"]
    start, till = phase_clock(s, label)
    moving = theme == "blue" and (s["running"] or s["working"] or label == BACKGROUND)
    if moving:
        mark = "◐◓◑◒"[int((now - (start or 0)) / 3000) % 4]
    else:
        mark = {"green": "✓", "red": "✕", "orange": "◷"}.get(theme, "·")
    line = f"{mark}  {label}"
    if s.get("limit") and label == "额度受限":
        line += " · " + reset_label(s)
    elif start and till and not s.get("prompts"):
        line += " · " + duration((till - start) / 1000)
    v = View(name, label, theme, compact=True)
    if (
        not s.get("readonly")
        and (
            workers_active(s)
            or s["running"]
            or s["working"]
            or (s.get("dock") or {}).get("shown")
        )
        and fold_size(s)
    ):
        worker_fold(v, s, line, page, stopping or {})
    else:
        v.elements.append(plain(line))
        if "items" in s and s["items"] is None:
            v.elements.append(_line("事项暂不可用", "grey", True))
    if s.get("draft") and s["running"]:
        v.elements.append(md(prose(s["draft"])))
    return v


def overview(name, s, detail=False):
    title, theme = state(s)
    v = View(name, title, theme)
    lines = []
    active = s["running"] or s["working"]
    start, till = phase_clock(s, title)
    if start and till:
        label = "最长运行 " if title == BACKGROUND else "用时 "
        lines.append(label + duration((till - start) / 1000))
    elif title == BACKGROUND:
        lines.append("后台任务开始时间未知")
    if s.get("queue"):
        lines.append(f"排队 {len(s['queue'])} 条")
    if active and s.get("last"):
        lines.append("最近活动 " + duration((s["now"] - s["last"]) / 1000) + " 前")
    v.elements.append(
        plain(
            "　·　".join(lines)
            or ("正在读取运行进度" if active else "当前没有运行中的轮次")
        )
    )
    if s.get("limit") and not active:
        v.elements.append(plain(reset_label(s)))
    if s.get("draft") and active:
        v.elements.append(md(prose(s["draft"])))
    if s["prompts"]:
        v.elements.append(plain(f"待处理请求 {len(s['prompts'])} 项"))
    if s.get("items"):
        items = s["items"]
        v.elements.append(md(f"**Orca 事项 · {len(items)}**"))
        v.elements.extend(panel.item_line(i) for i in items[:PAGE_SIZE])
        if len(items) > PAGE_SIZE:
            v.elements.append(plain("更多事项请查看 /panel"))
    elif "items" in s and s["items"] is None:
        v.elements.append(plain("事项暂不可用，请稍后查看 /panel。"))
    workers = display_rows(s)
    if (s.get("dock") or {}).get("other"):
        v.elements.append(plain(f"其他会话 · {s['dock']['other']} running"))
    if workers:
        v.elements.append(md(f"**子任务 · {display_label(s, workers, ' / ')}**"))
        for w in workers[: 10 if detail else 4]:
            elapsed = ""
            if "dockAge" in w:
                elapsed = " · " + w["dockAge"] if w["dockAge"] else ""
            elif active_worker(w) and w.get("start"):
                elapsed = " · " + duration((s["now"] - w["start"]) / 1000)
            v.elements.append(
                plain(
                    f"{w.get('agent') or 'Worker'}　{compact_text(w['title'])[:75]} · {w.get('dockLabel') or WORKER_LABELS.get(w['state'], w['state'])}{elapsed}"
                )
            )
            if detail and w["stop"]:
                v.buttons(
                    (
                        "停止此子任务",
                        {"execute": worker_target(w, s)},
                        "default",
                    )
                )
        if len(workers) > (10 if detail else 4):
            v.elements.append(plain("更多子任务请在 Orca 查看"))
    if s.get("partial"):
        v.elements.append(plain("部分子任务状态不可用，请以 Orca 为准。"))
    if s.get("readonly"):
        return v
    buttons = []
    if s["running"]:
        stop = {"op": "stop", "target": identity(s)}
        buttons.append(
            (
                "停止本轮",
                {"execute": stop},
                "default",
            )
        )
    if s.get("workers") and not detail:
        buttons.append(("查看子任务", {"menu": "stop"}, "default"))
    if s["queue"]:
        buttons.append(("查看队列", {"menu": "queue"}, "default"))
    if buttons:
        v.buttons(*buttons)
    if detail and s["running"]:
        group = [
            w
            for w in workers
            if w["stop"]
            and w.get("start")
            and s.get("start")
            and w["start"] >= s["start"]
        ]
        if group and len(group) <= 10:
            v.buttons(
                (
                    f"停止本轮及 {len(group)} 个子任务",
                    {
                        "review": [stop] + [worker_target(w, s) for w in group],
                        "label": "停止本轮和以下子任务，先前已运行的子任务不受影响。\n"
                        + "\n".join(w["title"][:92] for w in group),
                    },
                    "danger",
                )
            )
    if detail and not buttons and not workers:
        v.elements.append(plain("没有可停止的任务"))
    return v


def queued(name, s, page=0):
    rows = s["queue"]
    v = View(name, f"待发送 · {len(rows)}")
    if not rows:
        v.elements.append(plain("当前没有排队消息。"))
    for row in rows[page * 5 : page * 5 + 5]:
        label = f"{row['position']}. {row.get('text') or '图片消息'}"
        v.elements.append(plain(label))
        if row["allow"]:
            action = {
                "op": "withdraw",
                "target": dict(identity(s), id=row["id"], hash=row["hash"]),
            }
            v.buttons(
                (
                    "撤回此条",
                    {"execute": action},
                    "default",
                )
            )
    nav = []
    if page:
        nav.append(("上一页", {"menu": "queue", "page": page - 1}, "default"))
    if (page + 1) * 5 < len(rows):
        nav.append(("下一页", {"menu": "queue", "page": page + 1}, "default"))
    v.buttons(*nav)
    return v


def confirm(name, action):
    v = View(name, "确认操作", "orange")
    v.elements.append(plain(action["label"]))
    if action.get("details"):
        v.elements.append(plain(action["details"]))
    destructive = action["review"][0]["op"] != "resolve"
    v.buttons(
        ("返回", {"back": True}, "default"),
        (
            "确认" + ("执行" if destructive else "提交"),
            {"commit": action["review"]},
            "danger" if destructive else "primary_filled",
        ),
    )
    return v


def notice(name, text, theme="grey"):
    v = View(name, "操作结果", theme)
    v.elements.append(plain(text))
    return v


def ask(name, q):
    is_question = q["type"] == "question"
    v = View(name, "等待作答" if is_question else "等待授权", "orange")
    v.elements.append(plain("来自　" + q["source"][:120]))
    if not is_question:
        text = q.get("details", "")
        if re.search(
            r"(?i)(?:authorization:\s*bearer|(?:token|password|api[_-]?key|secret)\s*[:=]|-----BEGIN [^\n]*PRIVATE KEY|sk-[a-z0-9_-]{18,})",
            text,
        ):
            v.elements.append(plain("请求可能包含敏感信息，请在原会话中核对并处理。"))
            return v
        v.elements.append(plain(text[:2500] or "未提供操作说明"))
        # Do not grant permissions against truncated or unspecified details.
        if not text.strip() or len(text) > 2500 or not q["choices"]:
            v.elements.append(plain("请在 Orca 查看完整请求并处理。"))
            return v
        for option in q["choices"]:
            allow = option["intent"] == "allow_once"
            label = (
                "仅本次允许"
                if allow
                else "停止本轮"
                if option["intent"] == "stop"
                else "拒绝本次"
            )
            payload = {"op": "resolve", "target": q, "answer": option["id"]}
            v.buttons(
                (
                    label,
                    {"execute": payload},
                    "default" if allow else "danger",
                )
            )
        return v
    questions = q["questions"]
    if not 1 <= len(questions) <= 5 or any(
        len(x["options"]) > 20
        or not (x["free"] or x["options"])
        or len(x["question"]) > 1200
        or any(len(o["label"]) > 200 for o in x["options"])
        for x in questions
    ):
        v.elements.append(plain("此问题请在原会话中作答。"))
        return v
    fields = []
    for i, x in enumerate(questions):
        fields.append(md(f"**{i + 1}.** " + prose(x["question"])))
        f = {"name": "q" + str(i), "required": True}
        if x["options"]:
            f.update(
                tag="multi_select_static" if x["multi"] else "select_static",
                width="fill",
                placeholder=pt("可多选" if x["multi"] else "请选择"),
                options=[
                    dict(value="v" + str(j), text=pt(o["label"]))
                    for j, o in enumerate(x["options"])
                ],
            )
        else:
            f.update(
                tag="input",
                input_type="multiline_text",
                max_length=1000,
                placeholder=pt("填写答案"),
            )
        fields.append(f)
        if x["options"] and x["free"]:
            add_other(fields, i)
    fields.append(
        dict(
            tag="button",
            type="primary_filled",
            text=pt("提交答案"),
            form_action_type="submit",
        )
    )
    if wire_size(fields) > 25500:
        v.elements.append(plain("题目过长，请在原会话查看完整问题并作答。"))
        return v
    v.elements.append(dict(tag="form", name="runtime_answers", elements=fields))
    v.form = q
    return v


def review(q, fields):
    required = {f"q{i}" for i in range(len(q["questions"]))}
    optional = {
        f"other{i}" for i, x in enumerate(q["questions"]) if x["options"] and x["free"]
    }
    if (
        not isinstance(fields, dict)
        or not required <= set(fields) <= required | optional
    ):
        raise ValueError()
    payload = []
    labels = []
    for i, x in enumerate(q["questions"]):
        val = fields[f"q{i}"]
        if x["options"]:
            chosen, extra = parse_picks(fields, i, x["options"], x["multi"], x["free"])
            ids = [o["id"] for o in chosen]
            payload.append({"picks": ids, "other": extra} if extra else ids)
            label = "、".join([o["label"] for o in chosen] + ([extra] if extra else []))
        else:
            if not isinstance(val, str) or not val.strip() or len(val) > 1000:
                raise ValueError()
            label = val.strip()
            payload.append(label)
        labels.append(f"{i + 1}. {x['question']}\n{label}")
    return {
        "review": [{"op": "resolve", "target": q, "answer": payload}],
        "label": "提交给 " + q["source"][:120],
        "details": "\n\n".join(labels),
    }
