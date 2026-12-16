"use strict";
// Interactive Feishu client. Only a human confirmation may invoke "answer".
const fs = require("node:fs");
const api = require("./orca-api.cjs");
const CHECKS = [
  "bots.item-comment-question-id.v1",
  "bots.item-comment-request-id.v1",
];
const LINK = "answer.link";
function check(ok, code = "invalid") {
  if (!ok) throw Object.assign(new Error(code), { safeCode: code });
}
function connection(link) {
  const offer = api.decodePairingOffer(link);
  const url = new URL(offer.endpoint);
  check(
    url.protocol === "ws:" &&
      url.hostname === "127.0.0.1" &&
      !url.username &&
      !url.password &&
      !offer.relay &&
      offer.scope !== "mobile",
    "local_only",
  );
  return { offer, conn: api.pairedRuntimeConnectionFromOffer(offer) };
}
function rpc(conn) {
  return async (method, params) => {
    const res = await api.sendRemoteRuntimeRequestOnSocket(
      conn,
      method,
      params,
      5000,
    );
    check(
      res.ok,
      [
        "item_changed",
        "item_closed",
        "invalid_argument",
        "permission_denied",
      ].includes(res.error?.code)
        ? res.error.code
        : "rejected",
    );
    return res.result;
  };
}
async function compatible(call) {
  const status = await call("status.get");
  check(
    CHECKS.every((c) => status.capabilities?.includes(c)),
    "unsupported",
  );
  return status.capabilities;
}
async function pair(input) {
  check(!fs.existsSync(LINK), "exists");
  const strings = (v) =>
    typeof v === "string"
      ? [v]
      : v && typeof v === "object"
        ? Object.values(v).flatMap(strings)
        : [];
  const [link] = strings(input).filter((s) => s.startsWith("orca://pair"));
  check(link, "missing_offer");
  const { offer, conn } = connection(link);
  const caps = await compatible(rpc(conn));
  const saved = await api.exchangeRemotePairingTicket({
    pairingCode: link,
    offer,
    hostCapabilities: caps,
  });
  fs.writeFileSync(LINK, saved, { mode: 0o600, flag: "wx", flush: true });
  await compatible(rpc(connection(saved).conn));
  return { ok: true, exchanged: saved !== link };
}
function format(item, entry) {
  const decisions = item.question.decisions;
  const { answers, note } = entry;
  check(
    Array.isArray(decisions) &&
      decisions.length > 0 &&
      decisions.length <= 5 &&
      decisions.length === answers.length,
    "shape",
  );
  const picks = decisions.map((d, i) => {
    const a = answers[i],
      options = d.replies.map((x) => x.label);
    if (a && typeof a === "object" && !Array.isArray(a)) {
      const { picks, other } = a;
      check(
        options.length > 0 &&
          Object.keys(a).length === 2 &&
          typeof other === "string" &&
          other.trim() &&
          other.length <= 500 &&
          !other.includes("\x00") &&
          Array.isArray(picks) &&
          (d.multi || picks.length === 0) &&
          new Set(picks).size === picks.length &&
          picks.every((x) => options.includes(x)),
        "choice",
      );
      return api.botItemPicksText(d.replies, new Set(picks), other);
    }
    if (Array.isArray(a)) {
      check(
        d.multi &&
          a.length &&
          new Set(a).size === a.length &&
          a.every((x) => options.includes(x)),
        "choice",
      );
      return api.botItemPicksText(d.replies, new Set(a));
    }
    check(
      typeof a === "string" &&
        a.trim() &&
        (!options.length || (!d.multi && options.includes(a))),
      "choice",
    );
    return a;
  });
  check(typeof note === "string" && note.length <= 500);
  const shape = { decisions, body: item.question.gist || "" };
  const text = note.trim()
    ? api.botItemRideAlongText(shape, picks, note)
    : api.botItemAnswersText(shape, picks);
  check(text.trim() && !text.includes("\x00"));
  return text;
}
async function handle(call, input) {
  await compatible(call);
  const { op, uid, bot, chat, version, event, requestId } = input;
  check(typeof uid === "string" && uid && typeof bot === "string" && bot);
  const show = () =>
    call("bots.items.owner.show", { item: uid, botId: bot, newest: true });
  const { item } = await show();
  check(
    item.uid === uid && item.owner.botId === bot && item.chat.id === chat,
    "wrong_item",
  );
  if (op === "check") return { ok: true };
  check(
    op === "answer" &&
      /^e[1-9][0-9]*$/.test(event) &&
      /^[a-f0-9]{64}$/.test(requestId),
  );
  check(
    item.version === version &&
      !item.chat.gone &&
      item.status === "needs_you" &&
      item.question?.eventId === event &&
      (!item.waitingAsk || item.waitingAsk === event) &&
      (!item.assignee || item.assignee.botId === bot),
    "item_changed",
  );
  const text = format(item, input);
  const receipt = await call("bots.items.owner.comment", {
    item: uid,
    botId: bot,
    questionId: event,
    requestId,
    text,
  });
  check(/^e[1-9][0-9]*$/.test(receipt?.eventId), "no_receipt");
  return { ok: true, eventId: receipt.eventId };
}
async function main() {
  const input = JSON.parse(fs.readFileSync(0, "utf8"));
  if (process.argv[2] === "pair") return pair(input);
  return handle(rpc(openConnection()), input);
}
function openConnection() {
  const st = fs.statSync(LINK);
  check(
    st.isFile() && st.uid === process.getuid() && !(st.mode & 0o077),
    "private_link_required",
  );
  const { conn } = connection(fs.readFileSync(LINK, "utf8").trim());
  return conn;
}
if (require.main === module)
  main()
    .then((r) => console.log(JSON.stringify(r)))
    .catch((e) => {
      console.log(
        JSON.stringify({ ok: false, error: e.safeCode || "unavailable" }),
      );
      process.exitCode = 1;
    });
module.exports = { format, handle, openConnection };
