"""Owner-only action sheet. Navigation never submits an Orca mutation."""

import time
import hashlib
import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import answers
import special

TZ = ZoneInfo("Asia/Shanghai")
WINDOW = 900


def options(now):
    today = now.replace(hour=18, minute=0, second=0, microsecond=0)
    later = (
        today
        if now.hour < 17
        else (now + timedelta(hours=3)).replace(second=0, microsecond=0)
    )
    tomorrow = (today + timedelta(days=1)).replace(hour=9)
    monday = (today + timedelta(days=7 - now.weekday())).replace(hour=9)
    times = [
        ("今天" if later.date() == today.date() else "明天", later),
        ("明天", tomorrow),
    ]
    if monday != tomorrow:
        times.append(("周一", monday))
    times.append(("一周后", (today + timedelta(days=7)).replace(hour=9)))
    seen = set()
    result = {}
    for label, at in times:
        if at in seen:
            continue
        seen.add(at)
        result[label + at.strftime(" %H:%M")] = int(at.timestamp() * 1000)
    return result


def identity(item):
    return dict(
        number=item["number"],
        uid=item["uid"],
        version=item["version"],
        chat=item["chat"]["id"],
        others=item.get("othersLastEventId"),
        last=item["lastEventId"],
    )


def available(app, item):
    return (
        item.get("status") == "needs_you"
        and (item.get("snoozedUntil") or 0) <= int(time.time() * 1000)
        and item.get("owner", {}).get("botId") == app.route["bot"]
        and ((item.get("assignee") or {}).get("botId") in (None, app.route["bot"]))
        and (item.get("chat") or {}).get("id") in app.chat_ids
    )


def open_sheet(app, n):
    i = app.detail(n)["item"]
    if not available(app, i):
        return app.panel("pending")
    return draw(app, i, "main")


def draw(app, i, screen):
    title = f"{app.name} · #{i['number']}"
    caption = " ".join(i["title"].split())[:180]
    buttons = []
    times = {}
    if screen == "main":
        buttons = [
            ("查看 / 作答", "view"),
            ("稍后提醒", "snooze"),
            ("完成或取消", "finish"),
        ]
    elif screen == "snooze":
        caption += "\n按北京时间暂缓显示。到期后需要你处理的事项会重新出现。"
        for j, (name, when) in enumerate(options(datetime.now(TZ)).items()):
            key = f"until{j}"
            times[key] = when
            buttons.append((name, key))
        buttons.append(("返回", "main"))
    elif screen == "finish":
        caption += "\n选择后立即关闭原事项，可能结束关联任务。不会替你回答问题。"
        buttons = [("返回", "main"), ("标记完成", "done"), ("取消事项", "canceled")]
    else:
        raise ValueError("unknown screen")
    t = dict(
        kind="item_actions",
        target=identity(i),
        bot=app.route["bot"],
        screen=screen,
        times=times,
        allow=[key for _, key in buttons],
        deadline=time.time() + WINDOW,
    )

    def render(ref):
        card = special.ui(
            title, caption, buttons, ref, "orange" if screen == "finish" else "blue"
        )
        if screen == "finish":
            for element in card["body"]["elements"]:
                for col in element.get("columns", []):
                    b = col["elements"][0]
                    if (
                        b.get("tag") == "button"
                        and b.get("text", {}).get("content") == "取消事项"
                    ):
                        b["type"] = "danger_text"
        return card

    return app.display(render, t)


def finish(app, t, detail, ok=False):
    return app.display(
        lambda ref: special.ui(
            f"{app.name} · #{t['target']['number']}",
            detail,
            [],
            ref,
            "green" if ok else "orange",
        ),
        {"kind": "sheet_receipt", "used": True},
    )


def handle(app, e, t):
    value = e.get("value")
    mid = e.get("msg")
    if (
        not mid
        or e.get("type") != "card"
        or e.get("tag") != "button"
        or e.get("group")
        or e.get("fields")
        or e.get("name")
        or not isinstance(value, dict)
        or set(value) != {"ref", "action"}
        or value["ref"] != t.get("ref")
        or value["action"] not in t["allow"]
        or mid != getattr(app, "editing", None)
        or t.get("kind") != "item_actions"
        or t.get("used")
        or t.get("bot") != app.route["bot"]
        or t != app.get("card:" + mid)
        or t.get("dm") != app.get("dm")
        or t.get("dm") != {k: e.get(k) for k in ("owner", "tenant", "app", "chat")}
    ):
        return
    action = value["action"]
    target = t["target"]
    if min(t["expires"], t["deadline"]) <= time.time():
        return finish(app, t, "操作已过期，请从 Needs you 重新打开。")
    i = app.detail(target["number"])["item"]
    if not available(app, i) or identity(i) != target:
        return finish(app, t, "原事项已变化，本次未操作。请重新打开。")
    if action == "view":
        return app.item_card(i["number"])
    if action in ("snooze", "finish", "main"):
        return draw(app, i, action)
    if not answers.enabled():
        return finish(app, t, "原生配对不可用，未修改事项。")
    if t["screen"] == "snooze" and action in t["times"]:
        op = "snooze"
        until = t["times"][action]
        if until <= time.time() * 1000:
            return finish(app, t, "提醒时间已过，请重新选择。")
    elif t["screen"] == "finish" and action in ("done", "canceled"):
        op = action
        until = None
    else:
        return
    req = hashlib.sha256(
        json.dumps([app.app, t["bot"], target], sort_keys=True).encode()
    ).hexdigest()
    ledger = "item-operation:" + req
    if not app.db.execute(
        "insert or ignore into kv(k,val) values (?,?)", (ledger, '{"state":"sent"}')
    ).rowcount:
        return finish(app, t, "该版本已有操作记录，请在 Orca 核对。")
    t["used"] = True
    app.put("card:" + mid, t)
    app.nextitems = 0
    try:
        r = answers.paired(
            dict(
                target, op="manage", action=op, bot=t["bot"], until=until, requestId=req
            )
        )
    except Exception:
        r = {}
    if r.get("ok") is True and re.fullmatch(r"e[1-9]\d*", r.get("eventId") or ""):
        app.put(ledger, {"state": "ok", "event": r["eventId"]})
        if op == "snooze":
            label = (
                "已暂缓至 "
                + datetime.fromtimestamp(until / 1000, TZ).strftime("%m 月 %d 日 %H:%M")
                + "（北京时间）。"
            )
        else:
            label = "已标记完成。" if op == "done" else "已取消该事项。"
        return finish(app, t, label, True)
    app.put(ledger, {"state": "unknown"})
    return finish(app, t, "未收到可核验的回执，未自动重试。请在 Orca 核对。")
