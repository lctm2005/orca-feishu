"""Download only resources attached to the authenticated Feishu message."""

import base64
import re
import urllib.request

LIMIT = 10 * 1024 * 1024
TOTAL = 20 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    raise ValueError("unsupported format")


def fetch(app, event):
    mid = event["msg"]
    keys = event["images"]
    if (
        not re.fullmatch(r"om_[A-Za-z0-9_-]+", mid)
        or not isinstance(keys, list)
        or not 1 <= len(keys) <= 6
        or not all(
            isinstance(k, str) and re.fullmatch(r"img_[A-Za-z0-9_-]{1,256}", k)
            for k in keys
        )
    ):
        raise ValueError("invalid resources")
    opener = urllib.request.build_opener(NoRedirect)
    remaining = TOTAL
    out = []
    for key in keys:
        url = f"https://open.feishu.cn/open-apis/im/v1/messages/{mid}/resources/{key}?type=image"
        req = urllib.request.Request(
            url, headers={"Authorization": "Bearer " + app.auth()}
        )
        with opener.open(req, timeout=12) as resp:
            budget = min(LIMIT, remaining)
            data = resp.read(budget + 1)
            if len(data) > budget:
                raise ValueError("oversize")
            remaining -= len(data)
            out.append(
                {"ext": kind(data), "data": base64.b64encode(data).decode("ascii")}
            )
    return out
