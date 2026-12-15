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
test("images use the sender message's resources only", () => {
  const im = (kind, content) =>
    accept(
      cfg,
      {
        ...event,
        message: {
          ...event.message,
          message_type: kind,
          content: JSON.stringify(content),
        },
      },
      "im",
    );
  assert.deepEqual(
    im("image", { image_key: "img_a", path: "/not-local" }).images,
    ["img_a"],
  );
  const post = im("post", {
    zh_cn: {
      content: [
        [
          { tag: "text", text: "look" },
          { tag: "img", image_key: "img_b" },
          { tag: "img", image_key: "img_c" },
        ],
      ],
    },
  });
  assert.equal(post.text, "look");
  assert.deepEqual(post.images, ["img_b", "img_c"]);
});

const groupCfg = { ...cfg, groupBot: "ou_target" };
function groupMessage(message = {}, config = groupCfg, sender = event.sender) {
  return accept(config, {
    ...event, sender, message: {
      ...event.message, chat_type: "group", chat_id: "oc_room", message_id: "om_group",
      mentions: [{ key: "@_user_1", id: {open_id: "ou_target"} }],
      content: JSON.stringify({text: "@_user_1  review changes"}), ...message
    }
  }, "im");
}
test("opt-in group routing requires the real target mention and owner", () => {
  const value = groupMessage();
  assert.equal(value.text, "review changes");
  assert.equal(value.group, true);
  assert.equal(value.mention, groupCfg.groupBot);
  assert.equal(value.chat, "oc_room");
  assert.equal(value.id, value.msg);
  assert.equal(groupMessage({},cfg),null);
  assert.equal(groupMessage({},groupCfg,{...event.sender, sender_id:{open_id:"other"}}),null);
  for (const bad of [
    {mentions:[]}, {mentions:[{key:"@_user_1", id:{open_id:"other"}}]},
    {content:JSON.stringify({text:"@Bot hi"})},
    {content:JSON.stringify({text:"@_user_12 hi"})},
    {content:JSON.stringify({text:"@_user_1"})},
    {message_type:"image",content:JSON.stringify({image_key:"image"})}
  ]) assert.equal(groupMessage(bad),null);
});
test("rich group posts preserve MR links and require an at element",()=>{
 const link={tag:"a",text:"Review",href:"https://example.org/1"};
 const post=(row)=>groupMessage({message_type:"post",content:JSON.stringify({content:[row]})});
 assert.equal(post([link]), null);
 assert.equal(post([{tag:"at",user_id:"@_user_2"},link]), null);
 for (const user_id of ["@_user_1","ou_target"]) {
  const at={tag:"at",user_id};
  assert.equal(post([at,link]).text,"Review https://example.org/1");
  assert.equal(post([at,link,{tag:"img",image_key:"image"}]),null);
 }
});
