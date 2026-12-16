# Owner mentions in company groups

**English** · [简体中文](groups.zh-CN.md)  /  [Project home](../README.md)

Group routing is off by default. When enabled, the bound owner can mention the bot in an internal Feishu group. A verified result goes back to the original thread. The group receives no Home Chat feed, approvals, status cards, or controls.

> [!WARNING]
> Group tasks share the private Home Chat’s context and permissions. A correctly routed reply can still disclose private information. Use a separate bot and Home Chat if the audience differs.

## Enable and test

1. [Bind the owner’s private chat](../README.md#quick-start) first. Subscribe to the [message event](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive) and grant `im:message.group_at_msg:readonly`, [group information access](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/chat/get), and [reply permission](https://open.feishu.cn/document/server-docs/im-v1/message/reply). Reading all group messages is unnecessary.
2. Check the audience before enabling routing. By default it covers every internal group the bot joins in the bound tenant. Only the [Go gateway](cc-gateway.md#configure-an-isolated-instance) supports restricting access to a single `test_group`.
3. Create the marker in the instance directory and restart the receiver. For the example systemd service, run the following commands.

```sh
touch "$HOME/.local/state/orca-feishu/demo/groups.enabled" &&
  systemctl --user restart orca-feishu@demo
```

In an internal test group, use the owner account and Feishu’s mention picker. Include the task and any links in the same text message or rich post. Send images and slash commands privately. When reactions are available, **OnIt** indicates acceptance. Check the original thread for the result.

## Disable group routing

Move `groups.enabled` out of the instance directory and restart the receiver. Pending requests expire after 24 hours. Group handling is independent of private forwarding. Sending `/detach` leaves group requests enabled.

## Delivery contract

| Stage | What the service verifies |
| --- | --- |
| Admission | Check the app, owner, structured mention, and tenant against the DM binding. Verify that the group is internal and deduplicate incoming event IDs. |
| Attribution | Match a random request tag, prompt digest, and Home Chat journal epoch to a completed turn, its final visible assistant reply, and a successful Orca send receipt. |
| Delegation | The coordinator must identify a newly created item. A subsequent result must carry the same tag and update that exact item UID. |
| Reply | Recheck the group, then claim the reply before posting to the original message ID. The service never substitutes an unrelated journal entry, worker log, or later reply. |

If no reply arrives, inspect the owner’s DM or Home Chat. A shared turn, missing tag, changed journal epoch, oversized reply, or unverifiable result can prevent delivery. A crash between claiming and posting can also lose a reply. The service avoids retrying uncertain writes. These checks establish message origin only. Review the content for accuracy and confidentiality.
