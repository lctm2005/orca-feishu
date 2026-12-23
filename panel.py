"""Feishu rendering of one Orca bot. All navigation actions are ticket-scoped."""

import contextlib
import datetime as dt
import hashlib
import json
import sqlite3
import time
from pathlib import Path

from cards import block, compact_text, escaped, md, prose, pt
from richtext import wire_size

CN = dt.timezone(dt.timedelta(hours=8))
STATUS = {
    "needs_you": "待你处理",
    "planned": "计划中",
    "in_progress": "进行中",
    "waiting": "等待中",
    "canceled": "已取消",
    "done": "已完成",
}
BUCKETS = {
    "pending": ("needs_you",),
    "active": ("in_progress", "waiting", "planned"),
    "closed": ("done", "canceled"),
}


def when(ms):
    if not isinstance(ms, (float, int)) or not ms:
        return "暂无记录"
    return dt.datetime.fromtimestamp(ms / 1000, CN).strftime("%m/%d %H:%M")


def txt(s, n=74):
    s = " ".join(str(s or "").split())
    return escaped((s[:n] + "…" if len(s) > n else s) or "—")


def description(value):
    """Budget for two narrative blocks plus navigation in a detail card."""
    text = str(value or "").strip() or "—"
    rendered = prose(text)
    if wire_size(rendered) <= 12000:
        return rendered
    # Avoid an unfinished Markdown block when only a preview fits.
    return escaped(compact_text(text[:1500])[:900]) + "…\n\n内容过长，请在 Orca 查看全文。"


def soft(s):
    return "<font color='grey'>" + s + "</font>"


def detail(s):
    return dict(tag="markdown", content=soft(s), text_size="notation")


def nowms():
    return int(time.time() * 1000)


def native(bot):
    p = Path.home() / ".orca/bot-look-around.json"
    try:
        data = json.loads(p.read_text())["bots"][bot]
    except (OSError, KeyError, ValueError):
        return None
    data["_enabled"] = builtin_flags(bot)
    return data


def ideas(state):
    if state is None:
        return []
    return sorted(
        [
            s
            for s in state.get("suggestions", [])
            if s.get("status") == "open"
            and 0 <= nowms() - s["createdAt"] <= 72 * 3600000
        ],
        key=lambda s: -s["createdAt"],
    )


def latest(runs):
    if not runs:
        return "暂无记录"
    r = runs[-1]
    return (
        (
            "运行中"
            if not r.get("endedAt")
            else "上次未完成"
            if r.get("error")
            else "上次完成"
        )
        + " · "
        + when(r.get("endedAt") or r.get("startedAt"))
    )


class Screen:
    def __init__(self, app, title, ref, sub=""):
        self.ref = ref
        self.body = []
        self.actions = {}
        self.header = {
            "title": pt(title),
            "subtitle": pt(sub or app.name),
            "template": "default",
        }

    def act(self, action):
        k = "p" + str(len(self.actions))
        self.actions[k] = action
        return [{"type": "callback", "value": {"ref": self.ref, "action": k}}]

    def section(self, title, rows):
        self.body.append(
            {
                "tag": "column_set",
                "flex_mode": "none",
                "columns": [
                    {
                        "tag": "column",
                        "width": "weighted",
                        "weight": 1,
                        "vertical_spacing": "4px",
                        "elements": [md(soft("**" + title + "**")), *rows],
                    }
                ],
            }
        )

    def row(self, title, info, action):
        cols = [
            {
                "tag": "column",
                "width": "weighted",
                "weight": 4,
                "elements": [md(title)],
            },
            {"tag": "column", "width": "auto", "elements": [detail(info + " ›")]},
        ]
        return dict(
            tag="interactive_container",
            width="fill",
            padding="4px 0px 4px 0px",
            behaviors=self.act(action),
            elements=[dict(tag="column_set", flex_mode="none", columns=cols)],
        )

    def buttons(self, items):
        self.body.append(
            block(
                [
                    dict(
                        tag="button",
                        type="primary_filled"
                        if idx == 0 and self.header
                        else "default",
                        text=pt(text),
                        width="fill",
                        behaviors=self.act(action),
                    )
                    for idx, (text, action) in enumerate(items)
                ]
            )
        )

    def card(self):
        return dict(
            schema="2.0",
            config={"width_mode": "default", "update_multi": True},
            **({"header": self.header} if self.header else {}),
            body={
                "direction": "vertical",
                "vertical_spacing": "12px",
                "elements": self.body,
            },
        )


def builtin_flags(bot):
    """Read only the two scheduling flags of this bot. Missing fields default to on."""
    path = Path.home() / ".orca/profiles/local-default/profile-state.db"
    try:
        with contextlib.closing(
            sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)
        ) as db:
            db.execute("PRAGMA query_only=ON")
            result = db.execute(
                """
                SELECT coalesce(json_extract(b.value,'$.lookAround.on'),1),
                       coalesce(json_extract(b.value,'$.tidyUp.on'),1)
                FROM profile_state_documents d, json_each(d.payload) b
                WHERE d.domain='bots' AND json_extract(b.value,'$.id')=?
            """,
                (bot,),
            ).fetchone()
            if result is not None:
                return dict(look=bool(result[0]), tidy=bool(result[1]))
    except (OSError, sqlite3.Error):
        pass
    return {}


def due(job):
    return (job.get("once") or {}).get("by") or job.get("nextRunAt")


def automation_rows(state, jobs):
    """Keep paused entries at the bottom, including the two built-in jobs."""
    flags = (state or {}).get("_enabled", {})
    rows = []
    for key, title, icon in [
        ("look", "Look around", "◉"),
        ("tidy", "Tidy memory", "☾"),
    ]:
        d = (state or {}) if key == "look" else (state or {}).get("tidyUp", {})
        info = latest(d.get("runs", [])) if state is not None else "读取失败"
        paused = flags.get(key) is False
        rows.append(
            (key, title, "已暂停" if paused else info, "Ⅱ" if paused else icon, paused)
        )
    for job in sorted(jobs, key=lambda item: due(item) or float("inf")):
        ms = due(job)
        info = "下次 " + when(ms) if ms else "按事件触发" if job.get("on") else "未排期"
        paused = not job.get("enabled")
        icon = "Ⅱ" if paused else "⌛︎" if job.get("once") else "◷"
        rows.append(
            (
                "job:" + str(job["id"]),
                job["name"],
                "已暂停" if paused else info,
                icon,
                paused,
            )
        )
    return sorted(rows, key=lambda row: row[-1])


def short_age(ms):
    if not isinstance(ms, (int, float)) or ms <= 0:
        return ""
    sec = max(0, (nowms() - ms) // 1000)
    for unit, symbol in ((86400, "d"), (3600, "h"), (60, "m")):
        if sec >= unit:
            return f"{int(sec // unit)}{symbol}"
    return "now"


def single(value, align="left", color=None):
    text = dict(pt(" ".join(str(value).split()) or "—"), lines=1, text_align=align)
    if color:
        text["text_color"] = color
    return dict(tag="div", text=text)


def _columns(title, icon=None, number=None, right=""):
    def col(width, el):
        v = dict(tag="column", width=width, vertical_align="center", elements=[el])
        if width == "weighted":
            v["weight"] = 1
        return v

    cols = []
    if icon:
        cols.append(col("16px", icon))
    if number is not None:
        cols.append(col("auto", single("#" + str(number))))
    cols.append(col("weighted", single(compact_text(title)[:250])))
    if right:
        cols.append(col("auto", single(right, "right")))
    return dict(
        tag="column_set", flex_mode="none", horizontal_spacing="8px", columns=cols
    )


def _clickable(c, row, action, *, indent=False):
    return dict(
        tag="interactive_container",
        width="fill",
        padding="4px 0px 4px 24px" if indent else "4px 0px 4px 0px",
        behaviors=c.act(action),
        elements=[row],
    )


def line(c, title, action, icon=None, color=None):
    prefix = single(icon, "center", color) if icon else None
    return _clickable(c, _columns(title, prefix), action, indent=not icon)


def item_icon(status):
    # Feishu provides circled checks and slashes, but no half-filled circles.
    if status in ("done", "canceled"):
        token, color = (
            ("yes_outlined", "green") if status == "done" else ("ban_outlined", "grey")
        )
        # A zero-width text run keeps the native prefix in its own icon column.
        return dict(
            single("\u200b", "center"),
            icon=dict(tag="standard_icon", token=token, color=color),
        )
    glyph, color = {
        "in_progress": ("◑", "yellow"),
        "waiting": ("◒", "grey"),
        "planned": ("◌", "grey"),
        "needs_you": ("●", "orange"),
    }[status]
    return single(glyph, "center", color)


def item_line(i):
    """Shared read-only row. Only panel navigation wraps it in a callback."""
    at = i.get("closedAt") or i.get("lastActivityAt") or i.get("updatedAt")
    return _columns(i["title"], item_icon(i["status"]), i["number"], short_age(at))


def itemrow(c, i):
    return _clickable(c, item_line(i), "item:" + str(i["number"]))


LABELS = {"pending": "Needs you", "active": "In progress", "closed": "Closed"}
LIMITS = {"pending": 3, "active": 5, "closed": 5}


def in_group(d, key):
    cats = BUCKETS[key]
    rows = [i for i in d["items"] if i["status"] in cats]
    if key != "closed":
        rows.sort(key=lambda i: cats.index(i["status"]))
    return rows


def home_times(d):
    return [
        short_age(i.get("closedAt") or i.get("lastActivityAt"))
        for key in LABELS
        for i in in_group(d, key)[: LIMITS[key]]
    ]


def section_items(c, key, d):
    rows = in_group(d, key)
    if not rows:
        return
    limit = LIMITS[key]
    els = [itemrow(c, i) for i in rows[:limit]]
    remaining = len(rows) - limit
    if remaining > 0:
        els.append(line(c, f"Show {remaining} more", key + "_more"))
    c.section(LABELS[key], els)


def root(app, ref, d, state, jobs):
    c = Screen(app, app.name, ref)
    c.header = None
    for key in LABELS:
        section_items(c, key, d)
    auto = automation_rows(state, jobs)
    els = [
        line(c, name, key, icon, "grey" if paused else None)
        for key, name, info, icon, paused in auto[:5]
    ]
    if len(auto) > 5:
        els.append(line(c, f"Show {len(auto) - 5} more", "plans"))
    c.section("Automations", els)
    sug = ideas(state)
    if sug:
        rows = [line(c, i["title"], "idea:" + i["id"]) for i in sug[:5]]
        if len(sug) > 5:
            rows.append(line(c, f"Show {len(sug) - 5} more", "ideas"))
        c.section("Suggestions", rows)
    return c


def listing(app, ref, d, group, page):
    key = group.removesuffix("_more")
    c = Screen(app, LABELS[key], ref)
    rows = in_group(d, key)
    if group != key:
        rows = rows[LIMITS[key] :]
    size = 8
    last = max(0, (len(rows) - 1) // size)
    page = min(last, max(0, page))
    c.section(
        f"{len(rows)} 项　·　第 {page + 1} / {last + 1} 页",
        [itemrow(c, i) for i in rows[page * size : (page + 1) * size]]
        or [detail("暂无相关事项")],
    )
    buttons = [("返回面板", "home")]
    if page:
        buttons.append(("上一页", group + ":" + str(page - 1)))
    if page < last:
        buttons.append(("下一页", group + ":" + str(page + 1)))
    c.buttons(buttons)
    return c


def more(app, ref, route, state, jobs):
    def page(title, rows, buttons=None):
        c = Screen(app, title, ref)
        c.body += rows
        c.buttons(buttons or [("返回面板", "home")])
        return c

    if route == "help":
        return page(
            "命令帮助",
            [
                md(
                    "**面板**　/panel　/help　/status\n**任务**　/needs　/active　/closed\n**详情**　/item 42　/closed 2\n**自动化和建议**　/plans　/ideas\n**执行**　/stop　/steer 说明　/queue　/cancel\n**跟随**　/connect　/detach"
                    + (
                        "\n**附件**　/media 回传近一小时的最后一个文件、音频或视频\n**上下文**　[history] 问题。群内只查本人明确 @ 的消息。"
                        if hasattr(type(app), "recent_mentions")
                        else ""
                    )
                ),
                detail(
                    "/steer 只发送补充正文。单项操作点击即执行，批量停止需确认。"
                ),
            ],
        )
    if route == "plans":
        c = Screen(app, "Automations", ref)
        c.section(
            "计划与最近执行",
            [
                c.row(txt(t), s, k)
                for k, t, s, _, _ in automation_rows(state, jobs)[:18]
            ],
        )
        c.buttons([("返回面板", "home")])
        return c
    if route in ("look", "tidy"):
        islook = route == "look"
        d = (state or {}) if islook else (state or {}).get("tidyUp", {})
        recent = d.get("runs", [])[-4:][::-1]
        rows = [
            md(
                "**最近执行**　"
                + ("" if state is not None else "状态暂不可用")
                + soft("北京时间")
            )
        ]
        rows += [
            md(
                " · ".join(
                    [
                        when(i.get("startedAt")),
                        (
                            "运行中"
                            if not i.get("endedAt")
                            else ("未完成" if i.get("error") else "已完成")
                        ),
                    ]
                )
            )
            for i in recent
        ]
        if (state or {}).get("_enabled", {}).get(route) is False:
            rows.insert(0, detail("已暂停"))
        if d.get("last"):
            v = d["last"]
            rows += [
                detail(
                    "最近整理记录 "
                    + when(v.get("at"))
                    + " · 涉及 "
                    + str(v.get("chats", 0))
                    + " 个会话。"
                )
            ]
        if not recent:
            rows.append(detail("暂无执行记录"))
        rows.append(detail("只读预览，不启动任务，不改动原自动化计划。"))
        return page(
            "Look around" if islook else "Tidy memory",
            rows,
            [
                ("返回面板", "home"),
                (
                    "预览巡检" if islook else "预览记忆整理",
                    "draftlook" if islook else "draftmemory",
                ),
            ],
        )
    if route.startswith("job:"):
        a = next((j for j in jobs if str(j["id"]) == route[4:]), None)
        if not a:
            return page("计划已变化", [md("请刷新面板。")])
        return page(
            "自动化详情",
            [
                md(
                    "**"
                    + txt(a["name"])
                    + "**\n"
                    + ("已启用" if a["enabled"] else "已暂停")
                ),
                md(
                    "计划　"
                    + txt(
                        "单次提醒" if a.get("once") else a.get("rrule") or "按事件触发"
                    )
                    + "\n时区　"
                    + txt(a.get("timezone") or "主机时区")
                    + "\n下次　"
                    + (
                        when(due(a)) + "（北京时间）"
                        if a["enabled"] and due(a)
                        else "未排期"
                    )
                ),
            ],
        )
    if route == "ideas":
        c = Screen(app, "建议", ref)
        c.section(
            "Orca 当前建议",
            [
                c.row(txt(compact_text(i["title"])), "详情", "idea:" + i["id"])
                for i in ideas(state)[:15]
            ]
            or [detail("暂无待采纳建议" if state is not None else "数据不可用")],
        )
        c.buttons([("返回面板", "home"), ("预览巡检", "draftlook")])
        return c
    if route.startswith("idea:"):
        suggestion = next((x for x in ideas(state) if x["id"] == route[5:]), None)
        if not suggestion:
            return page("建议已更新", [md("这条建议已处理或过期，请回到面板刷新。")])
        sig = hashlib.sha256(suggestion["ask"].encode()).hexdigest()[:18]
        return page(
            "建议详情",
            [
                md(
                    "**"
                    + txt(compact_text(suggestion["title"]))
                    + "**\n"
                    + description(suggestion["why"])
                ),
                md("**将交给协调者的请求**\n" + description(suggestion["ask"])),
                detail("仅查看，未提交给助手。原生建议状态仍由 Orca 管理。"),
            ],
            [("返回面板", "home"), ("预览草稿", "start:" + route[5:] + ":" + sig)],
        )
    raise ValueError("unrecognized view")
