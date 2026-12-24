#!/usr/bin/env python3
"""Single Feishu app, one owner DM, one pinned local Orca coordinator."""

import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import time
import tomllib
import urllib.request
import uuid
from contextvars import ContextVar
from pathlib import Path

import answers
import group_tasks
import live
import panel as board
import quota
import richtext
import slash_menu
import visible
import task_nav as nav
from cards import (
    OtherAnswerError,
    block,
    card,
    compact_text,
    draft,
    escaped,
    md,
    prose,
    pt,
)
from commands import Command, classify

os.umask(0o077)
HERE = Path(__file__).resolve().parent
CLI = (
    os.getenv("ORCA_CLI_COMMAND")
    or shutil.which("orca-ide")
    or str(Path.home() / ".orca/cli/bin/orca-ide")
)


def log(*args):
    print(datetime.datetime.now(datetime.timezone.utc).isoformat(), *args, flush=True)


def require(cond):
    if not cond:
        raise ValueError("invalid binding")


def encode(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


_permit = ContextVar("single_message", default=None)


def rpc(*args):
    if args[:2] == ("agent", "send"):
        need = _permit.get()
        require(need is not None and need == args[2:])
        _permit.set(None)
    else:
        require(
            args[:2] in {("bot", "list"), ("bot", "chats"), ("automations", "list")}
            or args[:3] in {("bot", "item", "list"), ("bot", "item", "show")}
        )
    p = subprocess.run(
        [str(CLI), *args, "--json"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=28,
    )
    d = json.loads(p.stdout)
    require(d.get("ok"))
    return d["result"]


def data_key(s):
    return hashlib.sha256(s.encode()).hexdigest()


def post(url, obj, token=None, method="POST"):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    r = urllib.request.Request(
        "https://open.feishu.cn/open-apis/" + url,
        headers=h,
        method=method,
        data=encode(obj).encode() if obj is not None else None,
    )
    with urllib.request.urlopen(r, timeout=12) as out:
        d = json.load(out)
    if d.get("code") != 0:
        log("API error", d.get("code"))
        raise RuntimeError("API error")
    return d


def ui(title, desc, buttons, ref, theme="blue", rows=(), *, narrative=False):
    body = board.description(desc) if narrative else escaped(desc)
    els = [md("**" + escaped(title) + "**\n" + body)]
    if rows:
        els.append(block([md("\n".join("• " + escaped(r) for r in rows))]))
    for i in range(0, len(buttons), 3):
        els.append(
            block(
                [
                    {
                        "tag": "button",
                        "type": "primary_filled" if idx == 0 and not i else "default",
                        "text": pt(text),
                        "width": "fill",
                        "behaviors": [
                            {"type": "callback", "value": {"ref": ref, "action": ac}}
                        ],
                    }
                    for idx, (text, ac) in enumerate(buttons[i : i + 3])
                ]
            )
        )
    return {
        "schema": "2.0",
        "config": {"width_mode": "default", "update_multi": True},
        "header": {"title": pt("Orca · " + title), "template": theme},
        "body": {"elements": els},
    }


def response(v):
    data = json.loads(v) if isinstance(v, str) else v
    return data


def plain_list(qs):
    out = []
    for q in qs:
        o = q.get("options", [])
        labels = [v["label"] if isinstance(v, dict) else v for v in o]
        out.append(
            dict(
                prompt=q["prompt"],
                options=labels,
                other=bool(labels),
                recommended=q.get("recommended"),
                multi=bool(q.get("multi") or q.get("multiple")),
            )
        )
    return out


def ask_data(i, events):
    q = i.get("question") or {}
    if i.get("status") != "needs_you" or not q.get("eventId"):
        return None
    e = next((v for v in events if v.get("id") == q["eventId"]), {})
    if (e.get("data") or {}).get("ask"):
        return e["data"]["ask"]
    if q.get("decisions"):
        questions = []
        for row in q["decisions"]:
            opts = row.get("replies", [])
            if not row.get("question"):
                return q
            questions.append(
                {
                    "prompt": row["question"],
                    "options": opts,
                    "recommended": next(
                        (idx for idx, v in enumerate(opts) if v.get("recommended")),
                        None,
                    ),
                    "multi": row.get("multi", False),
                }
            )
        return {
            "questions": questions,
            "context": q.get("gist") or q.get("text") or i.get("title"),
        }
    return q


def preview_card(name, ticket, result):
    """Separate status, choices and notes even on clients that collapse line breaks."""
    number = str(ticket["number"])
    notice = f"尚未作答。请前往 Orca → {name} → Needs you → #{number} 提交。"
    buttons = [("修改草稿", "retry"), ("返回面板", "home")]
    title = f"{name} · 草稿未提交 · #{number}"
    if ticket.get("kind") == "answer_review":
        title = f"{name} · 核对答案 · #{number}"
        notice = "确认后将回答原问题，可能恢复任务。15 分钟内有效。"
        buttons.insert(0, ("提交到原事项", answers.ACTION))
    page = ui(title, notice, buttons, ticket["ref"], "orange")
    body = page["body"]["elements"]
    rows = []
    for idx, (question, answer) in enumerate(
        zip(ticket["view"]["questions"], result["answers"]), 1
    ):
        if isinstance(answer, dict):
            answer = [*answer["picks"], answer["other"]]
        choice = "、".join(answer) if isinstance(answer, list) else answer
        rows.append(md(f"{idx}. {prose(question['prompt'])}\n\n**{escaped(choice)}**"))
    if result["note"].strip():
        rows.append(md("**补充意见**\n\n" + escaped(result["note"])))
    body[1:1] = rows
    return page


class App:
    def __init__(self, config):
        self.route = config["orca"]
        self.name = self.route["label"]
        self.home = self.route["home"]
        opts = config["feishu"]
        self.app = opts["app_id"]
        self.secret = opts["app_secret"]
        self.owner = opts["owner_open_id"]
        require(
            all(
                isinstance(x, str) and x.strip() and "REPLACE" not in x
                for x in (
                    self.app,
                    self.owner,
                    self.secret,
                    self.home,
                    self.name,
                    self.route["bot"],
                )
            )
        )
        require(
            re.fullmatch("ou_[A-Za-z0-9_-]+", self.owner)
            and re.fullmatch("cli_[A-Za-z0-9_-]+", self.app)
        )
        self.db = sqlite3.connect("data/events.sqlite", isolation_level=None)
        self.db.execute("pragma synchronous=full")
        self.db.execute(
            "create table if not exists kv (k text primary key, val text not null)"
        )
        self.db.execute(
            "create table if not exists events (id text primary key,status text,ts integer)"
        )
        binding = data_key(encode([self.app, self.owner, self.route["bot"], self.home]))
        require(self.get("identity", binding) == binding)
        self.identity = binding
        self.token = None
        self.expires = 0
        self.checked = 0
        self.nextpoll = 0
        self.nextitems = 0

    def get(self, key, default=None):
        row = self.db.execute("select val from kv where k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, k, v):
        self.db.execute("insert or replace into kv values (?,?)", (k, encode(v)))

    def auth(self):
        if time.time() > self.expires:
            d = post(
                "auth/v3/tenant_access_token/internal",
                {"app_id": self.app, "app_secret": self.secret},
            )
            self.token = d["tenant_access_token"]
            self.expires = time.time() + max(30, d.get("expire", 300) - 150)
        return self.token

    def verify(self, force=False):
        if not force and time.time() < self.checked:
            return
        (b,) = [
            x
            for x in rpc("bot", "list")["bots"]
            if x["id"] == self.route["bot"] and not x.get("paused")
        ]
        self.bot = b["name"]
        cs = rpc("bot", "chats", "--bot", self.bot)["chats"]
        require(
            [x["id"] for x in cs if x.get("home") and not x.get("closed")]
            == [self.home]
        )
        self.chat_ids = {x["id"] for x in cs if not x.get("closed")}
        self.checked = time.time() + 75

    def send(self, obj, kind="text", key=None):
        dm = self.get("dm")
        require(dm and dm["app"] == self.app and dm["owner"] == self.owner)
        data = {
            "receive_id": dm["chat"],
            "msg_type": kind,
            "content": encode({"text": obj} if kind == "text" else obj),
        }
        if key:
            data["uuid"] = str(uuid.uuid5(uuid.NAMESPACE_URL, self.app + "|" + key))
        mid = post("im/v1/messages?receive_id_type=chat_id", data, self.auth())["data"][
            "message_id"
        ]
        log("sent", kind)
        return mid

    def patch(self, mid, c):
        require(re.fullmatch(r"om_[A-Za-z0-9_-]+", mid))
        post("im/v1/messages/" + mid, {"content": encode(c)}, self.auth(), "PATCH")

    def display(self, build, ticket=None, key=None):
        ref = secrets.token_hex(12)
        c = build(ref)
        if ticket and ticket.get("kind") == "question":
            # The API encodes the entire card as a JSON string. Reserve space
            # for the envelope and never solicit answers to a partial question.
            if len(encode(encode(c)).encode()) > 28000:
                number = ticket["number"]
                ticket = dict(kind="read", number=number)
                c = ui(
                    f"{self.name} · #{number}",
                    "题目或说明超出卡片容量，请在 Orca 原事项查看完整内容并作答。",
                    [("返回面板", "home")],
                    ref,
                    "orange",
                )
        existing = getattr(self, "editing", None)
        if existing:
            self.patch(existing, c)
            self.put(
                "card:" + existing,
                dict(
                    ticket or {},
                    ref=ref,
                    dm=self.get("dm"),
                    expires=int(time.time()) + 86400,
                ),
            )
            return existing
        try:
            mid = self.send(c, "interactive", key)
        except Exception:
            log("card unavailable")
            self.send(
                self.name
                + " · 卡片未能投递，请发送 /status 检查当前状态。需要原生确认时请在 Orca 处理。"
            )
            return
        self.put(
            "card:" + mid,
            dict(
                ticket or {},
                ref=ref,
                dm=self.get("dm"),
                expires=int(time.time()) + 86400,
            ),
        )
        return mid

    def items(self):
        self.verify()
        d = rpc("bot", "item", "list", "--bot", self.bot, "--all", "--limit", "100")
        require(d.get("botId") == self.route["bot"])
        seen = set()
        while d.get("nextCursor"):
            cursor = d["nextCursor"]
            require(cursor not in seen and len(seen) < 50)
            seen.add(cursor)
            page = rpc(
                "bot",
                "item",
                "list",
                "--bot",
                self.bot,
                "--all",
                "--limit",
                "100",
                "--cursor",
                str(cursor),
            )
            require(page.get("botId") == d["botId"])
            d["items"].extend(page["items"])
            d["nextCursor"] = page.get("nextCursor")
        return d

    def detail(self, n):
        self.verify(True)
        d = rpc("bot", "item", "show", str(int(n)))
        i = d["item"]
        require(
            i["number"] == int(n)
            and (i.get("assignee") or {}).get("botId") == self.route["bot"]
        )
        seen = set()
        while d.get("nextCursor"):
            require(d["events"] and len(seen) < 60)
            after = d["events"][-1]["id"]
            require(after not in seen)
            seen.add(after)
            page = rpc("bot", "item", "show", str(int(n)), "--after", after)
            require(
                page["item"]["uid"] == i["uid"]
                and page["item"]["version"] == i["version"]
            )
            d["events"].extend(page["events"])
            d["nextCursor"] = page.get("nextCursor")
        return d

    def _deliver(self, sid, text):
        # Only a plain, authenticated IM can enter the agent; no card can set this token.
        require(
            sid == self.home
            and classify(text) is None
            and getattr(self, "editing", None) is None
        )
        token = _permit.set(("orca_session_id:" + sid, "--text", text))
        try:
            return self.send_chat(sid, text)
        finally:
            _permit.reset(token)

    def send_chat(self, sid, text):
        self.verify(True)
        require(
            sid == self.home
            and sid in self.chat_ids
            and text.strip()
            and len(text.encode()) <= 24000
            and "\x00" not in text
        )
        r = rpc("agent", "send", "orca_session_id:" + sid, "--text", text)
        req = (r.get("receipt") or r).get("requestId")
        require(r.get("status") != "refused" and req)
        self.put("last", {"id": req, "time": int(time.time())})
        log("submitted to Orca")
        return req

    def steer(self, text):
        require(
            not getattr(self, "editing", None)
            and classify(text) is None
            and text.strip()
            and self.get("stream")
        )
        self.verify(True)
        args = ("orca_session_id:" + self.home, "--now", "--text", text)
        token = _permit.set(args)
        try:
            result = rpc("agent", "send", *args)
        finally:
            _permit.reset(token)
        req = (result.get("receipt") or result).get("requestId")
        require(req and result.get("status") != "refused")
        self.put("last", {"id": req, "time": int(time.time())})
        return self.send("补充说明已交给 Orca，等待执行回执。")

    def group_info(self, chat):
        return post("im/v1/chats/" + chat, None, self.auth(), "GET")["data"]

    def group_receipt(self, request):
        p = subprocess.run(
            [str(CLI), "agent", "wait", request, "--timeout", "1", "--json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=6,
        )
        reply = json.loads(p.stdout)
        return reply.get("result") or {}

    def group_reply(self, mid, content, key, *, chat=None):
        require(re.fullmatch(r"om_[A-Za-z0-9_-]+", mid))
        post(
            "im/v1/messages/" + mid + "/reply",
            dict(
                content=encode(content), msg_type="post", reply_in_thread=True, uuid=key
            ),
            self.auth(),
        )
        log("group result replied")

    def acknowledge(self, event):
        mid = event.get("msg", "")
        if mid == event.get("id") and re.fullmatch(r"om_[\w-]+", mid):
            try:
                post(
                    "im/v1/messages/" + mid + "/reactions",
                    {"reaction_type": {"emoji_type": "OnIt"}},
                    self.auth(),
                )
            except Exception:
                log("reaction unavailable")

    def jobs(self):
        return [
            x
            for x in rpc("automations", "list").get("automations", [])
            if (x.get("bot") or {}).get("botId") == self.route["bot"]
        ]

    def panel(self, view="home", as_text=False, source=None):
        if as_text:
            d = self.items()
            text = "\n".join(
                "#" + str(i["number"]) + " " + i["title"][:80]
                for i in d["items"]
                if i["status"] not in ("done", "canceled")
            )
            return self.send(
                self.name
                + " · "
                + (text or "暂无开放事项")
                + "\n发送 /panel 查看完整面板。"
            )
        kind, _, arg = view.partition(":")
        if kind == "item":
            return self.item_card(int(arg))
        if kind == "draftlook":
            return self.extra("look")
        if kind == "draftmemory":
            return self.extra("memory")
        if kind == "start":
            ident, sig = arg.rsplit(":", 1)
            suggestion = self.suggestion(ident, sig)
            if not suggestion:
                return self.panel("ideas")
            return self.display(
                lambda ref: ui(
                    self.name + " · 任务草稿",
                    suggestion["ask"],
                    [("返回面板", "home")],
                    ref,
                    rows=["仅预览，不向助手发消息。"],
                    narrative=True,
                ),
                {"kind": "local_preview"},
            )
        ticket = {"kind": "menu", "view": view}

        def build(ref):
            if kind == "home":
                items, state, jobs = source or (
                    self.items(),
                    board.native(self.route["bot"]),
                    self.jobs(),
                )
                ticket["snapshot"] = self.signature(items, state, jobs)
                p = board.root(self, ref, items, state, jobs)
            elif kind.removesuffix("_more") in board.BUCKETS:
                p = board.listing(self, ref, self.items(), kind, int(arg or "0"))
            else:
                p = board.more(
                    self,
                    ref,
                    view,
                    board.native(self.route["bot"]),
                    self.jobs() if kind in ("plans", "job") else [],
                )
            ticket["actions"] = p.actions
            return p.card()

        mid = self.display(build, ticket)
        if mid and kind == "home":
            self.put("last_home", mid)
        return mid

    def signature(self, d, state, jobs):
        return data_key(
            encode(
                [
                    d["counts"],
                    [
                        (
                            i.get("uid", i["number"]),
                            i["status"],
                            i.get("version"),
                            i.get("lastEventId"),
                        )
                        for i in d["items"]
                    ],
                    board.automation_rows(state, jobs),
                    board.home_times(d),
                    [(i["id"], i["title"]) for i in board.ideas(state)],
                ]
            )
        )

    def refresh_home(self, d):
        mid = self.get("last_home")
        if not mid:
            for k, t in self.db.execute(
                "select k,val from kv where k like 'card:%' order by rowid desc limit 25"
            ):
                ticket = json.loads(t)
                if (
                    ticket.get("kind") == "menu"
                    and ticket.get("view") == "home"
                    and ticket.get("dm") == self.get("dm")
                ):
                    mid = k[5:]
                    self.put("last_home", mid)
                    break
        if not mid:
            return
        t = self.get("card:" + mid) or {}
        if (
            t.get("kind") != "menu"
            or t.get("view") != "home"
            or t.get("dm") != self.get("dm")
            or t.get("expires", 0) < time.time()
        ):
            return
        state = board.native(self.route["bot"])
        jobs = self.jobs()
        if t.get("snapshot") == self.signature(d, state, jobs):
            return
        self.editing = mid
        try:
            self.panel(source=(d, state, jobs))
        finally:
            self.editing = None
        log("home updated")

    def suggestion(self, ident, sig):
        self.verify(True)
        return next(
            (
                i
                for i in board.ideas(board.native(self.route["bot"]))
                if i["id"] == ident and data_key(i["ask"])[:18] == sig
            ),
            None,
        )

    def extra(self, action):
        text = {
            "look": "仅做一次只读巡检。查看待办与最近变化，给出有证据和下一步的建议。不修改巡检计划，不派工。",
            "memory": "只读核对近期事项，提供值得保留的记忆变更摘要及依据，不写入或展示整份记忆。",
        }[action]
        return self.display(
            lambda ref: ui(
                self.name + " · 草稿预览",
                text,
                [("返回面板", "home")],
                ref,
                rows=["未提交到会话。"],
            ),
            {"kind": "local_preview"},
        )

    def item_card(self, n, key=None):
        d = self.detail(n)
        i = d["item"]
        a = ask_data(i, d["events"])
        title = "#" + str(n) + " · " + compact_text(i["title"])[:70]
        if (
            not a
            or not a.get("questions")
            or len(a["questions"]) > 5
            or (i.get("chat") or {}).get("id") not in self.chat_ids
        ):
            last = next(
                (
                    e["data"]["text"]
                    for e in reversed(d["events"])
                    if e.get("kind") == "commented"
                    and (e.get("data") or {}).get("text")
                ),
                None,
            )
            note = (
                i.get("closeNote")
                or (i.get("wait") or {}).get("text")
                or (i.get("question") or {}).get("text")
                or last
                or i.get("description")
                or i["title"]
            )

            def info(ref):
                c = board.Screen(
                    self,
                    title,
                    ref,
                    self.name
                    + " · "
                    + board.STATUS.get(i["status"], i["status"])
                    + " · "
                    + board.when(i.get("lastActivityAt")),
                )
                c.body.append(
                    md(
                        "**"
                        + ("结论" if i.get("closedAt") else "最新进展")
                        + "**\n"
                        + board.description(note)
                    )
                )
                if i.get("doneMeans") and i["doneMeans"] != note:
                    c.body.append(
                        md("**验收条件**\n" + board.description(i["doneMeans"]))
                    )
                if i["status"] == "needs_you":
                    c.body.append(
                        board.detail("这项需要原生操作。请在 Orca 的对应事项中核对。")
                    )
                c.body.append(
                    block(
                        [
                            {
                                "tag": "button",
                                "type": "primary_filled" if j == 0 else "default",
                                "width": "fill",
                                "text": pt(x),
                                "behaviors": [
                                    {
                                        "type": "callback",
                                        "value": {"ref": ref, "action": v},
                                    }
                                ],
                            }
                            for j, (x, v) in enumerate(
                                [("返回面板", "home"), ("刷新详情", "detail")]
                            )
                        ]
                    )
                )
                return c.card()

            return self.display(info, {"kind": "read", "number": int(n)}, key)
        questions = plain_list(a["questions"])
        context = a.get("context") or i["title"]
        ticket = {
            "kind": "question",
            "number": int(n),
            "uid": i["uid"],
            "chat": i["chat"]["id"],
            "version": i["version"],
            "event": i["question"]["eventId"],
            "hash": data_key(encode(a)),
        }
        view = dict(
            kind="decision",
            bot=self.name,
            title=title,
            context=context if context.strip() else i["title"],
            hint=f"飞书只预览。最终请在 Orca → {self.name} → Needs you → #{n} 作答。",
            questions=questions,
        )

        if answers.enabled():
            view.update(
                native=True, direct=True, hint="选择后点击「提交到原事项」，直接作答。"
            )

        def form(ref):
            c = card(dict(view, ref=ref))
            c["body"]["elements"].append(
                dict(
                    tag="button",
                    type="default",
                    text=pt("返回面板"),
                    behaviors=[
                        dict(type="callback", value=dict(ref=ref, action="home"))
                    ],
                )
            )
            return c

        return self.display(form, dict(ticket, view=view), key)

    def valid(self, t):
        d = self.detail(t["number"])
        i = d["item"]
        a = ask_data(i, d["events"])
        return bool(
            a
            and i["uid"] == t["uid"]
            and i["version"] == t["version"]
            and i["chat"]["id"] == t["chat"]
            and t["chat"] in self.chat_ids
            and i["question"]["eventId"] == t["event"]
            and data_key(encode(a)) == t["hash"]
        )

    def receipt(self, mid, t, text):
        try:
            ref = secrets.token_hex(12)
            choices = [("返回面板", "home")] + (
                [("查看原事项", "detail")] if t.get("number") else []
            )
            self.patch(mid, ui(self.name + " · 回执", text, choices, ref, "blue"))
            self.put(
                "card:" + mid,
                {
                    "kind": "read",
                    "number": t.get("number"),
                    "ref": ref,
                    "expires": time.time() + 86400,
                    "dm": self.get("dm"),
                },
            )
        except Exception:
            t["used"] = True
            self.put("card:" + mid, t)
            log("receipt patch failed")

    def probe_card(self, tag):
        name = self.name
        token = "probe:" + tag
        if self.get(token):
            return "already issued"
        ref = secrets.token_hex(12)
        c = ui(
            name + " · 连接检查",
            "请点击下方按钮，验证飞书是否能把操作传回本机。",
            [("验证回调", "verify")],
            ref,
            "blue",
            ["仅核验按钮，不启动任务，不开启消息跟随。"],
        )
        data = {
            "receive_id": self.owner,
            "msg_type": "interactive",
            "content": encode(c),
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, self.app + "|" + tag)),
        }
        self.put(token, {"status": "sending"})
        r = post("im/v1/messages?receive_id_type=open_id", data, self.auth())["data"]
        mid = r["message_id"]
        chat = r["chat_id"]
        require(mid.startswith("om_") and chat.startswith("oc_"))
        self.put(
            "card:" + mid,
            dict(
                kind="probe",
                owner=self.owner,
                app=self.app,
                chat=chat,
                ref=ref,
                expires=time.time() + 86400,
            ),
        )
        self.put(token, {"status": "sent", "message": mid})
        return "probe sent"

    def verify_probe(self, e, t):
        v = e.get("value") or {}
        require(
            t.get("owner") == self.owner
            and t.get("app") == self.app
            and t.get("chat") == e["chat"]
        )
        require(
            isinstance(v, dict)
            and v.get("ref") == t["ref"]
            and v.get("action") == "verify"
        )
        if self.get("dm"):
            require(e["tenant"] == self.get("dm")["tenant"])
        if t.get("used") or time.time() > t["expires"]:
            return
        self.put("probe_click", {"at": int(time.time()), "patch": False})
        self.patch(
            e["msg"],
            ui(
                self.name + " · 验证通过",
                "已收到你在原私聊中的点击。发 /panel 即可查看事项并开启跟随。",
                [],
                t["ref"],
                "green",
                ["未触发任何 Orca 任务。"],
            ),
        )
        t["used"] = True
        self.put("card:" + e["msg"], t)
        self.put("probe_click", {"at": int(time.time()), "patch": True})
        log("probe click and patch OK")

    def action(self, e):
        mid = e["msg"]
        t = self.get("card:" + mid)
        if (
            not t
            or t.get("used")
            or t.get("dm") != self.get("dm")
            or time.time() > t["expires"]
        ):
            return self.send("卡片已处理或失效，请发 /panel 刷新。")
        v = e.get("value") or {}
        # Only the form's review button can open a draft. Ignore obsolete pick callbacks.
        if t.get("kind") == "question" and (
            t.get("quick") or e.get("tag") in ("select_static", "multi_select_static")
        ):
            return
        if (
            t.get("kind") == "question"
            and t.get("view", {}).get("direct")
            and e.get("name") != "review"
        ):
            if e.get("name") == "answer_" + t["ref"]:
                return answers.submit(self, e, t)
            if e.get("name") or e.get("fields"):
                return
        if (
            e.get("name") == "review"
            and t["kind"] == "question"
            and not t["view"].get("direct")
        ):
            if not self.valid(t):
                return self.receipt(mid, t, "原问题已变化，未提交。")
            try:
                out = draft(dict(t["view"], ref=t["ref"]), e["fields"])
            except OtherAnswerError as exc:
                return self.send(str(exc))
            except (ValueError, KeyError, TypeError):
                return self.send("表单信息不完整，请重新选择。")
            t.update(kind="preview", ref=secrets.token_hex(12))
            answers.offer(t, out)
            self.patch(mid, preview_card(self.name, t, out))
            self.put("card:" + mid, t)
            return
        if not isinstance(v, dict) or v.get("ref") != t["ref"]:
            return
        if t.get("kind") == "item_actions":
            from item_actions import handle

            return handle(self, e, t)
        a = v.get("action")
        if a == answers.ACTION:
            return answers.submit(self, e, t)
        if t.get("kind") == "menu" and t.get("actions"):
            if a not in t["actions"]:
                return
            return self.control(Command(t["actions"][a]))
        if a == "retry" and t["kind"] in ("preview", "confirm", "answer_review"):
            return self.item_card(t["number"])
        if a == "cancel":
            return self.receipt(mid, t, "已取消，没有转交。")
        if a == "home":
            return self.control(Command("home"))
        if a == "detail" and t["kind"] == "read":
            return self.control(Command("item:" + str(t["number"])))
        if t["kind"] == "menu":
            if a in ["pending", "active", "closed"]:
                return self.control(Command(a))
            if a in ["plans", "ideas"]:
                return self.control(Command(a))
            if a in ["look", "memory"]:
                return self.control(Command("tidy" if a == "memory" else "look"))
        if a in ("confirm", "run_draft", "submit", "answer"):
            return self.receipt(
                mid, t, "旧卡已失效，未提交。请发 /needs 查看最新问题。"
            )
        raise ValueError("unrecognized action")

    def activate(self, e, force=False):
        binding = dict(
            chat=e["chat"], owner=e["owner"], tenant=e["tenant"], app=e["app"]
        )
        old = self.get("dm")
        require(old is None or binding == old)
        if old is None or force or self.get("stream", "absent") == "absent":
            self.verify(True)
            with contextlib.closing(visible.view()) as db:
                ep, top = visible.head(db, self.home)
            self.put("stream", dict(epoch=ep, cursor=top, chat=self.home))
            self.put("dm", binding)
            log("bound owner")

    def inbound(self, e):
        require(
            e.get("owner") == self.owner
            and e.get("app") == self.app
            and e.get("tenant")
            and re.fullmatch(r"oc_[\w-]+", e.get("chat", ""))
        )
        if e.get("group"):
            return group_tasks.receive(self, e)
        binding = {k: e[k] for k in ("chat", "owner", "tenant", "app")}
        prior = self.get("dm")
        require(prior is None or prior == binding)
        if e["type"] == "card":
            t = self.get("card:" + e["msg"]) or {}
            if t.get("kind") == "probe":
                return self.verify_probe(e, t)
            require(prior is not None)
            self.editing = e["msg"]
            try:
                if t.get("kind") == "runtime":
                    return live.get(self).action(e, t)
                return self.action(e)
            finally:
                self.editing = None
        require(e["type"] == "im" and isinstance(e.get("text"), str))
        text = e["text"].strip()
        command = None if e.get("images") and not text else classify(text)
        if command is not None:
            # Bind the DM for replies. Browsing must never start or resume a stream.
            if prior is None:
                self.put("dm", binding)
            if e.get("images"):
                return self.send("请把命令和图片分开发送。整条消息未转交。")
            if command.view in live.COMMANDS:
                return live.get(self).command(command)
            if command.view == "pause":
                if nav.selection(self):
                    self.put(nav.KEY, dict(changed=time.time_ns() // 1000000))
                    live.get(self).snapshot = None
                self.put("stream", None)
                return self.send("⚪ 已断开同步")
            if command.view == "resume":
                if not self.get("stream"):
                    self.activate(binding, True)
                else:
                    self.verify(True)
                target = getattr(self, "bot", self.name)
                label = target if target == self.name.replace(" ", "") else self.name
                return self.send(f"🟢 已连接 {label}，持续同步中")
            return self.control(command)
        self.activate(e)
        if not self.get("stream"):
            return self.send("已暂停。请先发 /connect。消息未转交。")
        if len(text.encode()) > 24000 or "\x00" in text:
            return self.send("仅支持 24 KB 内的纯文本。")
        self.acknowledge(e)
        if e.get("images") or e.get("quote_images"):
            return live.get(self).image(e, text)
        if nav.selection(self):
            return nav.send(self, live.get(self), text)
        result = self._deliver(self.home, text)
        live.get(self).started_message()
        return result

    def control(self, command):
        if command.view == "hint":
            return self.send(command.hint)
        if command.view == "text":
            return self.panel(as_text=True)
        return self.panel(command.view)

    def drain(self):
        for p in sorted(
            Path("data/inbox").glob("*.json"), key=lambda p: p.stat().st_mtime
        )[:12]:
            e = json.loads(p.read_text())
            k = data_key(e["type"] + "|" + e["id"])
            if self.db.execute(
                "insert or ignore into events values(?,?,?)",
                (k, "accepted", time.time()),
            ).rowcount:
                status = "processed"
                try:
                    self.inbound(e)
                except Exception as err:
                    status = "uncertain"
                    log("input failed", type(err).__name__)
                    if (self.get("card:" + str(e.get("msg"))) or {}).get(
                        "kind"
                    ) != "probe" and self.get("dm") == dict(
                        chat=e.get("chat"),
                        tenant=e.get("tenant"),
                        app=e.get("app"),
                        owner=e.get("owner"),
                    ):
                        try:
                            if (
                                e.get("type") == "card"
                                or classify(e.get("text", "")) is not None
                            ):
                                self.send("操作未完成。请发 /panel 刷新，未写入 Chat。")
                            else:
                                self.send(
                                    "未能确认操作结果，请核对原 Chat。没有自动重试。"
                                )
                        except Exception:
                            pass
                self.db.execute("update events set status=? where id=?", (status, k))
            p.unlink(missing_ok=True)

    def reconcile(self, items):
        # Only compare against the current native state. No user answers, agent
        # prompts or Worker messages are generated by this process.
        by_id = {i["uid"]: i for i in items["items"]}
        for key, v in self.db.execute(
            "select k,val from kv where k like 'card:%' and json_extract(val,'$.kind') in ('question','preview','confirm','answer_review')"
        ).fetchall():
            t = json.loads(v)
            if (
                t.get("dm") != self.get("dm")
                or t.get("used")
                or t.get("expires", 0) < time.time()
            ):
                continue
            i = by_id.get(t["uid"])
            if not i:
                msg = "该事项已移出当前助手。请在 Orca 查看最新归属。"
            elif i["status"] != "needs_you":
                msg = (
                    "原问题已结束。#"
                    + str(t["number"])
                    + " 当前为「"
                    + board.STATUS.get(i["status"], i["status"])
                    + "」。"
                )
            elif (i.get("question") or {}).get("eventId") != t["event"]:
                msg = "Orca 已更新问题。请查看原事项的最新问题。"
            elif i["version"] != t["version"]:
                msg = "事项版本已变化。请点「查看原事项」重新核对。"
            else:
                continue
            self.receipt(key[5:], t, msg)

    def follow(self):
        st = self.get("stream")
        if not st or not self.get("dm"):
            return
        self.verify()
        require(st["chat"] == self.home)
        with contextlib.closing(visible.view()) as db:
            epoch, top = visible.head(db, self.home)
            if epoch != st["epoch"] or top < st["cursor"]:
                self.put("stream", None)
                return self.send("原对话已变化，跟随暂停。核实后请发 /connect。")
            focus = nav.selection(self)
            batch = [] if focus else list(visible.upcoming(db, st))
        if focus:
            nav.follow(self, focus)
        for n, i, text in batch:
            if text and not text.startswith("待你确认 · #"):

                def deliver():
                    # Stable message ids make retry after a temporary transport failure idempotent.
                    for j, part in enumerate(richtext.posts(text)):
                        self.send(part, "post", key=st["epoch"] + i + "-" + str(j))

                quota.forward(st, text, time.time(), deliver)
            st["cursor"] = n
            self.put("stream", st)
        if time.time() < self.nextitems:
            return
        self.nextitems = time.time() + 10
        items = self.items()
        live.get(self).remember_items(items)
        try:
            self.reconcile(items)
        except Exception as err:
            log("question refresh pending", type(err).__name__)
        for i in items["items"]:
            if (
                i.get("status") != "needs_you"
                or (i.get("snoozedUntil") or 0) > time.time() * 1000
            ):
                continue
            key = (
                "alert:"
                + i["uid"]
                + ":"
                + str((i.get("question") or {}).get("eventId", i["lastEventId"]))
            )
            if not self.get(key):
                if self.item_card(i["number"], key=key):
                    self.put(key, True)
        if time.time() >= getattr(self, "nextrefresh", 0):
            self.nextrefresh = time.time() + 60
            try:
                self.refresh_home(items)
            except Exception as err:
                log("refresh postponed", type(err).__name__)

    def bind_application(self):
        self.verify(True)
        bot = post("bot/v3/info", None, self.auth(), "GET")["bot"]
        require(bot["open_id"] != self.owner and bot.get("activate_status") == 2)
        self.group_bot = bot["open_id"] if group_tasks.enabled() else None
        self.put("identity", self.identity)
        if self.get(slash_menu.VERSION) != self.identity:
            try:
                added = slash_menu.ensure(post, self.auth())
            except (OSError, RuntimeError, KeyError, ValueError, TypeError):
                log(
                    "slash menu not verified; check Feishu permissions",
                    slash_menu.SCOPES,
                )
            else:
                self.put(slash_menu.VERSION, self.identity)
                log("slash menu verified, added", added)
        return bot

    def run(self):
        self.bind_application()
        log("app verified")
        proc = subprocess.Popen(
            ["node", str(HERE / "receive.cjs")], stdin=subprocess.PIPE
        )
        proc.stdin.write(
            encode(
                {
                    "appId": self.app,
                    "secret": self.secret,
                    "owner": self.owner,
                    "groupBot": self.group_bot,
                }
            ).encode()
        )
        proc.stdin.close()
        self.serve(proc)

    def serve(self, proc):
        while proc.poll() is None:
            try:
                self.drain()
            except Exception as e:
                log("event queue error", type(e).__name__)
            try:
                group_tasks.poll(self)
            except Exception as err:
                self.next_group_check = time.time() + 25
                log("group result check deferred", type(err).__name__)
            if time.time() >= self.nextpoll:
                self.nextpoll = time.time() + 4
                try:
                    self.follow()
                except Exception as e:
                    self.nextpoll = time.time() + 35
                    log("watch error", type(e).__name__)
            try:
                live.get(self).poll()
            except Exception as err:
                live.get(self).next = time.time() + 25
                log("runtime update deferred", type(err).__name__)
            time.sleep(0.6)
        raise RuntimeError("WS stopped")


def main(app_class=App):
    import argparse

    parser = argparse.ArgumentParser(
        description="Run one Feishu integration from a private instance directory."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check the local configuration and read-only Orca access without connecting to Feishu",
    )
    args = parser.parse_args()
    config = Path("config.toml")
    if config.stat().st_mode & 0o077:
        raise SystemExit("Run chmod 600 config.toml before starting.")
    with config.open("rb") as f:
        cfg = tomllib.load(f)
    Path("data/inbox").mkdir(parents=True, exist_ok=True)
    with open("data/instance.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another instance already uses this state directory.")
        a = app_class(cfg)
        if args.check:
            a.verify(True)
            with contextlib.closing(visible.view()) as db:
                epoch, top = visible.head(db, a.home)
                list(visible.upcoming(db, dict(epoch=epoch, chat=a.home, cursor=top)))
            a.items()
            a.jobs()
            print("OK: local binding, Home Chat journal, items and automations")
        else:
            a.run()


if __name__ == "__main__":
    main()
