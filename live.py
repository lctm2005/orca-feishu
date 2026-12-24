"""Owner-only Feishu runtime controls, separate from chat and bot-item answers."""

import hashlib
import json
import secrets
import sqlite3
import subprocess
import time
from pathlib import Path

import task_nav as nav
import answers
import live_cards as cards
import media
import panel
import progress
from runtime import Client, Refusal

COMMANDS = {"stop", "status", "queue", "cancel", "steer"}


def fingerprint(x):
    return hashlib.sha256(
        json.dumps(x, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def available():
    return (
        Path("runtime.enabled").is_file()
        and answers.enabled()
        and Path(__file__).with_name("native").joinpath("runtime.cjs").is_file()
    )


def get(app):
    if not hasattr(app, "_live"):
        app._live = Live(app)
    return app._live


def prompt_key(q):
    return fingerprint([q["sid"], q["id"], q.get("rev"), q.get("dispatch"), q["hash"]])


class Live:
    def __init__(self, app):
        self.app = app
        self.client = Client()
        self.next = 0
        self.sample_at = 0
        self.check_after = 0
        self.snapshot = None
        self.item_expiry = 0
        self.open_items = None
        self.started = int(time.time() * 1000)

    def remember_items(self, data):
        # Reuse the verified panel poll, without keeping descriptions or questions.
        self.open_items = [
            {k: i[k] for k in ("number", "title", "status")}
            | {"lastActivityAt": i.get("lastActivityAt") or i.get("updatedAt")}
            for group in ("pending", "active")
            for i in panel.in_group(data, group)
            if (i.get("snoozedUntil") or 0) <= time.time() * 1000
        ]
        self.item_expiry = time.monotonic() + 25

    def with_items(self, frame, *, refresh=False):
        if refresh or time.monotonic() >= self.item_expiry:
            try:
                self.remember_items(self.app.items())
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                subprocess.SubprocessError,
            ):
                self.open_items = None
                self.item_expiry = time.monotonic() + 10
        return dict(frame, items=self.open_items)

    def scope(self, sid, force=False):
        a = self.app
        a.verify(force)
        if sid != nav.sid(a) or (sid == a.home and sid not in a.chat_ids):
            raise Refusal("stale")
        if not available():
            raise Refusal("unavailable")

    def read(self, sid):
        self.scope(sid)
        return self.client.request("snapshot", sid, **nav.proof(self.app))

    def put_card(
        self, sid, view, mid=None, *, kind="menu", link=None, key=None, source=None
    ):
        a = self.app
        ident = fingerprint([view.actions, view.form, kind, link])
        old = a.get("card:" + mid, {}) if mid else {}
        if mid and (
            old.get("kind") != "runtime"
            or old.get("dm") != a.get("dm")
            or old.get("sid") != sid
        ):
            raise Refusal("stale")
        reuse = bool(mid and old.get("identity") == ident and kind == "status")
        ref = old["ref"] if reuse else secrets.token_hex(12)
        ticket = dict(
            kind="runtime",
            view=kind,
            single_step=True,
            ref=ref,
            identity=ident,
            sid=sid,
            bot=a.route["bot"],
            home=a.home,
            dm=a.get("dm"),
            expires=time.time()
            + (300 if kind == "confirm" else 900 if kind == "prompt" else 86400),
            actions=view.actions,
            form=view.form,
            link=link,
            source=source,
        )
        content = view.render(ref)
        if kind == "status" and hasattr(type(a), "progress_card"):
            mid = a.progress_card(mid, content, key)
        elif mid:
            a.patch(mid, content)
        else:
            mid = a.send(content, "interactive", key)
        a.put("card:" + mid, ticket)
        return mid

    def summary(self, sid, s, force=False, *, page=None, stopping=None):
        a = self.app
        token = "live:status:" + sid
        prev = a.get(token, {})
        turn = s.get("turn")
        concept = fingerprint([s["epoch"], turn])
        busy = (
            s["running"] or s["working"] or bool(s["queue"]) or cards.workers_active(s)
        )
        if not force and not prev and not busy:
            return
        if (
            not force
            and not prev
            and max(s.get("start") or 0, s.get("last") or 0) < self.started
            and not s["queue"]
        ):
            return
        same = prev.get("concept") == concept
        if not same and not busy and not force and (s.get("start") or 0) < self.started:
            return
        if not same and not busy and not force and not prev.get("busy"):
            return
        mid = prev.get("mid") if same else None
        if mid:
            t = a.get("card:" + mid, {})
            if t.get("view") != "status" or t.get("dm") != a.get("dm"):
                if not force:
                    return
                mid = None
        if not busy and not force and not prev.get("busy"):
            return
        if not busy and not same and not force and prev.get("busy"):
            mid = prev.get("mid")
        if not busy and not force and not mid:
            return
        # Include visible prose on the first update after a new message.
        if force and s["running"] and sid == nav.sid(a) and "draft" not in s:
            stream = nav.stream(a)
            if stream and stream.get("chat") == sid:
                try:
                    local = progress.read(stream)
                    if (
                        local
                        and local["epoch"] == s["epoch"]
                        and local["turn"] == turn
                        and local["running"]
                    ):
                        s = progress.merge(local, s)
                except (LookupError, ValueError, TypeError, sqlite3.Error):
                    pass
        # Only visible text or a phase change should bypass the heartbeat interval.
        if page is None:
            page = prev.get("page", -1) if same else -1
        if stopping is None:
            stopping = prev.get("stopping", {}) if same else {}
        if not busy and not (s.get("dock") or {}).get("shown"):
            page, stopping = -1, {}
        elif sid == nav.sid(a) and not s.get("readonly"):
            if sid == a.home:
                s = self.with_items(s, refresh=force and page >= 0 and not stopping)
            page = min(page, (cards.fold_size(s) - 1) // cards.PAGE_SIZE)
            stopping = {
                w["id"]: stopping[w["id"]] for w in s["workers"] if w["id"] in stopping
            }
        v = cards.heartbeat(nav.label(a), s, page=page, stopping=stopping)
        shape = fingerprint([v.title, v.elements, v.actions])
        activity = fingerprint([v.title, s.get("draft"), s.get("limit")])
        if same and shape == prev.get("shape") and not force:
            return
        interval = (
            progress.HEARTBEAT
            if prev.get("activity") == activity
            else progress.ACTIVE_POLL
        )
        if mid and not force and time.time() - prev.get("at", 0) < interval and busy:
            return
        if mid and a.get("card:" + mid, {}).get("view") != "status":
            return
        if not mid and prev.get("busy") and prev.get("mid"):
            old = a.get("card:" + prev["mid"], {})
            if old.get("view") == "status":
                self.finish(prev["mid"], old, "已进入新轮次，旧操作失效。")
        mid = self.put_card(
            sid,
            v,
            mid,
            kind="status",
            key=None if force and same else "live-" + concept,
        )
        a.put(
            token,
            dict(
                busy=busy,
                page=page,
                stopping=stopping,
                mid=mid,
                concept=concept,
                shape=shape,
                activity=activity,
                at=time.time(),
            ),
        )

    def prompts(self, sid, s, manual=False):
        a = self.app
        token = "live:asks:" + sid
        seen = a.get(token, {})
        pending = {prompt_key(q): q for q in s["prompts"]}
        for k, mid in list(seen.items()):
            t = a.get("card:" + mid, {})
            if k not in pending:
                if s.get("partial") and (t.get("source") or {}).get("dispatch"):
                    continue
                if t.get("view") in ("prompt", "confirm"):
                    self.finish(mid, t, "原请求已结束或已变化，旧卡不可再提交。")
                seen.pop(k)
        for k, q in pending.items():
            if k in seen:
                prev = a.get("card:" + seen[k], {})
                if not manual or prev.get("expires", 0) > time.time():
                    continue
            mid = self.put_card(
                sid,
                cards.ask(nav.label(a), q),
                kind="prompt",
                link=k,
                key=None if manual else "prompt-" + k,
                source=q,
            )
            seen[k] = mid
            a.put(token, seen)
        if seen != a.get(token, {}):
            a.put(token, seen)

    def poll(self):
        try:
            self.poll_status()
        finally:
            dock = getattr(self.app, "dock", None)
            if dock:
                dock.update(self)

    def poll_status(self):
        now = time.time()
        if now < self.sample_at:
            return
        self.sample_at = now + progress.POLL
        a = self.app
        st = nav.stream(a)
        if not a.get("dm") or not st or st.get("chat") != nav.sid(a):
            self.snapshot = None
            return
        enabled = available()
        if not enabled:
            self.snapshot = None
        # A cheap journal read does not depend on the optional paired client.
        # Keep its slower queue, worker and prompt queries on their own cadence.
        try:
            local = progress.read(st)
        except (LookupError, ValueError, TypeError, sqlite3.Error):
            local = None
        # On transition, re-read the worker dock before declaring a turn finished.
        # A worker may continue while the Home Chat has already stopped.
        transition = (
            local
            and self.snapshot
            and (local["turn"], local["running"])
            != (self.snapshot["turn"], self.snapshot["running"])
        )
        fresh = False
        if enabled and (now >= self.next or (transition and now >= self.check_after)):
            self.check_after = now + 2
            self.next = now + 15
            try:
                s = self.read(nav.sid(a))
            except Refusal as ex:
                self.snapshot = None
                if nav.selection(a):
                    if str(ex) == "stale" and not st.get("gone"):
                        st["gone"] = True
                        a.put(nav.KEY, st)
                        a.send(
                            "当前任务已结束或变更，输入已暂停。点 Home 或发送 /home 返回。"
                        )
                    return
            else:
                if s["epoch"] != st["epoch"]:
                    self.snapshot = None
                    return
                self.snapshot = s
                fresh = True
                self.prompts(nav.sid(a), s)
                if any(
                    s.get(k)
                    for k in (
                        "running",
                        "working",
                        "queue",
                        "workers",
                        "prompts",
                        "background",
                    )
                ):
                    self.next = now + 4
        if local is None:
            if fresh:
                self.summary(nav.sid(a), self.snapshot)
            return
        frame = progress.merge(local, self.snapshot)
        if frame["running"]:
            self.sample_at = now + progress.ACTIVE_POLL
        if not (
            frame["running"]
            or frame["working"]
            or frame["queue"]
            or cards.workers_active(frame)
            or a.get("live:status:" + nav.sid(a), {}).get("busy")
        ):
            return
        a.verify()
        try:
            self.summary(nav.sid(a), frame)
        except Exception:
            self.sample_at = time.time() + 12
            raise

    def started_message(self):
        self.next = self.sample_at = 0
        if not available():
            return
        try:
            data = self.read(nav.sid(self.app))
            stream = nav.stream(self.app)
            if not stream or data["epoch"] != stream.get("epoch"):
                return
            self.snapshot = data
            if data["running"] or data["working"] or data["queue"]:
                self.summary(nav.sid(self.app), data, True)
                self.next = time.time() + 4
        except Exception:
            # Display failures cannot retry the user's prompt.
            self.next = time.time() + 5

    def image(self, e, text):
        a = self.app
        if not available():
            return a.send("图片未发送。此入口需要启用本机配对。")
        self.scope(nav.sid(a), True)
        try:
            imgs = media.fetch(a, e)
        except Exception:
            return a.send("未能读取图片，整条消息没有转交。请检查图片权限和大小。")
        try:
            self.client.request(
                "images", nav.sid(a), images=imgs, text=text, **nav.proof(a)
            )
        except Refusal as err:
            if err.args[0] in ("unsupported", "offline", "upload"):
                return a.send("当前会话无法接收图片，未转交。")
            return a.send("图片回执未确认，请核对原会话。没有自动重发。")
        self.started_message()

    def command(self, cmd):
        a = self.app
        if not available():
            if cmd.view == "status":
                return a.panel(as_text=True)
            return a.send("此入口尚未启用配对客户端。")
        if cmd.view == "steer" and not cmd.hint:
            return a.send("用法：/steer 补充说明。仅向当前执行中的轮次追加正文。")
        try:
            self.scope(nav.sid(a), True)
            s = self.read(nav.sid(a))
            if cmd.view == "steer":
                if not s["running"]:
                    return a.send("当前没有运行中的轮次，未发送。")
                if not nav.stream(a):
                    return a.send("已暂停，请先发 /connect。")
                if len(cmd.hint.encode()) > 24000 or "\x00" in cmd.hint:
                    return a.send("补充说明过长或格式无效。")
                if nav.selection(a):
                    return nav.send(a, self, cmd.hint, s["turn"])
                return a.steer(cmd.hint)
            if cmd.view == "status":
                if nav.stream(a):
                    self.prompts(nav.sid(a), s, manual=True)
                if not nav.selection(a):
                    s = self.with_items(s, refresh=True)
                return self.put_card(
                    nav.sid(a), cards.overview(nav.label(a), s), kind="menu"
                )
            v = (
                cards.overview(nav.label(a), s, True)
                if cmd.view == "stop"
                else cards.queued(nav.label(a), s)
            )
            return self.put_card(nav.sid(a), v)
        except Refusal:
            return a.send("暂时无法读取 Orca 的实时状态。未执行控制操作。")

    def finish(self, mid, t, text, ok=False):
        a = self.app
        t.update(
            used=True, form=None, actions={}, source=None, view="receipt", result=text
        )
        a.put("card:" + mid, t)
        try:
            a.patch(
                mid,
                cards.notice(a.name, text, "green" if ok else "grey").render(t["ref"]),
            )
        except Exception:
            if a.get("dm") == t["dm"]:
                a.send(text)

    def fold_action(self, e, t, action):
        """Only the current DM's live card can change its own view or stop a listed worker."""
        a = self.app
        mid, sid = e["msg"], t["sid"]
        key = "live:status:" + sid
        current, stream = a.get(key, {}), nav.stream(a) or {}
        if (
            sid != nav.sid(a)
            or ("stop_one" in action and e.get("tag") != "button")
            or current.get("mid") != mid
            or not current.get("busy")
            and not (self.snapshot or {}).get("dock", {}).get("shown")
            or stream.get("chat") != sid
            or a.get("card:" + mid) != t
        ):
            return
        stopping = dict(current.get("stopping", {}))
        page = action.get("fold", current.get("page", -1))
        if not isinstance(page, int) or page < -1:
            return
        try:
            self.scope(sid, True)
            frame = self.read(sid)
        except Refusal:
            self.next = self.sample_at = 0
            return
        if frame["epoch"] != stream.get("epoch") or fingerprint(
            [frame["epoch"], frame.get("turn")]
        ) != current.get("concept"):
            return
        if "stop_one" in action:
            target = action["stop_one"]
            worker_id = target["dispatch"]
            if page < 0 or worker_id in stopping:
                return
            match = next((w for w in frame["workers"] if w["id"] == worker_id), None)
            if (
                match
                and match.get("stop")
                and cards.worker_target(match, frame)["target"] == target
            ):
                # Consume the old button reference first, including if the acknowledgement is lost.
                a.put("card:" + mid, dict(t, actions={}, identity=None))
                stopping[worker_id] = "操作未确认，请查 /status"
                a.put(key, dict(current, stopping=stopping))
                try:
                    result = self.client.request(
                        "workerStop", sid, target=target, **nav.proof(a)
                    )
                    if result.get("requested"):
                        stopping[worker_id] = "已请求停止"
                except Refusal as err:
                    if err.args[0] == "stale":
                        stopping[worker_id] = "状态已变化，未停止"
                self.next = 0
        self.snapshot = frame
        self.sample_at = 0
        self.summary(sid, frame, True, page=page, stopping=stopping)

    def action(self, e, t):
        a = self.app
        mid = e["msg"]
        sid = t["sid"]
        if (
            t.get("used")
            or t["dm"] != a.get("dm")
            or t["bot"] != a.route["bot"]
            or t["home"] != a.home
            or getattr(a, "editing", None) != mid
            or t["dm"] != {k: e.get(k) for k in ("app", "chat", "tenant", "owner")}
        ):
            return
        if sid != nav.sid(a):
            return a.send("这张卡不属于当前会话，未执行操作。")
        if t["expires"] <= time.time():
            return self.finish(mid, t, "操作已过期，请重新发送 /status 或 /queue。")
        if (
            t.get("form")
            and e.get("name")
            == ("submit_" if t.get("single_step") else "review_") + t["ref"]
            and e.get("tag") == "button"
        ):
            try:
                action = cards.review(t["form"], e.get("fields"))
                if t.get("single_step"):
                    action = {"execute": action["review"][0]}
            except cards.OtherAnswerError as exc:
                return a.send(str(exc))
            except (KeyError, TypeError, ValueError):
                return a.send("请完整填写当前表单。")
        else:
            value = e.get("value")
            if (
                not isinstance(value, dict)
                or value.get("ref") != t["ref"]
                or set(value) != {"ref", "action"}
                or not isinstance(value.get("action"), str)
            ):
                return
            action = t["actions"].get(value["action"])
            if not action:
                return
            if t.get("view") == "status" and ("fold" in action or "stop_one" in action):
                if "fold" in action and e.get("tag") not in (
                    "interactive_container",
                    "column_set",
                    "div",
                    "button",
                ):
                    return
                return self.fold_action(e, t, action)
            if e.get("tag") != "button":
                return
        try:
            self.scope(sid, True)
            direct = bool(t.get("single_step") and "execute" in action)
            if direct:
                action = {"commit": [action["execute"]]}
            if not a.get("stream") and ("commit" in action or "review" in action):
                return self.finish(mid, t, "同步已暂停，未执行。请先 /connect。")
            if "commit" in action:
                if (not direct and t.get("view") != "confirm") or a.get(
                    "card:" + mid
                ) != t:
                    return
                # Durable one-shot claim. Never automatically retry an uncertain write.
                t["used"] = True
                a.put("card:" + mid, t)
                results = []
                for spec in action["commit"]:
                    try:
                        result = self.client.request(home=sid, **spec, **nav.proof(a))
                        if result.get("deleted"):
                            results.append("已撤回排队消息。")
                        elif result.get("resolved"):
                            results.append("Orca 已确认处理该请求。")
                        elif result.get("requested"):
                            results.append("Orca 已接收停止请求。")
                        else:
                            raise Refusal("unknown")
                    except Refusal as err:
                        if err.args[0] == "stale":
                            results.append("目标已变化，未执行。")
                        else:
                            results.append("操作未确认，请查看 Orca。没有自动重试。")
                        break
                if len(results) < len(action["commit"]):
                    results.append("其余操作未执行。")
                self.next = 0
                return self.finish(
                    mid,
                    t,
                    "\n".join(results),
                    all(x.startswith(("已", "Orca 已")) for x in results),
                )
            if "review" in action:
                return self.put_card(
                    sid,
                    cards.confirm(a.name, action),
                    mid,
                    kind="confirm",
                    link=t.get("link"),
                    source=t.get("source"),
                )
            if action.get("back") and t.get("source"):
                return self.put_card(
                    sid,
                    cards.ask(nav.label(a), t["source"]),
                    mid,
                    kind="prompt",
                    link=t.get("link"),
                    source=t["source"],
                )
            s = self.read(sid)
            view = (
                cards.queued(a.name, s, action.get("page", 0))
                if action.get("menu") == "queue"
                else cards.overview(a.name, s, True)
            )
            return self.put_card(sid, view, mid)
        except Refusal:
            return self.finish(mid, t, "会话已变化或暂不可用，未确认操作。")
