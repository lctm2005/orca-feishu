const { test } = require("node:test"),
  assert = require("node:assert/strict"),
  { handle } = require("./client.cjs");
function fixture(action) {
  const obj = {
    op: "manage",
    action,
    bot: "b",
    chat: "c",
    uid: "id",
    version: 3,
    number: 2,
    others: "e2",
    last: "e3",
    requestId: "a".repeat(64),
    until: action === "snooze" ? Date.now() + 3600000 : null,
  };
  const item = {
    uid: "id",
    number: 2,
    version: 3,
    status: "needs_you",
    chat: { id: "c" },
    owner: { botId: "b" },
    assignee: { botId: "b" },
    lastEventId: "e3",
    othersLastEventId: "e2",
  };
  const writes = [];
  const call = async (method, p) => {
    if (method === "status.get")
      return {
        capabilities: [
          "bots.item-comment-question-id.v1",
          "bots.item-comment-request-id.v1",
        ],
      };
    if (method === "bots.items.owner.show") return { item };
    writes.push([method, p]);
    if (method === "bots.items.owner.snooze") item.snoozedUntil = p.until;
    else item.status = p.status;
    return { items: [{ uid: "id", eventId: "e9" }] };
  };
  return { item, writes, obj, call };
}
for (let action of ["snooze", "done", "canceled"])
  test("paired " + action, async () => {
    let { obj, call, writes } = fixture(action);
    assert.deepEqual(await handle(call, obj), { ok: true, eventId: "e9" });
    assert.equal(writes.length, 1);
    assert.equal(
      writes[0][0],
      "bots.items.owner." + (action === "snooze" ? "snooze" : "status"),
    );
    assert.equal(writes[0][1].items.length, 1);
    assert.deepEqual(
      writes[0][1].items[0],
      action === "snooze" ? { item: "id", othersLastEventId: "e2" } : "id",
    );
    await assert.rejects(handle(call, obj));
    assert.equal(writes.length, 1);
  });
test("reject changed state, unsupported action, invalid receipt", async () => {
  for (const changes of [
    { version: 2 },
    { number: 3 },
    { chat: "z" },
    { others: "e0" },
    { last: "e0" },
    { action: "force" },
    { until: 0 },
    { bot: "other" },
  ]) {
    const { obj, call, writes } = fixture("snooze");
    await assert.rejects(handle(call, { ...obj, ...changes }));
    assert.equal(writes.length, 0);
  }
  const { obj, call } = fixture("done");
  await assert.rejects(
    handle(
      (m, p) =>
        m.endsWith(".status")
          ? { items: [{ uid: "x", eventId: "e10" }] }
          : call(m, p),
      obj,
    ),
  );
});

for (const action of ["done", "canceled", "snooze"])
  test("Orca SQLite :memory: " + action, async () => {
    const { BotItemsStore } = require(process.env.ORCA_STORE_MODULE);
    const store = BotItemsStore.open(":memory:");
    try {
      const actor = { kind: "bot", botId: "b", chatId: "c" },
        owner = { kind: "owner" };
      const { uid } = store.add(
        {
          ownerBotId: "b",
          chatId: "c",
          source: { kind: "home", title: null },
          title: "Synthetic test",
          status: "working",
          links: [],
        },
        actor,
        Date.now(),
      );
      store.set(
        uid,
        {
          status: "needs_you",
          ask: {
            questions: [
              {
                prompt: "Example?",
                options: [{ label: "Yes" }, { label: "No" }],
              },
            ],
          },
        },
        actor,
        Date.now(),
      );
      const previous = store.get(uid),
        { obj, call } = fixture(action);
      Object.assign(obj, {
        uid,
        version: previous.version,
        number: previous.number,
        last: "e" + previous.lastEventId,
        others: "e" + store.viewRows([uid], true).othersLast[uid],
      });
      const rpc = async (m, p) => {
        if (m === "status.get") return call(m, p);
        if (m === "bots.items.owner.show") {
          const r = store.get(uid);
          return {
            item: {
              ...r,
              chat: { id: "c" },
              owner: { botId: "b" },
              lastEventId: "e" + r.lastEventId,
              othersLastEventId:
                "e" + store.viewRows([uid], true).othersLast[uid],
            },
          };
        }
        assert.ok(
          ["bots.items.owner.status", "bots.items.owner.snooze"].includes(m),
        );
        const result = m.endsWith(".snooze")
          ? store.ownerSnooze(
              {
                items: p.items.map((x) => ({
                  uid: x.item,
                  othersLastEventId: Number(x.othersLastEventId.slice(1)),
                })),
                until: p.until,
              },
              owner,
            )
          : store.ownerStatus({ uids: p.items, to: p.status }, owner);
        return {
          items: result.items.map((x) => ({
            uid: x.uid,
            eventId: "e" + x.eventId,
          })),
        };
      };
      const res = await handle(rpc, obj);
      assert.ok(res.ok);
      const actual = store.get(uid);
      if (action === "snooze") {
        assert.equal(actual.snoozedUntil, obj.until);
        assert.equal(actual.status, "needs_you");
      } else assert.equal(actual.status, action);
    } finally {
      store.dispose();
    }
  });
