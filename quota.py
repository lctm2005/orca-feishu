"""Coalesce standalone five-hour quota notices in one Home Chat stream."""

import hashlib
import re

# A changing countdown is not a new limit. Keep provider and reset time distinct.
NOTICE = re.compile(
    r"API Error:\s*Request rejected \(429\)\s*·\s*"
    r"(?P<provider>[^\r\n]{1,160}?):\s*You['’]ve hit your 5-hour limit\s*·\s*"
    r"resets\s+(?P<reset>\d{1,2}:\d{2}(?:am|pm)?\s*\([A-Za-z0-9_/+.-]+\))"
    r"(?:\s*\(out of its allowance:\s*not asked again before [^()\r\n]{1,64}\))?"
    r"(?:\s*magpie:\s*\(reset after [0-9dhms. ]+\))?",
    re.IGNORECASE,
)


def notice_key(text):
    match = NOTICE.fullmatch(text.strip())
    if not match:
        return None
    key = " ".join(" ".join(match.groups()).casefold().split())
    return hashlib.sha256(key.encode()).hexdigest()


def forward(stream, text, now, deliver):
    """Persist with the cursor only after successful delivery, including on restart."""
    key = notice_key(text)
    if not key:
        return deliver()
    recent = {k: t for k, t in stream.get("quota_notices", {}).items() if now < t}
    if key not in recent:
        deliver()
        # The same wall-clock reset can recur the next day.
        recent[key] = now + 5 * 3600
    stream["quota_notices"] = recent
