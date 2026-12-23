#!/usr/bin/env python3
"""Render Feishu cards locally. No network and no authority to run commands."""

import html
import re

from richtext import wire_size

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


class OtherAnswerError(ValueError):
    """A correctable error, safe to show without echoing a user's answer."""


def add_other(fields, index):
    fields[-1]["options"].append({"text": pt("其他（自填）"), "value": "other"})
    fields.append(
        {
            "tag": "input",
            "name": f"other{index}",
            "width": "fill",
            "max_length": 500,
            "placeholder": pt(f"第 {index + 1} 题选「其他」时填写"),
        }
    )


def parse_picks(fields, index, options, multi, allow_other):
    value = fields.get(f"q{index}")
    choices = value if multi else [value]
    need(
        isinstance(choices, list)
        and choices
        and all(isinstance(x, str) for x in choices)
        and len(set(choices)) == len(choices)
    )
    values = {f"v{i}": v for i, v in enumerate(options)}
    has_other = "other" in choices
    need(not has_other or allow_other)
    need(all(v in values or v == "other" for v in choices))
    extra = fields.get(f"other{index}", "")
    if extra is None and not has_other:
        extra = ""
    need(isinstance(extra, str))
    if has_other and not extra.strip():
        raise OtherAnswerError(f"请填写第 {index + 1} 题的「其他」答案，尚未提交。")
    if not has_other and extra.strip():
        raise OtherAnswerError(
            f"第 {index + 1} 题已填自定义答案，请选「其他」或清空该输入框。尚未提交。"
        )
    if has_other and ("\x00" in extra or len(extra.encode("utf-16-le")) > 1000):
        raise OtherAnswerError(
            f"第 {index + 1} 题的「其他」答案无效，请控制在 500 字以内。尚未提交。"
        )
    return [values[v] for v in choices if v != "other"], extra.strip()


# Only split a contiguous set of explicitly labelled alternatives. Keep prose
# (including the recommendation after a Markdown list) outside the rows.
_STAGE = re.compile(r"^(?:[-*•] +)?(另有 *)?(P[0-9]{1,2}|[A-Z]) *[：:] *(.+)$")


def _labelled_row(label, color, body):
    # Labels come only from the restricted stage pattern or generated letters.
    badge = md(f"<text_tag color='{color}'>{label}</text_tag>")
    return dict(
        tag="column_set",
        flex_mode="none",
        horizontal_spacing="8px",
        columns=[
            dict(
                tag="column",
                width="46px" if len(label) > 1 else "28px",
                elements=[badge],
            ),
            dict(tag="column", width="weighted", weight=1, elements=[body]),
        ],
    )


def decision_context(title, context):
    original = [md(title + "\n" + context)]
    if "```" in context or "~~~" in context:
        return original
    lines = context.splitlines()
    rows = [(i, m) for i, line in enumerate(lines) if (m := _STAGE.match(line))]
    if not 2 <= len(rows) <= 10:
        return original
    first, last = rows[0][0], rows[-1][0]
    if any(line.strip() and not _STAGE.match(line) for line in lines[first:last]):
        return original
    before = "\n".join(lines[:first]).strip()
    after = "\n".join(lines[last + 1 :]).strip()
    content = [md(title + ("\n" + before if before else ""))]
    comparison = []
    for _, match in rows:
        extra, key, text = match.groups()
        row = _labelled_row(key, "blue", md((extra or "") + text))
        # Shade the whole alternative so wrapped text stays with its badge.
        row["background_style"] = "grey-100"
        badge, description = row["columns"]
        badge["padding"] = "8px 0px 8px 8px"
        description["padding"] = "8px 12px 8px 0px"
        comparison.append(row)
    content.append(
        dict(
            tag="collapsible_panel",
            expanded=True,
            header=dict(title=pt(f"方案对比 · {len(rows)} 项")),
            vertical_spacing="8px",
            elements=comparison,
        )
    )
    if after:
        # A new component prevents Feishu from joining the closing note to the list.
        content.append(md(after))
    return content


def choice_block(prompt, options, order, recommended):
    """Show full replies without turning a row tap into a submission."""
    lines = [md(prompt if "**" in prompt else f"**{prompt}**")]
    for position, index in enumerate(order):
        label = chr(65 + position)
        suggested = index == recommended
        text = ("★ 推荐  " if suggested else "") + options[index]
        lines.append(
            _labelled_row(
                label, "orange" if suggested else "neutral", dict(tag="div", text=pt(text))
            )
        )
    return dict(
        tag="column_set",
        flex_mode="none",
        background_style="grey-50",
        columns=[
            dict(
                tag="column",
                width="weighted",
                weight=1,
                padding="12px",
                vertical_spacing="8px",
                elements=lines,
            )
        ],
    )


def card(v, *, compact=False):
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
    title = "**" + escaped(v["title"]) + "**"
    content = [md(title + "\n" + context)]
    if k == "decision":
        if not compact:
            content = decision_context(title, context)
        if v.get("hint"):
            content.append(dict(md(escaped(v["hint"])), text_size="notation"))
        qs = v["questions"]
        need(1 <= len(qs) <= 5)
        fields = []
        for n, q in enumerate(qs):
            prompt = str(n + 1) + ". " + prose(q["prompt"])
            opts = q.get("options", [])
            if opts:
                need(1 <= len(opts) <= 20 and len(set(opts)) == len(opts))
                rec = q.get("recommended")
                need(rec is None or type(rec) == int and 0 <= rec < len(opts))
                order = list(range(len(opts)))
                # Keep short binary prompts compact. Never preselect an answer.
                show = not compact and 2 <= len(opts) <= 8 and (
                    len(opts) >= 3 or any(len(label) > 20 for label in opts)
                )
                if show:
                    if rec is not None:
                        order.remove(rec)
                        order.insert(0, rec)
                    fields.append(choice_block(prompt, opts, order, rec))
                else:
                    fields.append(md(prompt))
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
                                "text": pt(
                                    (chr(65 + pos) + " · " if show else "")
                                    + opts[i]
                                    + ("（推荐）" if i == rec else "")
                                ),
                                "value": "v" + str(i),
                            }
                            for pos, i in enumerate(order)
                        ],
                    }
                )
                if q.get("other"):
                    add_other(fields, n)
            else:
                fields.append(md(prompt))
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
                    "placeholder": pt("整份答卷的补充说明（可选）"),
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
    result = {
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
    # Keep the existing oversized-form guard in App.display as the final gate.
    if k == "decision" and not compact and wire_size(result) > 27000:
        return card(v, compact=True)
    return result


def draft(view, fields):
    """Pure validation, not a callback receiver. Field names are generated by card()."""
    need(view["kind"] == "decision" and isinstance(fields, dict))
    card(view)
    questions = view["questions"]
    allowed = {"note"} | {f"q{i}" for i in range(len(questions))}
    allowed.update(
        f"other{i}"
        for i, q in enumerate(questions)
        if q.get("options") and q.get("other")
    )
    need(set(fields) <= allowed)
    answer = []
    for i, q in enumerate(questions):
        val = fields.get("q" + str(i))
        if q.get("options"):
            picks, extra = parse_picks(
                fields, i, q["options"], q.get("multi"), q.get("other")
            )
            answer.append({"picks": picks, "other": extra} if extra else picks)
        else:
            need(type(val) == str and val.strip() and len(val) <= 1000)
            answer.append(val.strip())
    note = fields.get("note", "")
    need(type(note) == str and len(note) <= 500)
    return {"stage": "review_only", "answers": answer, "note": note}
