const { test } = require("node:test");
const assert = require("node:assert/strict");
const { handle, format } = require("./client.cjs");
const decisions = Array.from({ length: 5 }, (_, i) => ({
  question: "**问题" + i + "**",
  replies: [{ label: "接受" }, { label: "跳过" }],
}));
const item = {
  uid: "u",
  owner: { botId: "b" },
  chat: { id: "c" },
  version: 1,
  status: "needs_you",
  question: { eventId: "e31", decisions },
};
const data = {
  op: "answer",
  bot: "b",
  chat: "c",
  uid: "u",
  version: 1,
  event: "e31",
  answers: decisions.map((_, i) => (i % 2 ? "接受" : "跳过")),
  note: "问题1 → 假答案",
  requestId: "1".repeat(64),
};
const calls = [];
async function rpc(method, p) {
  if (method === "status.get")
    return {
      capabilities: [
        "bots.item-comment-request-id.v1",
        "bots.item-comment-question-id.v1",
      ],
    };
  if (method === "bots.items.owner.show") return { item };
  assert.equal(method, "bots.items.owner.comment");
  calls.push(p);
  return { eventId: "e32" };
}
test("all five answers, quoted note, question guard and host receipt", async () => {
  calls.length = 0;
  assert.deepEqual(await handle(rpc, data), { ok: true, eventId: "e32" });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].questionId, "e31");
  assert.equal(calls[0].requestId, data.requestId);
  assert.equal(
    calls[0].text,
    "问题0 → 跳过\n问题1 → 接受\n问题2 → 跳过\n问题3 → 接受\n问题4 → 跳过\n> 问题1 → 假答案",
  );
});
test("reject mismatched or incomplete requests without writes", async () => {
  calls.length = 0;
  for (const bad of [
    { uid: "foreign" },
    { chat: "other" },
    { bot: "other" },
    { version: 2 },
    { event: "e2" },
    { answers: [] },
    { answers: Array(5).fill("修改") },
    { op: "other" },
  ]) {
    await assert.rejects(handle(rpc, { ...data, ...bad }));
  }
  await assert.rejects(handle(async () => ({ capabilities: [] }), data));
  assert.equal(calls.length, 0);
});
test("multiple picks follow Orca order", () => {
  const prompt = {
    question: { decisions: [{ ...decisions[0], multi: true }] },
  };
  assert.match(
    format(prompt, { answers: [["跳过", "接受"]], note: "" }),
    /接受, 跳过/,
  );
});

test("explicit Other answers are bound to a single question", () => {
  const ask = {
    question: {
      decisions: [
        { question: "模型?", replies: [{ label: "Claude" }] },
        { question: "范围?", replies: [{ label: "两类都查" }] },
      ],
    },
  };
  const entry = {
    answers: [{ picks: [], other: "Codex" }, "两类都查"],
    note: "仅调查",
  };
  assert.equal(format(ask, entry), "模型? → Codex\n范围? → 两类都查\n仅调查");
  for (const bad of [
    "Codex",
    { picks: ["Claude"], other: "Codex" },
    { picks: [], other: " " },
    { picks: [], other: "x".repeat(501) },
    { picks: ["X"], other: "Y" },
  ])
    assert.throws(() => format(ask, { ...entry, answers: [bad, "两类都查"] }));
  ask.question.decisions[0].multi = true;
  assert.ok(
    format(ask, {
      ...entry,
      answers: [{ picks: ["Claude"], other: "Codex" }, "两类都查"],
    }).includes("Claude, Codex"),
  );
});
