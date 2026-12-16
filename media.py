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
    sources = [(event["msg"], event.get("images", []))]
    if "quote_images" in event:
        if event.get("group") or event.get("parent") != event["quote_images"]["mid"]:
            raise ValueError("invalid quote source")
        sources.append((event["parent"], event["quote_images"]["images"]))
    resources = []
    for mid, keys in sources:
        if (
            not re.fullmatch(r"om_[A-Za-z0-9_-]+", mid)
            or not isinstance(keys, list)
            or not all(
                isinstance(k, str) and re.fullmatch(r"img_[A-Za-z0-9_-]{1,256}", k)
                for k in keys
            )
        ):
            raise ValueError("invalid resources")
        resources.extend((mid, key) for key in keys)
    if not 1 <= len(resources) <= 6:
        raise ValueError("invalid resource count")
    opener = urllib.request.build_opener(NoRedirect)
    remaining = TOTAL
    out = []
    for mid, key in resources:
        if hasattr(type(app), "fetch_resource"):
            data = app.fetch_resource(mid, key, "image")
            if len(data) > min(LIMIT, remaining):
                raise ValueError("oversize")
            remaining -= len(data)
            out.append(
                {"ext": kind(data), "data": base64.b64encode(data).decode("ascii")}
            )
            continue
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
