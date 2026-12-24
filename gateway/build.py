"""Build the gateway against a pinned public cc-connect commit in a temporary tree."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = "4105ea7920a59da6de14f034214597d065a886f9"
UPSTREAM = "https://github.com/chenhg5/cc-connect.git"
PKG = "github.com/chenhg5/cc-connect/platform/feishu"


def replace_once(s, before, after):
    if s.count(before) != 1:
        raise SystemExit("Incompatible cc-connect platform code")
    return s.replace(before, after)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "source",
        type=Path,
        nargs="?",
        help="optional local checkout containing the pinned public revision",
    )
    ap.add_argument("output", type=Path)
    ap.add_argument("--linux", action="store_true")
    ap.add_argument(
        "--all-tests",
        action="store_true",
        help="also run the public Feishu platform suite",
    )
    ap.add_argument(
        "--arch",
        choices=("amd64", "arm64"),
        default="amd64",
        help="target architecture for --linux",
    )
    args = ap.parse_args()
    out = args.output.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if args.source is None:
            args.source = root / "upstream"
            subprocess.run(["git", "init", "-q", str(args.source)], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(args.source),
                    "fetch",
                    "--depth=1",
                    "--no-tags",
                    UPSTREAM,
                    REV,
                ],
                check=True,
            )
        # Tests use the public log capture helper.
        with tempfile.TemporaryFile() as f:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(args.source),
                    "archive",
                    REV,
                    "go.mod",
                    "go.sum",
                    "platform/feishu",
                    "core",
                    "internal/testutil",
                ],
                stdout=f,
                check=True,
            )
            f.seek(0)
            subprocess.run(["tar", "-xf", "-"], stdin=f, cwd=root, check=True)
        mod = root / "platform/feishu"
        source = mod / "feishu.go"
        code = source.read_text()
        for sig, impl in [
            (
                "OnP2BotMenuV6(func(ctx context.Context, event *larkapplication.P2BotMenuV6) error {",
                "return relay.menu(event)",
            ),
            (
                "OnP2MessageReceiveV1(func(ctx context.Context, event *larkim.P2MessageReceiveV1) error {",
                "return relay.message(p,event)",
            ),
            (
                "OnP2CardActionTrigger(func(ctx context.Context, event *callback.CardActionTriggerEvent) (*callback.CardActionTriggerResponse, error) {",
                "return relay.click(event)",
            ),
        ]:
            code = replace_once(code, sig, sig + "\n if relay != nil { " + impl + " }")
        code = replace_once(
            code,
            'slog.Error(p.tag()+": websocket fatal error, platform unavailable", "error", err)',
            'if relay != nil { relay.failed() }; slog.Error(p.tag()+": websocket fatal error, platform unavailable", "error", err)',
        )
        signature = "func (p *Platform) sendMediaMessage(ctx context.Context, rc replyContext, msgType, content string) error {"
        code = replace_once(
            code,
            signature,
            signature
            + "\nif v,ok:=ctx.Value(receiptKey{}).(obj);ok{return p.relayMedia(ctx,rc,msgType,content,v)}",
        )
        source.write_text(code)
        for f in HERE.glob("*.go"):
            shutil.copyfile(f, mod / f.name)
        (root / "cmd").mkdir()
        (root / "cmd/main.go").write_text(
            'package main\nimport ("' + PKG + '";"os";"fmt")\n'
            'func main(){ if len(os.Args)==2 && os.Args[1]=="--version" {'
            'fmt.Println("cc-connect ' + REV + '");return };feishu.RunRelay() }\n'
        )
        test_env = dict(
            os.environ,
            GOWORK="off",
            CC_CONNECT_TEST_BINARY="",
            POST_FILES_REPLAY_MANIFEST="",
            POST_FILES_APP_ID="",
            POST_FILES_APP_SECRET="",
        )
        subprocess.run(
            [
                "go",
                "test",
                "-mod=readonly",
                "-count=1",
                "-run",
                "." if args.all_tests else "^TestRelay",
                "-v",
                "./platform/feishu",
            ],
            cwd=root,
            env=test_env,
            check=True,
        )
        env = dict(test_env, CGO_ENABLED="0")
        if args.linux:
            env.update(GOOS="linux", GOARCH=args.arch)
        subprocess.run(
            [
                "go",
                "build",
                "-mod=readonly",
                "-trimpath",
                "-ldflags=-s -w",
                "-o",
                str(out),
                "./cmd",
            ],
            cwd=root,
            env=env,
            check=True,
        )


if __name__ == "__main__":
    main()
