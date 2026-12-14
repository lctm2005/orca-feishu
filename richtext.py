"""Render a visible assistant reply as Feishu rich text, with a bounded wire size."""

import json
import re

# Allow room for Feishu's post envelope and the surrounding message JSON.
LIMIT = 15000
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def wire_size(value):
    inner = json.dumps(value, ensure_ascii=False)
    return len(json.dumps(inner, ensure_ascii=False).encode())


def posts(text):
    """Keep lines together where possible. Close and reopen a split code block."""
    parts, size = [], 0
    fence = opening = ""
    for line in text.splitlines(keepends=True):
        marker = FENCE.match(line)
        if not fence and not marker:
            # Do not promote generated text into mentions or embedded media.
            line = re.sub(r"<(?=at\b)", r"&lt;", line, flags=re.I)
            line = re.sub(r"(?<!\\)!(?=\[)", r"\\!", line)
        while len(line) > LIMIT or size + wire_size(line) > LIMIT:
            if not parts or parts == [opening]:
                # One very long line. Binary search by characters, not UTF-8 bytes.
                lo, hi = 0, min(len(line), LIMIT)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if size + wire_size(line[:mid]) <= LIMIT:
                        lo = mid
                    else:
                        hi = mid - 1
                parts.append(line[:lo])
                line = line[lo:]
                marker = None
            yield post("".join(parts) + ("\n" + fence if fence else ""))
            parts = [opening] if fence else []
            size = wire_size(opening) if fence else 0
        if marker:
            mark, tail = marker.groups()
            if not fence and len(mark) <= 128:
                fence = mark
                opening = mark + tail.strip()[:64] + "\n"
            elif fence and mark.startswith(fence) and not tail.strip():
                opening = fence = ""
        size += wire_size(line)
        parts.append(line)
    if parts:
        yield post("".join(parts))


def post(body):
    return {"zh_cn": {"content": [[{"tag": "md", "text": body}]]}}
