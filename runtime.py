"""Serialized, local-only transport to the paired Orca client. No retry on ambiguous writes."""

import json
import os
import selectors
import subprocess
import time
from pathlib import Path


class Refusal(Exception):
    pass


class Client:
    def __init__(self):
        self.proc = None

    def close(self):
        if self.proc:
            p, self.proc = self.proc, None
            p.stdin.close()
            p.stdout.close()
            if p.poll() is None:
                p.terminate()
            try:
                p.wait(1)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

    def request(self, op, home, **fields):
        if not self.proc or self.proc.poll() is not None:
            self.close()
            self.proc = subprocess.Popen(
                ["node", str(Path(__file__).parent / "native/runtime.cjs")],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        try:
            message = memoryview(
                json.dumps(
                    dict(op=op, home=home, **fields), ensure_ascii=False
                ).encode()
                + b"\n"
            )
            p = self.proc
            with selectors.DefaultSelector() as sel:
                end = time.monotonic() + (90 if op == "images" else 19)
                sel.register(p.stdin, selectors.EVENT_WRITE)
                os.set_blocking(p.stdin.fileno(), False)
                while message:
                    if not sel.select(end - time.monotonic()):
                        raise TimeoutError()
                    n = os.write(p.stdin.fileno(), message[:65536])
                    message = message[n:]
                sel.unregister(p.stdin)
                sel.register(p.stdout, selectors.EVENT_READ)
                raw = bytearray()
                while not raw.endswith(b"\n"):
                    if not sel.select(end - time.monotonic()):
                        raise TimeoutError()
                    block = os.read(p.stdout.fileno(), 65536)
                    if not block or len(raw) > 4 * 1024 * 1024:
                        raise OSError("no complete response")
                    raw.extend(block)
            result = json.loads(raw)
        except (OSError, ValueError):
            self.close()
            raise Refusal("unknown") from None
        if not result.get("ok"):
            raise Refusal(result.get("error", "unknown"))
        return result["result"]
