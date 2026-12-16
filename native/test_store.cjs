const test = require("node:test");
const assert = require("node:assert/strict");
const { handle } = require("./client.cjs");
const { BotItemsStore } = require(process.env.ORCA_STORE_MODULE);

test("Orca in-memory store applies all five answers, emits mail once and rejects replaced asks", async () => {
  const store = BotItemsStore.open(":memory:");
  try {
    const agent = { kind: "bot", botId: "demo", chatId: "chat" };
    const { uid } = store.add(
      {
        ownerBotId: "demo",
        chatId: "chat",
        source: { kind: "home", title: null },
        title: "Training",
        status: "working",
        links: [],
      },
      agent,
      Date.now(),
    );
    const decisions = Array.from({ length: 5 }, (_, i) => ({
      question: "**问题 " + (i + 1) + "**",
      replies: [{ label: "是" }, { label: "否" }],
      ...(i === 2 ? { multi: true } : {}),
    }));
    const ask = {
      questions: decisions.map((d) => ({
        prompt: d.question,
        options: d.replies,
        ...(d.multi ? { multi: true } : {}),
      })),
    };
    store.set(uid, { status: "needs_you", ask }, agent, Date.now());
    const row = store.get(uid);
    const event = "e" + row.questionEvent;
    const item = {
      uid,
      owner: { botId: "demo" },
      chat: { id: "chat" },
      version: row.version,
      status: "needs_you",
      question: { eventId: event, decisions },
    };
    assert.equal(store.viewRows([uid], true).waitingAsks[uid], event);
    let written;
    const apply = (p) =>
      store.ownerComment(
        p.item,
        p.text,
        { kind: "owner" },
        [],
        Date.now(),
        p.requestId,
        Number(p.questionId.slice(1)),
      );
    const rpc = async (method, p) => {
      if (method === "status.get")
        return {
          capabilities: [
            "bots.item-comment-request-id.v1",
            "bots.item-comment-question-id.v1",
          ],
        };
      if (method === "bots.items.owner.show") return { item };
      assert.equal(method, "bots.items.owner.comment");
      written = p;
      return { eventId: "e" + apply(p).eventId };
    };
    const input = {
      op: "answer",
      uid,
      bot: "demo",
      chat: "chat",
      version: row.version,
      event,
      requestId: "f".repeat(64),
      answers: ["是", "否", ["否", "是"], "是", "否"],
      note: "补充说明",
    };
    const reply = await handle(rpc, input);
    assert.equal(store.get(uid).status, "working");
    assert.equal(store.viewRows([uid], true).waitingAsks[uid] ?? null, null);
    assert.equal("e" + apply(written).eventId, reply.eventId);
    const changes = store
      .owedMail(0)
      .mails.flatMap((m) => m.changes.map((c) => c.event))
      .filter((e) => e.kind === "commented" && e.actor.kind === "owner");
    assert.equal(changes.length, 1);
    assert.equal(changes[0].data.answers, event);
    assert.ok(changes[0].data.text.includes("补充说明"));
    store.set(uid, { status: "needs_you", ask }, agent, Date.now());
    assert.throws(
      () => apply({ ...written, requestId: "b".repeat(64) }),
      /new question|no longer waiting/,
    );
    assert.equal(store.get(uid).status, "needs_you");
  } finally {
    store.dispose();
  }
});

test("single-option Other plus normal selection resolves the original ask", async () => {
  const store = BotItemsStore.open(":memory:");
  try {
    const actor = { kind: "bot", botId: "lab", chatId: "lab-chat" };
    const { uid } = store.add(
      {
        ownerBotId: "lab",
        chatId: "lab-chat",
        source: { kind: "home", title: null },
        title: "Other",
        status: "working",
        links: [],
      },
      actor,
      Date.now(),
    );
    const decisions = [
      { question: "模型?", replies: [{ label: "Claude" }] },
      {
        question: "范围?",
        replies: [{ label: "两类都查" }, { label: "一种" }],
      },
    ];
    const ask = {
      questions: decisions.map((d) => ({
        prompt: d.question,
        options: d.replies,
      })),
    };
    store.set(uid, { status: "needs_you", ask }, actor, Date.now());
    const row = store.get(uid);
    const event = "e" + row.questionEvent;
    const item = {
      uid,
      owner: { botId: "lab" },
      chat: { id: "lab-chat" },
      version: row.version,
      status: "needs_you",
      question: { eventId: event, decisions },
    };
    const rpc = async (method, p) => {
      if (method === "status.get")
        return {
          capabilities: [
            "bots.item-comment-request-id.v1",
            "bots.item-comment-question-id.v1",
          ],
        };
      if (method === "bots.items.owner.show") return { item };
      assert.equal(method, "bots.items.owner.comment");
      assert.equal(p.text, "模型? → Codex\n范围? → 两类都查");
      return {
        eventId:
          "e" +
          store.ownerComment(
            p.item,
            p.text,
            { kind: "owner" },
            [],
            Date.now(),
            p.requestId,
            row.questionEvent,
          ).eventId,
      };
    };
    await handle(rpc, {
      op: "answer",
      uid,
      bot: "lab",
      chat: "lab-chat",
      version: row.version,
      event,
      requestId: "a".repeat(64),
      answers: [{ picks: [], other: "Codex" }, "两类都查"],
      note: "",
    });
    assert.equal(store.get(uid).status, "working");
    assert.equal(store.viewRows([uid], true).waitingAsks[uid] ?? null, null);
    const changes = store
      .owedMail(0)
      .mails.flatMap((m) => m.changes.map((c) => c.event))
      .filter((e) => e.kind === "commented");
    assert.equal(changes.length, 1);
    assert.equal(changes[0].data.answers, event);
  } finally {
    store.dispose();
  }
});
