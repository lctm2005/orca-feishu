#!/usr/bin/env python3
"""Render Feishu cards locally. No network and no authority to run commands."""

import html
import re

BUTTONS = {
    "home": [("待我处理", "needs"), ("进行中", "active"), ("已关闭", "archive")],
    "closed": [("查看记录", "inspect"), ("下一页", "next")],
    "automation": [
        ("巡检记录", "look"),
        ("记忆摘要", "memory"),
        ("计划详情", "schedule"),
    ],
    "suggestion": [("预览任务", "preview"), ("稍后", "later"), ("忽略", "dismiss")],
    "receipt": [("刷新回执", "refresh")],
    "native": [("刷新状态", "refresh")],
    "stale": [("查看最新", "refresh")],
    "memory": [("查看依据", "evidence"), ("保留原样", "keep")],
}


def need(x):
    if not x:
        raise ValueError("invalid card data")


def pt(s):
    need(isinstance(s, str) and s.strip())
    return {"tag": "plain_text", "content": s}


def escaped(s):
    need(isinstance(s, str) and s.strip())
    return re.sub(r"([*_`~\[\]\\])", r"\\\1", html.escape(s, quote=False))


def prose(s):
    """Let Feishu render Markdown without enabling tags, images or named links."""
    need(isinstance(s, str) and s.strip())
    # Keep ordinary brackets (e.g. code indexing). Neutralize link/image
    # destinations, reference links and definitions, including wrapped ones.
    return re.sub(r"\](?=\s*[(\[:])", "&#93;", html.escape(s, quote=False))


def compact_text(value):
    """Readable one-line summaries for plain_text slots, never for inputs."""
    text = " ".join(str(value or "").split())
    text = re.sub(r"^#{1,6} +", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"(\*\*|~~|`)(.+?)\1", r"\2", text) or "—"


def md(s):
    return {"tag": "markdown", "content": s}


def block(elements):
    return {
        "tag": "column_set",
        "flex_mode": "none",
        "columns": [
            {"tag": "column", "width": "weighted", "weight": 1, "elements": [e]}
            for e in elements
        ],
    }


def card(v):
    k = v["kind"]
    ref = v["ref"]
    need(k in BUTTONS or k == "decision")
    need(isinstance(ref, str) and re.fullmatch("[a-zA-Z0-9_-]{8,64}", ref))
    color = {
        "decision": "orange",
        "native": "orange",
        "stale": "grey",
        "closed": "green",
        "suggestion": "turquoise",
    }.get(k, "blue")
    narrative = k in {"decision", "closed", "suggestion", "automation", "memory"}
    render = prose if narrative else escaped
    context = render(v["context"])
    content = [md("**" + escaped(v["title"]) + "**\n" + context)]
    if k == "decision":
        if v.get("hint"):
            content.append(md(escaped(v["hint"])))
        qs = v["questions"]
        need(1 <= len(qs) <= 5)
        fields = []
        for n, q in enumerate(qs):
            fields.append(md(str(n + 1) + ". " + prose(q["prompt"])))
            opts = q.get("options", [])
            if opts:
                need(1 <= len(opts) <= 20 and len(set(opts)) == len(opts))
                rec = q.get("recommended")
                need(rec is None or type(rec) == int and 0 <= rec < len(opts))
                fields.append(
                    {
                        "tag": "multi_select_static"
                        if q.get("multi")
                        else "select_static",
                        "name": "q" + str(n),
                        "width": "fill",
                        "required": True,
                        "placeholder": pt(
                            "请选择，可多选" if q.get("multi") else "请选择"
                        ),
                        "options": [
                            {
                                "text": pt(x + ("（推荐）" if i == rec else "")),
                                "value": "v" + str(i),
                            }
                            for i, x in enumerate(opts)
                        ],
                    }
                )
            else:
                fields.append(
                    {
                        "tag": "input",
                        "name": "q" + str(n),
                        "required": True,
                        "input_type": "multiline_text",
                        "placeholder": pt("填写你的判断"),
                    }
                )
        fields.extend(
            [
                {
                    "tag": "input",
                    "name": "note",
                    "max_length": 500,
                    "placeholder": pt("补充说明（可选）"),
                },
                {
                    "tag": "button",
                    "text": pt(
                        "提交到原事项"
                        if v.get("direct")
                        else "核对答案"
                        if v.get("native")
                        else "仅预览草稿"
                    ),
                    "type": "primary_filled",
                    "name": "answer_" + ref if v.get("direct") else "review",
                    "form_action_type": "submit",
                },
            ]
        )
        content.append({"tag": "form", "name": "decisions", "elements": fields})
        content.append(
            md(
                "提交后可能恢复任务。"
                if v.get("native")
                else "<font color='grey'>只预览，不提交。最终请在 Orca 原事项中作答。</font>"
            )
        )
    else:
        if v.get("rows"):
            need(len(v["rows"]) <= 5)
            content.append(block([md("\n".join("• " + render(r) for r in v["rows"]))]))
        content.append(
            block(
                [
                    {
                        "tag": "button",
                        "type": "primary_filled" if i == 0 else "default",
                        "width": "fill",
                        "text": pt(label),
                        "behaviors": [
                            {
                                "type": "callback",
                                "value": {"ref": ref, "action": action},
                            }
                        ],
                    }
                    for i, (label, action) in enumerate(BUTTONS[k])
                ]
            )
        )
    return {
        "schema": "2.0",
        "config": {"width_mode": "default", "update_multi": True},
        "header": {
            "template": color,
            "title": pt(
                v["bot"]
                + " · "
                + {
                    "decision": "待作答"
                    if v.get("native")
                    else "草稿 · 需在 Orca 提交",
                    "receipt": "处理回执",
                    "closed": "归档",
                    "automation": "计划与记录",
                    "memory": "记忆整理",
                    "native": "返回 Orca",
                    "stale": "状态变化",
                    "home": "工作台",
                    "suggestion": "下一步建议",
                }.get(k)
            ),
        },
        "body": {"direction": "vertical", "elements": content},
    }


def draft(view, fields):
    """Pure validation, not a callback receiver. Field names are generated by card()."""
    need(view["kind"] == "decision" and isinstance(fields, dict))
    card(view)
    need(
        set(fields)
        <= set(["note"] + ["q" + str(i) for i in range(len(view["questions"]))])
    )
    answer = []
    for i, q in enumerate(view["questions"]):
        val = fields.get("q" + str(i))
        if q.get("options"):
            choices = val if q.get("multi") else [val]
            need(
                type(choices) == list
                and choices
                and all(isinstance(s, str) for s in choices)
                and len(set(choices)) == len(choices)
            )
            opts = {"v" + str(j): label for j, label in enumerate(q["options"])}
            need(all(v in opts for v in choices))
            answer.append([opts[v] for v in choices])
        else:
            need(type(val) == str and val.strip() and len(val) <= 1000)
            answer.append(val.strip())
    note = fields.get("note", "")
    need(type(note) == str and len(note) <= 500)
    return {"stage": "review_only", "answers": answer, "note": note}
