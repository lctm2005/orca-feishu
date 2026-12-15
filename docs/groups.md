# Owner mentions in company groups

Group routing is optional and disabled by default. It shares the existing Home Chat, including its context and permissions. Enable it only if that context is appropriate for the groups where the bot is present. A model can include private details in an otherwise correctly routed answer. Use a separate bot and Home Chat for a different audience.

1. Bind your private chat first. The app needs the [message event](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive), user mentions in groups (`im:message.group_at_msg:readonly`), [group information](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/chat/get) and [reply permission](https://open.feishu.cn/document/server-docs/im-v1/message/reply). Reading all group messages is unnecessary.
2. In the instance working directory, run `touch groups.enabled` and restart the instance. This applies to every internal group the bot joins in the bound tenant. To disable it, remove the marker and restart. Pending requests expire after 24 hours.
3. In an internal test group, use Feishu's mention picker to address the bot from the owner account. Include the task and any links in that message. The service reads no surrounding group history. It accepts text and rich posts containing text and links. Images and slash commands stay in the DM.
4. Check the original thread. An OnIt reaction indicates acceptance when reactions are available. Only one verified, explicitly marked result can be posted to the thread. The group never receives the Home Chat feed, approval cards, status or controls. The owner's existing DM follow state is unchanged. Group requests still work after `/detach`.

## Delivery contract

The receiver checks the app, owner and structured mention. The router compares the tenant with the existing DM binding and verifies the group is internal before admission and again before posting. An event ID ledger deduplicates incoming messages. The original message ID is the sole reply destination.

A per-request random tag and a digest bind the prompt to its Home Chat epoch. The service checks the completed turn, the final visible assistant message, and an independent, successful Orca send receipt. For delegated work the coordinator must explicitly identify a newly created item. A later result must refer to the same tag and update that exact item UID. No general journal entry, worker log or next message is used as a fallback.

A shared turn, missing marker, changed epoch, oversized response or unverifiable result can prevent a group reply. Check the owner's DM or Home Chat. The service claims the reply before posting and does not retry uncertain writes. A crash between claiming and posting can lose the reply. Message correlation cannot guarantee factual accuracy or confidentiality of model-generated prose.
