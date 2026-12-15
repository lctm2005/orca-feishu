"""Classify IM text before any dispatch. Only None is plain conversation."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    view: str
    hint: str = ""


MENU = {
    "panel": "home",
    "home": "home",
    "start": "home",
    "list": "home",
    "refresh": "home",
    "help": "help",
    "status": "status",
    "queue": "queue",
    "cancel": "cancel",
    "stop": "stop",
    "steer": "steer",
    "needs": "pending",
    "active": "active",
    "closed": "closed",
    "plans": "plans",
    "ideas": "ideas",
    "look": "look",
    "tidy": "tidy",
    "connect": "resume",
    "detach": "pause",
}
LEGACY = {
    "菜单": "/panel",
    "唤起": "/panel",
    "面板": "/panel",
    "首页": "/panel",
    "打开面板": "/panel",
    "唤起面板": "/panel",
    "帮助": "/help",
    "当前助手": "/panel",
    "列表": "/status",
    "已关闭": "/closed",
    "待我处理": "/needs",
    "待你处理": "/needs",
    "进行中": "/active",
    "自动化": "/plans",
    "建议": "/ideas",
    "连接": "/connect",
    "断开": "/detach",
    "暂停同步": "/detach",
    "恢复同步": "/connect",
    "刷新": "/panel",
    "返回面板": "/panel",
    "查看详情": "/item 42",
    "预览巡检": "/look",
    "预览记忆整理": "/tidy",
}


def classify(raw):
    text = unicodedata.normalize("NFKC", raw)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf").strip()
    if not text:
        return Command("hint", "请发送纯文本或 /panel。")
    if text in LEGACY:
        return Command("hint", "操作请用 " + LEGACY[text] + "。本条未进入会话。")
    num = re.fullmatch(r"#\s*([0-9]{1,8})", text)
    if num:
        return Command("hint", "查事项请用 /item " + num[1] + "。本条未进入会话。")
    if text[0] not in "/∕⁄":
        if any(
            line.lstrip().startswith(("/", "∕", "⁄")) for line in text.splitlines()[1:]
        ):
            return Command(
                "hint", "检测到多行命令，请单独发送 /panel。本条未进入会话。"
            )
        return None
    # Treat the whole message as control, including malformed, multiline and unknown commands.
    if text[0] != "/":
        return Command("hint", "命令需以 / 开头，请发送 /help。")
    parts = text.split()
    verb = parts[0][1:].lower()
    if verb == "steer" and len(parts) > 1:
        # Keep code and identifiers byte-for-byte. Only the argument is delivered.
        match = re.fullmatch(r"/steer[ \t]+(.+)", raw.strip(), re.I)
        if match and not unicodedata.normalize("NFKC", match[1]).lstrip().startswith(
            ("/", "∕", "⁄")
        ):
            return Command("steer", match[1])
        return Command("hint", "用法：/steer 补充说明（单行正文）")
    if verb == "item":
        if len(parts) == 2 and re.fullmatch(r"#?[1-9][0-9]{0,7}", parts[1]):
            return Command("item:" + parts[1].lstrip("#"))
        return Command("hint", "用法：/item 42")
    if (
        len(parts) == 2
        and verb in ("closed", "needs", "active")
        and re.fullmatch("[1-9][0-9]{0,3}", parts[1])
    ):
        return Command(MENU[verb] + ":" + str(int(parts[1]) - 1))
    if len(parts) == 1 and (verb in MENU or not verb):
        return Command(MENU.get(verb, "help"))
    return Command("hint", "命令或参数无法识别。请发 /help。本条未进入会话。")
