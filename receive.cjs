// One verified app per process. Authentication arrives over the inherited pipe.
"use strict";
const fs = require("node:fs"),
  crypto = require("node:crypto"),
  L = require("@larksuiteoapi/node-sdk");
const log = (msg) => console.log(new Date().toISOString(), msg);
function accept(c, e, type) {
  const own =
    type === "im" ? e.sender?.sender_id?.open_id : e.operator?.open_id;
  if (!own || own !== c.owner || e.app_id !== c.appId) return null;
  const tenant = e.tenant_key || e.sender?.tenant_key || e.operator?.tenant_key;
  if (!tenant || typeof tenant !== "string") return null;
  let payload, id;
  if (type === "im") {
    const m = e.message;
    const group = m?.chat_type === "group";
    const mention = group && Array.isArray(m.mentions) &&
      m.mentions.find(x => c.groupBot && x?.id?.open_id === c.groupBot);
    if (
      !m ||
      (m.chat_type !== "p2p" && !mention) ||
      e.sender?.sender_type !== "user" ||
      !m.chat_id ||
      !m.message_id
    )
      return null;
    id = m.message_id;
    let text = "";
    const images = [];
    try {
      const raw = JSON.parse(m.content);
      if (m.message_type === "image") images.push(raw.image_key);
      if (m.message_type === "text") {
        text = raw.text;
        if (group) {
          if (!/^@_user_\d+$/.test(mention.key)) return null;
          const marker = new RegExp(mention.key + "(?!\\d)", "g");
          if (typeof text !== "string" || !marker.test(text)) return null;
          text = text.replace(marker, " ");
        }
      }
      if (m.message_type === "post") {
        const data = raw.zh_cn || raw.en_us || raw;
        if (group && !data.content.some(row => row.some(x =>
          x.tag === "at" && (x.user_id === c.groupBot ||
            (mention.key && x.user_id === mention.key))))) return null;
        for (const row of data.content || [])
          for (const block of row)
            if (block.tag === "img") images.push(block.image_key);
        const parts = (data.content || []).map((row) =>
          row
            .map((x) =>
              x.tag === "text" || x.tag === "md"
                ? x.text
                : x.tag === "a"
                  ? (x.text || "") + " " + (x.href || "")
                  : "",
            )
            .join(""),
        );
        text = [data.title || "", ...parts].join("\n");
      }
    } catch {
      return null;
    }
    if (group && (images.length || !text.trim())) return null;
    payload = {
      chat: m.chat_id,
      msg: id,
      ...(group ? { group: true, mention: c.groupBot } : {}),
      ...(images.length ? { images } : {}),
      text: typeof text === "string" ? text.trim() : "",
      at: m.create_time,
    };
  } else {
    const a = e.action,
      ctx = e.context || e;
    if (!a || !ctx.open_chat_id || !ctx.open_message_id) return null;
    id = e.event_id;
    if (!id) return null;
    payload = {
      chat: ctx.open_chat_id,
      msg: ctx.open_message_id,
      tag: a.tag,
      name: a.name,
      value: a.value,
      fields: a.form_value,
    };
  }
  return { app: c.appId, owner: own, tenant, type, id, ...payload };
}
function persist(v) {
  const name = crypto
    .createHash("sha256")
    .update(v.type + "|" + v.id)
    .digest("hex");
  const temp = "data/inbox/." + crypto.randomUUID();
  const fd = fs.openSync(temp, "wx", 0o600);
  try {
    fs.writeFileSync(fd, JSON.stringify(v));
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  fs.renameSync(temp, "data/inbox/" + name + ".json");
  const dir = fs.openSync("data/inbox", "r");
  try {
    fs.fsyncSync(dir);
  } finally {
    fs.closeSync(dir);
  }
}
async function start() {
  const c = JSON.parse(fs.readFileSync(0, "utf8"));
  const logger = {
    debug() {},
    info() {},
    trace() {},
    warn() {},
    error() {
      log("sdk-error");
    },
  };
  const handlers = new L.EventDispatcher({ logger }).register({
    "im.message.receive_v1": async (e) => {
      let v = accept(c, e, "im");
      if (v) {
        persist(v);
        log(v.group ? "accepted group mention" : "accepted DM");
      } else log("ignored inbound");
    },
    "card.action.trigger": async (e) => {
      let v = accept(c, e, "card");
      if (!v) return { toast: { type: "error", content: "请在原私聊中操作" } };
      persist(v);
      log("card received");
      if (v.value?.action === "fold") return {};
      return { toast: { type: "info", content: "已收，正在核对状态" } };
    },
  });
  const client = new L.WSClient({
    appId: c.appId,
    appSecret: c.secret,
    domain: L.Domain.Feishu,
    logger,
    autoReconnect: true,
    onReady: () => log("WS_READY"),
    onReconnecting: () => log("WS_RECONNECTING"),
    onReconnected: () => log("WS_READY"),
    onError: () => {
      log("WS_FAILED");
      process.exit(1);
    },
  });
  await client.start({ eventDispatcher: handlers });
}
if (require.main === module)
  start().catch(() => {
    log("start failed");
    process.exit(1);
  });
module.exports = { accept };
