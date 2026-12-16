"""Install discoverable Feishu commands for one app, without touching chat state."""

import time
from urllib.parse import urlencode

PATH = "application/v7/app_slash_commands"
VERSION = "feishu:slash-menu:v1"
SCOPES = "application:app_slash_command:read, application:app_slash_command:write"

# Canonical names only. Aliases and legacy hints remain local to the router.
COMMANDS = {
    "panel": (
        "打开 Orca 面板，查看待确认、任务、自动化和建议",
        "Open the Orca Bot panel",
    ),
    "needs": ("待我处理 · 查看待确认问题", "View pending decisions"),
    "active": ("进行中 · 查看正在处理的事项", "View active items"),
    "closed": ("已关闭 · 翻看归档记录", "Browse closed items"),
    "item": ("事项详情 · 后面加编号，例如 /item 42", "View an item by number"),
    "plans": ("自动化 · 查看计划与执行记录", "View automations and runs"),
    "ideas": ("建议 · 查看 Orca 当前的建议", "View suggestions"),
    "help": ("查看面板命令", "Show command help"),
    "connect": ("恢复跟随本助手的消息", "Resume following"),
    "detach": ("暂停跟随本助手的消息", "Pause following"),
    "status": ("查看真实执行状态及待授权请求", "Show activity and approvals"),
    "stop": ("选择停止本轮或指定子任务", "Choose a turn or worker to stop"),
    "queue": ("查看排队中的消息", "Inspect queued messages"),
    "steer": ("向运行中的会话补充说明", "Steer the active turn"),
    "cancel": ("选择撤回一条排队消息", "Choose a queued message to withdraw"),
}


def registered(post, token):
    names = set()
    params = {"page_size": 50}
    seen = set()
    while True:
        page = post(PATH + "?" + urlencode(params), None, token, "GET")["data"]
        if "items" not in page or not isinstance(page["items"], (list, type(None))):
            raise ValueError("invalid slash response")
        for item in page["items"] or []:
            names.add(item["command"].removeprefix("/").lower())
        if not page.get("has_more"):
            return names
        cursor = page.get("page_token")
        if not cursor or cursor in seen:
            raise ValueError("incomplete slash response")
        seen.add(cursor)
        params["page_token"] = cursor


def ensure(post, token):
    have = registered(post, token)
    created = 0
    for name, (zh, en) in COMMANDS.items():
        if name in have:
            continue
        payload = {
            "command": name,
            "description": {"default_value": zh, "i18n": {"zh_cn": zh, "en_us": en}},
            "icon": {"icon_key": "skill_outlined"},
        }
        if created:
            time.sleep(0.3)
        try:
            post(PATH, payload, token)
        except (RuntimeError, OSError, ValueError):
            # A lost response can follow a successful write. Never blindly replay it.
            have = registered(post, token)
            if name not in have:
                raise
        created += 1
    if created and not COMMANDS.keys() <= registered(post, token):
        raise RuntimeError("incomplete slash registration")
    return created
