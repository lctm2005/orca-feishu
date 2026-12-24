"""Owner-only Feishu menus. Build from the existing verified Orca snapshot."""

import task_nav as nav
import json
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import group_tasks
import live_cards
from provision_menu import entry, signature, install

RECEIPT = Path("data/floating-menu-receipt.json")


def branch(title, rows):
    return dict(name=title, i18n_name={"zh_cn": title, "en_us": title}, children=rows)


def load_icons():
    path = Path("data/menu-icons.json")
    if not path.is_file():
        return {}
    keys = json.loads(path.read_text())
    return {
        k: v
        for k, v in keys.items()
        if k
        in (
            "needs",
            "running",
            "worker",
            "done",
            "queued",
            "unknown",
            "failed",
            "idle_badge",
            "wait_badge",
            "alert_badge",
            "grid",
            "terminal",
        )
        and isinstance(v, str)
        and re.fullmatch(r"img_[A-Za-z0-9_-]+", v)
    }


ICONS = load_icons()


def short_title(raw, fallback, prefix=""):
    title = " ".join(str(raw or "").split())
    title = "".join(c for c in title if not unicodedata.category(c).startswith("C"))
    if (
        not title
        or group_tasks.SENSITIVE.search(title)
        or re.search(
            r"https?://|(?:^|[\s:：])/(?:data|home|Users|tmp)|(?:ou|cli|oc|om)_[a-zA-Z0-9]{10,}|[A-Za-z0-9_-]{36,}",
            title,
        )
    ):
        return fallback
    title = re.sub(
        r"^(?:主人(?:指示|\s*\d+\s*条新评论)|研发|架构规划)\s*[:：]\s*", "", title
    )
    if not title:
        return fallback
    # Feishu sizes the popup, so only enforce the API's title length.
    # Count UTF-16 units to avoid splitting supplementary characters.
    units = len(prefix.encode("utf-16-le")) // 2
    if units + len(title.encode("utf-16-le")) // 2 <= 60:
        return title if len(title + prefix) >= 2 else title + "…"
    for i, c in enumerate(title):
        units += 2 if ord(c) > 65535 else 1
        if units > 59:
            return title[:i].rstrip(" ，、:：,。·") + "…"
    return title


def row(title, key):
    return entry(title, title, key)


def icon(node, key):
    if key in ICONS:
        node["icon"] = {"file_key": ICONS[key]}
    return node


def worker_row(view, frame):
    w = live_cards.display_row(frame, view)
    state = view["state"]
    action = nav.key_for(frame, w) if w.get("selectable") and w.get("sid") else "status"
    words = []
    if state != "running":
        words.append(
            {
                "coordinator": "等协调者",
                "waiting": "等协调者",
                "needs-you": "等你处理",
                "unavailable": "状态未知",
                "unexpected": "意外停止",
                "saving": "保存中",
                "starting": "启动中",
                "stopping": "停止中",
                "failed": "失败",
            }.get(state, view["label"])
        )
    if view.get("age"):
        words.append(view["age"])
    prefix = " · ".join(words) + " · " if words else ""
    title = short_title(w.get("title"), view["type"], prefix)
    key = {
        "running": "worker",
        "done": "idle_badge",
        "queued": "wait_badge",
        "ask": "alert_badge",
        "failed": "alert_badge",
    }.get(view["glyph"], "unknown")
    if view["kind"] != "worker":
        key = {
            "running": "terminal" if view["kind"] != "agent" else "running",
            "done": "done",
            "ask": "needs",
            "failed": "failed",
        }.get(view["glyph"], "unknown")
    return icon(row(prefix + title, action), key)


def worker_entry(frame):
    dock = (frame or {}).get("dock")
    if not dock:
        return icon(row("Workers couldn’t load", "status"), "unknown")
    if not dock["shown"]:
        return None
    rows = [worker_row(v, frame) for v in dock["children"]]
    if dock.get("other"):
        rows.append(row(f"其他会话 · {dock['other']} running", "status"))
    if len(rows) > 5:
        rows = rows[:4] + [row(f"查看全部 · {len(rows)}", "status")]
    label = dock["label"]
    if len(label) > 60:
        label = label[:59] + "…"
    node = branch(label, rows) if rows else row(label, "status")
    return icon(
        node, {"running": "grid", "ask": "failed"}.get(dock["glyph"], dock["glyph"])
    )


def build(frame, overview=None, paused=False, focus=None):
    if paused:
        return [row("Needs you", "needs"), row("已暂停", "status")]
    if overview is None:
        needs = row("Needs you", "needs")
    else:
        pending = [
            i
            for i in overview
            if i["status"] == "needs_you"
            and (i.get("snoozedUntil") or 0) <= time.time() * 1000
        ]
        pending.sort(
            key=lambda i: (i.get("lastActivityAt") or 0, i["number"]), reverse=True
        )
        n = len(pending)
        pending_rows = [
            row(
                f"#{i['number']}  "
                + short_title(i["title"], "待处理事项", f"#{i['number']}  "),
                f"need_{i['number']}",
            )
            for i in pending[: 4 if n > 5 else 5]
        ]
        if n > 5:
            pending_rows.append(row(f"查看全部 {n} 项", "needs"))
        needs = (
            branch(f"Needs you · {n}", pending_rows)
            if n
            else row("Needs you · 0", "preview_none")
        )
    if needs.get("children"):
        icon(needs, "needs")
    out = [needs]
    worker = worker_entry(frame)
    if worker:
        out.append(worker)
    if focus:
        out.insert(0, row("↩ Home", "up_" + focus["back"]))
    return out


class Dock:
    def __init__(self, post, log, path=RECEIPT):
        self.post, self.log, self.path = post, log, path
        self.next = 0
        self.job = None
        self.failed_spec = None
        self.sent_at = 0
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="owner-menu")
        self.last = None
        try:
            self.last = signature(json.loads(path.read_text())["bot_menu_items"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)

    def update(self, live):
        now = time.monotonic()
        if now < self.next:
            return
        self.next = now + 2
        try:
            if self.job is not None:
                if not self.job.done():
                    return
                job, self.job = self.job, None
                try:
                    self.last = job.result()
                except Exception as exc:
                    self.failed_spec = self.inflight
                    self.last = None
                    self.next = now + 45
                    self.log("worker menu deferred", type(exc).__name__)
                    return
                self.failed_spec = None
                self.log("worker menu synced")
            app = live.app
            if not app.expected_dm or app.bound() != app.expected_dm:
                return
            focus = nav.selection(app)
            stream = nav.stream(app)
            paused = not stream
            frame = live.snapshot
            if not paused and (
                stream["chat"] != nav.sid(app)
                or frame is not None
                and (
                    frame.get("epoch") != stream["epoch"]
                    or frame.get("sid") != nav.sid(app)
                )
            ):
                return
            overview = live.open_items if live.item_expiry > now else None
            spec = build(frame, overview, paused, focus)
            if signature(spec) in (self.last, self.failed_spec):
                return
            if now - self.sent_at < 4 and not paused:
                return
            self.sent_at = now
            self.inflight = signature(spec)
            self.job = self.pool.submit(self.write, app.auth(), app.owner, spec)

        except Exception as exc:
            # Never spin on expired permissions or an uncertain write.
            self.next = now + 45
            self.log("worker menu suspended", type(exc).__name__)

    def write(self, token, owner, spec):
        install(self.post, token, owner, self.path, spec)
        return signature(spec)
