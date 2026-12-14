const test = require("node:test");
const assert = require("node:assert/strict");
const { accept } = require("./receive.cjs");
const cfg = { appId: "app", owner: "owner" };
const event = {
  app_id: "app",
  tenant_key: "t",
  sender: { sender_type: "user", sender_id: { open_id: "owner" } },
  message: {
    chat_type: "p2p",
    chat_id: "chat",
    message_id: "mid",
    message_type: "text",
    content: JSON.stringify({ text: "/panel" }),
  },
};
test("only the configured owner in a DM", () => {
  assert.equal(accept(cfg, event, "im").text, "/panel");
  for (const bad of [
    { app_id: "other" },
    { tenant_key: null },
    { sender: { ...event.sender, sender_type: "app" } },
    { sender: { ...event.sender, sender_id: { open_id: "other" } } },
    { message: { ...event.message, chat_type: "group" } },
  ])
    assert.equal(accept(cfg, { ...event, ...bad }, "im"), null);
});
test("a rich text slash command stays a command", () => {
  const message = {
    ...event.message,
    message_type: "post",
    content: JSON.stringify({
      zh_cn: { content: [[{ tag: "md", text: "/panel" }]] },
    }),
  };
  assert.equal(accept(cfg, { ...event, message }, "im").text, "/panel");
});
test("callbacks require original context and owner", () => {
  const card = {
    app_id: "app",
    tenant_key: "t",
    event_id: "evt",
    operator: { open_id: "owner" },
    context: { open_chat_id: "dm", open_message_id: "card" },
    action: { value: { action: "view" } },
  };
  assert.equal(accept(cfg, card, "card").msg, "card");
  for (const bad of [{ context: {} }, { operator: {} }, { event_id: null }])
    assert.equal(accept(cfg, { ...card, ...bad }, "card"), null);
});
