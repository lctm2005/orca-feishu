"""Private session selection, separate from the immutable bot and group route."""

import contextlib
import hashlib
import json
import re
import time
import secrets

import visible
from runtime import Refusal

KEY = "task-nav:v1"
GO = re.compile(r"^orca_(go|up)_[0-9a-f]{20}$")


def token(*values):
    return hashlib.sha256(
        json.dumps(values, separators=(",", ":")).encode()
    ).hexdigest()[:20]


def key_for(frame, w):
    return "go_" + token(
        frame["sid"], frame["epoch"], w["id"], w["sid"], w.get("start")
    )


def selection(a):
    state = a.get(KEY)
    if not isinstance(state, dict) or not state.get("path"):
        return None
    if (
        state["dm"] != a.get("dm")
        or state["root"] != a.home
        or state["chat"] == a.home
        or state["path"][-1]["sid"] != state["chat"]
    ):
        raise Refusal("wrong_binding")
    return state


def sid(a):
    return (selection(a) or {}).get("chat", a.home)


def stream(a):
    st = a.get("stream")
    return (selection(a) or st) if st else None


def label(a):
    f = selection(a)
    return a.name if not f else a.name + " · " + f["label"][:32]


def proof(a):
    f = selection(a)
    if not f:
        return {}
    if (
        f.get("gone")
        or not a.get("stream")
        or f["path"][0]["epoch"] != a.get("stream")["epoch"]
    ):
        raise Refusal("stale")
    return dict(root=f["root"], path=f["path"], epoch=f["epoch"])


def check_time(a, e):
    state = a.get(KEY) or {}
    if not state.get("changed"):
        return True
    stamp = str(e.get("at", ""))
    return (
        stamp.isdigit()
        and len(stamp) in (10, 13)
        and int(stamp) * (1000 if len(stamp) == 10 else 1) > state["changed"]
    )


def reset(a, live, frame):
    live.snapshot = frame
    live.next = live.sample_at = live.check_after = 0
    a.nextpoll = 0
    dock = getattr(a, "dock", None)
    if dock:
        dock.next = dock.sent_at = 0
        dock.update(live)


def go_home(a, live, back_key=None):
    prev = selection(a)
    if not prev:
        return a.send("当前是 Home。")
    if back_key and back_key != "orca_up_" + prev["back"]:
        return a.send("返回按钮已过期。请使用 /home。")
    a.put(KEY, dict(changed=time.time_ns() // 1000000))
    try:
        home_frame = live.read(a.home)
    except Exception:
        home_frame = None
    reset(a, live, home_frame)
    return a.send("已返回 " + a.name + " · Home。")


def navigate(a, live, e):
    key = e["key"]
    if key.startswith("orca_up_"):
        return go_home(a, live, key)
    if not check_time(a, e):
        return
    if not a.get("stream"):
        return a.send("同步已暂停，先用 /connect 恢复。")
    prev = selection(a)
    try:
        parent = sid(a)
        frame = live.read(parent)
        if frame["epoch"] != stream(a)["epoch"]:
            raise Refusal("stale")
        matches = [
            w
            for w in frame["workers"]
            if w.get("selectable")
            and w.get("sid")
            and "orca_" + key_for(frame, w) == key
        ]
        if len(matches) != 1:
            raise Refusal("stale")
        w = matches[0]
        path = (prev or {}).get("path", []) + [
            dict(
                parent=parent,
                epoch=frame["epoch"],
                sid=w["sid"],
                dispatch=w["id"],
                start=w.get("start"),
            )
        ]
        if len(path) > 6 or w["sid"] in [x["parent"] for x in path]:
            raise Refusal("invalid")
        dest = w["sid"]
        with contextlib.closing(visible.view()) as db:
            epoch, top = visible.head(db, dest)
        child = live.client.request(
            "snapshot", dest, root=a.home, path=path, epoch=epoch
        )
        if child.get("sid") != dest or child.get("epoch") != epoch:
            raise Refusal("stale")
        from worker_menu import short_title

        title = short_title(w.get("title"), "子任务")
    except Exception:
        return a.send("这个任务已结束或暂时无法核对，未切换会话。")
    new = dict(
        dm=a.get("dm"),
        root=a.home,
        path=path,
        chat=dest,
        epoch=epoch,
        cursor=top,
        label=title,
        back=secrets.token_hex(10),
        changed=time.time_ns() // 1000000,
    )
    a.put(KEY, new)
    reset(a, live, child)
    return a.send(
        f"已进入「{title}」\n私聊消息将发给这个任务。点「Home」或发送 /home 返回。"
    )


def send(a, live, text, turn=None):
    from commands import classify

    if (
        not text.strip()
        or classify(text) is not None
        or len(text.encode()) > 24000
        or "\x00" in text
        or getattr(a, "editing", None)
    ):
        raise Refusal("invalid")
    state = selection(a)
    if state and state.get("gone"):
        return a.send("该任务已结束，未转交。点 Home 或发送 /home 返回。")
    if not state or not a.get("stream"):
        raise Refusal("no_task")
    a.verify(True)
    try:
        result = live.client.request(
            "taskMessage",
            state["chat"],
            text=text,
            steer=bool(turn),
            turn=turn,
            **proof(a),
        )
    except Refusal as err:
        if str(err) in ("stale", "offline", "unavailable", "wrong_binding"):
            return a.send("任务已结束或连接已变化，未转交。点 Home 或发送 /home 返回。")
        return a.send("任务会话未返回有效回执，请检查原会话。没有重发或转入 Home。")
    if result.get("queued"):
        a.send("已加入当前任务的队列。")
    live.next = live.sample_at = a.nextpoll = 0
    return result


def follow(a, state):
    import quota, richtext

    try:
        with contextlib.closing(visible.view()) as db:
            batch = list(visible.upcoming(db, state))
    except LookupError:
        if not state.get("gone"):
            state["gone"] = True
            a.put(KEY, state)
            a.send("任务会话已变化。请点 Home 或发送 /home 返回。")
        return
    for n, ident, text in batch:
        if text and not text.startswith("待你确认 · #"):

            def emit():
                for j, part in enumerate(richtext.posts(text)):
                    a.send(part, "post", key=state["epoch"] + ident + "-" + str(j))

            quota.forward(state, text, time.time(), emit)
        state["cursor"] = n
        a.put(KEY, state)
