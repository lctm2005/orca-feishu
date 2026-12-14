"""Feishu rendering of one Orca bot. All navigation actions are ticket-scoped."""

import datetime as dt
import hashlib
import json
import time
from pathlib import Path

from cards import block, escaped, md, pt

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


def age(ms):
    if not isinstance(ms, (int, float)):
        return ""
    sec = max(0, time.time() - ms / 1000)
    return (
        "刚刚"
        if sec < 60
        else f"{int(sec // 60)} 分钟前"
        if sec < 3600
        else f"{int(sec // 3600)} 小时前"
        if sec < 86400
        else f"{int(sec // 86400)} 天前"
    )


def txt(s, n=74):
    s = " ".join(str(s or "").split())
    return escaped((s[:n] + "…" if len(s) > n else s) or "—")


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


def automation_rows(state, jobs):
    rows = []
    for id, title in [("look", "Look around"), ("tidy", "Tidy memory")]:
        d = (state or {}) if id == "look" else (state or {}).get("tidyUp", {})
        rows.append(
            (id, title, latest(d.get("runs", [])) if state is not None else "读取失败")
        )
    for a in jobs:
        when_next = (
            when(a.get("nextRunAt")) if a.get("nextRunAt") else "事件触发或尚未排期"
        )
        rows.append(
            (
                "job:" + str(a["id"]),
                a["name"],
                ("下次 " + when_next if a.get("enabled") else "已暂停"),
            )
        )
    return rows


class Screen:
    def __init__(self, app, title, ref, sub=""):
        self.ref = ref
        self.body = []
        self.actions = {}
        self.header = {
            "title": pt(title),
            "subtitle": pt(sub or app.name),
            "template": "blue",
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
                        "elements": [md("**" + title + "**"), *rows],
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
                        type="primary_filled" if idx == 0 else "default",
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
            header=self.header,
            body={
                "direction": "vertical",
                "vertical_spacing": "12px",
                "elements": self.body,
            },
        )


def itemrow(c, i):
    k = i["status"]
    n = i["number"]
    a = age(i.get("closedAt") or i.get("lastActivityAt"))
    prefix = {
        "done": "<font color='green'>✓</font>",
        "canceled": "−",
        "needs_you": "<font color='orange'>●</font>",
        "in_progress": "<font color='blue'>●</font>",
        "waiting": "◷",
        "planned": "○",
    }.get(k, "·")
    right = STATUS[k] if k in ("waiting", "planned", "canceled") else a
    return c.row(
        prefix + "  #" + str(n) + "　" + txt(i["title"], 60), right, "item:" + str(n)
    )


def section_items(c, key, d, title, limit):
    cats = BUCKETS[key]
    rows = [i for i in d["items"] if i["status"] in cats]
    rows.sort(key=lambda i: cats.index(i["status"]))
    total = sum(d["counts"].get(k, 0) for k in cats)
    els = [itemrow(c, i) for i in rows[:limit]]
    if len(rows) > limit or total > len(rows):
        els.append(c.row(soft("查看全部 " + str(total) + " 项"), "更多", key))
    if els:
        c.section(title + "　" + soft(str(total)), els)
    elif key == "pending":
        c.body.append(md("<font color='green'>✓</font>　暂无需要你处理的事项"))


def root(app, ref, d, state, jobs):
    following = bool(app.get("stream"))
    c = Screen(
        app,
        app.name,
        ref,
        ("持续同步中" if following else "已暂停")
        + " · "
        + dt.datetime.now(CN).strftime("%H:%M")
        + " 更新 · 发送 /panel 唤起",
    )
    section_items(c, "pending", d, "待你处理", 3)
    section_items(c, "active", d, "进行中", 4)
    section_items(c, "closed", d, "已关闭", 3)
    auto = automation_rows(state, jobs)
    els = [c.row(txt(name, 48), info, key) for key, name, info in auto[:4]]
    if len(auto) > 4:
        els.append(c.row("查看全部自动化", "更多", "plans"))
    c.section("自动化", els)
    sug = ideas(state)
    els = [c.row(txt(i["title"], 65), "查看", "idea:" + i["id"]) for i in sug[:5]]
    if not els:
        els = [
            detail("暂无待采纳建议" if state is not None else "未能读取建议，请刷新。")
        ]
    if len(sug) > 5:
        els.append(c.row("查看全部建议", "更多", "ideas"))
    c.section("建议", els)
    c.buttons(
        [
            ("刷新", "home"),
            ("使用帮助", "help"),
            (
                "暂停同步" if following else "恢复同步",
                "pause" if following else "resume",
            ),
        ]
    )
    return c


def listing(app, ref, d, group, page):
    titles = {"pending": "待你处理", "active": "进行中", "closed": "已关闭"}
    c = Screen(app, titles[group], ref)
    cats = BUCKETS[group]
    rows = [i for i in d["items"] if i["status"] in cats]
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
                    "**面板**　/panel　/help　/status\n**任务**　/needs　/active　/closed\n**详情**　/item 42　/closed 2\n**自动化和建议**　/plans　/ideas\n**跟随**　/connect　/detach"
                ),
                detail(
                    "操作不发到聊天。仅「提交到原事项」会作答。没有此按钮时请在 Orca 作答。"
                ),
            ],
        )
    if route == "plans":
        c = Screen(app, "自动化", ref)
        c.section(
            "计划与最近执行",
            [c.row(txt(t), s, k) for k, t, s in automation_rows(state, jobs)[:18]],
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
                    + txt(a.get("rrule") or "按事件触发")
                    + "\n时区　"
                    + txt(a.get("timezone") or "主机时区")
                    + "\n下次　"
                    + (
                        when(a.get("nextRunAt")) + "（北京时间）"
                        if a["enabled"] and a.get("nextRunAt")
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
                c.row(txt(i["title"]), "详情", "idea:" + i["id"])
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
                    + txt(suggestion["title"])
                    + "**\n"
                    + txt(suggestion["why"], 440)
                ),
                md("**将交给协调者的请求**\n" + txt(suggestion["ask"], 2100)),
                detail("仅查看，未提交给助手。原生建议状态仍由 Orca 管理。"),
            ],
            [("返回面板", "home"), ("预览草稿", "start:" + route[5:] + ":" + sig)],
        )
    raise ValueError("unrecognized view")
