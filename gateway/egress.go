package feishu

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"github.com/chenhg5/cc-connect/core"
	im "github.com/larksuite/oapi-sdk-go/v3/service/im/v1"
	"os"
	"strconv"
	"time"
)

type command struct {
	Op, Chat, Mid, Kind, Content, Key, Name, Parent, Root, Resource, Card, Thread string
	Data                                                                          []byte
	Sequence                                                                      int
	Before                                                                        int64
}

var invalid = errors.New("invalid gateway request")

func (p *Platform) relayCommand(ctx context.Context, q command) (any, error) {
	if !chatID.MatchString(q.Chat) || q.Mid != "" && !msgID.MatchString(q.Mid) {
		return nil, invalid
	}
	switch q.Op {
	case "download":
		if relay == nil || relay.Direct != "" && q.Chat != relay.Direct {
			return nil, invalid
		}
		return p.downloadPrivate(ctx, relay.Folder, q)
	case "fetch":
		if q.Mid == "" || !resourceID.MatchString(q.Resource) || (q.Kind != "file" && q.Kind != "image") {
			return nil, invalid
		}
		return p.downloadResourceChunked(ctx, q.Mid, q.Resource, q.Kind)
	case "media":
		receipt := obj{}
		ctx = context.WithValue(ctx, receiptKey{}, receipt)
		rc := replyContext{chatID: q.Chat}
		if len(q.Data) == 0 || len(q.Data) > 30<<20 {
			return nil, invalid
		}
		switch q.Kind {
		case "image":
			return receipt, p.SendImage(ctx, rc, core.ImageAttachment{Data: q.Data, FileName: q.Name, MimeType: detectMimeType(q.Data)})
		case "file":
			return receipt, p.SendFile(ctx, rc, core.FileAttachment{Data: q.Data, FileName: q.Name})
		case "audio":
			return receipt, p.SendAudio(ctx, rc, q.Data, "opus")
		case "media":
			return receipt, p.SendVideo(ctx, rc, q.Data, "mp4", q.Name)
		}
	case "quote", "history":
		if relay == nil {
			return nil, invalid
		}
		if q.Op == "quote" {
			return p.relayQuote(ctx, relay.binding, q)
		}
		return p.relayHistory(ctx, relay.binding, q)
	case "patch":
		if q.Mid == "" {
			return nil, invalid
		}
		return nil, p.patchCardMessage(ctx, q.Mid, q.Content)
	case "stream", "finalize":
		if q.Card == "" || q.Sequence < 1 || q.Mid == "" {
			return nil, invalid
		}
		h := &feishuPreviewHandle{messageID: q.Mid, chatID: q.Chat, cardID: q.Card, sequence: q.Sequence - 1}
		if q.Op == "stream" {
			return nil, p.StreamRichCardText(ctx, h, q.Content)
		}
		return nil, p.updateCardEntity(ctx, h, q.Content)
	case "send", "reply", "upload":
		typ, content := q.Kind, q.Content
		card := ""
		if typ == "md" {
			typ, content = buildReplyContent(content)
			if typ == "interactive" {
				content = relayLayout(q.Content, content)
			}
		} else if typ == "preview" {
			typ = "interactive"
			if id, err := p.createCardEntity(ctx, content); err == nil {
				card = id
				content = fmt.Sprintf(`{"type":"card","data":{"card_id":"%s"}}`, id)
			} else {
				return nil, errors.New("entity unavailable")
			}
		} else if typ != "interactive" && typ != "text" && typ != "post" && q.Op != "upload" {
			return nil, invalid
		}
		var mid, stored string
		if q.Op == "send" || q.Op == "upload" {
			b := im.NewCreateMessageReqBodyBuilder().ReceiveId(q.Chat).MsgType(typ).Content(content)
			if q.Key != "" {
				b.Uuid(q.Key)
			}
			resp, err := p.client.Im.Message.Create(ctx, im.NewCreateMessageReqBuilder().ReceiveIdType("chat_id").Body(b.Build()).Build())
			if err != nil {
				return nil, err
			}
			if !resp.Success() || resp.Data == nil {
				return nil, fmt.Errorf("code=%d", resp.Code)
			}
			mid = stringValue(resp.Data.MessageId)
			if q.Op == "upload" && resp.Data.Body != nil {
				stored = attachmentKey(typ, stringValue(resp.Data.Body.Content))
			}
		} else {
			if q.Mid == "" || q.Key == "" {
				return nil, invalid
			}
			b := im.NewReplyMessageReqBodyBuilder().MsgType(typ).Content(content).ReplyInThread(true).Uuid(q.Key)
			resp, err := p.client.Im.Message.Reply(ctx, im.NewReplyMessageReqBuilder().MessageId(q.Mid).Body(b.Build()).Build())
			if err != nil {
				return nil, err
			}
			if !resp.Success() || resp.Data == nil {
				return nil, fmt.Errorf("code=%d", resp.Code)
			}
			mid = stringValue(resp.Data.MessageId)
		}
		if !msgID.MatchString(mid) {
			return nil, invalid
		}
		return obj{"mid": mid, "card": card, "kind": typ, "resource": stored}, nil
	}
	return nil, invalid
}
func RunRelay() {
	fd, err := strconv.Atoi(os.Getenv("RELAY_FD"))
	if err != nil || fd < 3 {
		os.Exit(2)
	}
	pipe := os.NewFile(uintptr(fd), "relay")
	defer pipe.Close()
	in, out := json.NewDecoder(pipe), json.NewEncoder(pipe)
	var b binding
	if in.Decode(&b) != nil || b.App == "" || b.Secret == "" || b.Bot == "" {
		os.Exit(2)
	}
	if b.PairCode != "" {
		if b.SenderOnly || b.Tenant != "" || b.Group != "" || b.Direct != "" || !(ownerID.MatchString(b.Owner) && b.PairCode == "/panel" || len(b.PairCode) >= 18 && b.Owner == "") {
			os.Exit(2)
		}
	} else if b.Tenant == "" || b.Owner == "" {
		os.Exit(2)
	}
	raw, err := New(obj{"app_id": b.App, "app_secret": b.Secret, "allow_from": b.Owner, "thread_isolation": true, "enable_feishu_card": true})
	if err != nil {
		os.Exit(3)
	}
	p := raw.(*interactivePlatform).Platform
	p.resourceMaxBytes = 20 << 20
	// A recovery process needs the same file and identity boundaries,
	// without starting a second receiver for the app.
	relay = &ingress{binding: b, persist: saveInbox, failed: func() { os.Exit(5) }}
	if b.PairCode != "" {
		relay.claim = make(chan obj, 1)
	}
	if !b.SenderOnly {
		ready := gatewayReady{make(chan struct{}, 1)}
		p.SetLifecycleHandler(ready)
		if p.Start(func(core.Platform, *core.Message) {}) != nil || p.getBotOpenID() != b.Bot {
			os.Exit(4)
		}
		defer p.Stop()
		select {
		case <-ready.live:
		case <-time.After(40 * time.Second):
			os.Exit(6)
		}
	}
	if out.Encode(obj{"ok": true}) != nil {
		return
	}
	if relay.claim != nil {
		select {
		case claim := <-relay.claim:
			_ = out.Encode(claim)
		case <-time.After(5 * time.Minute):
		}
		return
	}
	for {
		var q command
		if in.Decode(&q) != nil {
			return
		}
		timeout := 25 * time.Second
		if q.Op == "download" {
			timeout = 5 * time.Minute
		}
		ctx, cancel := context.WithTimeout(context.Background(), timeout)
		data, err := p.relayCommand(ctx, q)
		cancel()
		result := obj{"ok": true, "data": data}
		if err != nil {
			code := "failed"
			if errors.Is(err, invalid) {
				code = "invalid_request"
			}
			if errors.Is(err, context.DeadlineExceeded) {
				code = "timeout"
			}
			var fileErr *os.PathError
			if errors.As(err, &fileErr) {
				code = "storage"
			}
			if errors.Is(err, tooLarge) {
				code = "too_large"
			}
			if regexpCode.MatchString(err.Error()) || err.Error() == "entity unavailable" {
				code = err.Error()
			}
			result = obj{"ok": false, "error": code}
		}
		if out.Encode(result) != nil {
			return
		}
	}
}

// cc-connect uploads media, then calls sendMediaMessage with a Feishu key.
// Keep the actual message id and resource key so delivery can be verified.
type receiptKey struct{}

func (p *Platform) relayMedia(ctx context.Context, rc replyContext, typ, content string, out obj) error {
	data, err := p.relayCommand(ctx, command{Op: "upload", Chat: rc.chatID, Kind: typ, Content: content})
	if err != nil {
		return err
	}
	receipt := data.(obj)
	out["mid"] = receipt["mid"]
	out["upload_key"] = attachmentKey(typ, content)
	// Never treat the upload key as a message-bound resource key.
	// Some media types do not include the body in the send acknowledgment.
	key, _ := receipt["resource"].(string)
	if key == "" {
		id := receipt["mid"].(string)
		if page, e := p.relayRead(ctx, "/"+id, nil); e == nil {
			for _, m := range page.Items {
				if m.MessageID == id && p.usableMessage(m, rc.chatID) && m.Sender.ID == p.appID {
					key = attachmentKey(typ, m.Body.Content)
				}
			}
		}
	}
	out["resource"] = key
	return nil
}

func attachmentKey(typ, raw string) string {
	var keys struct {
		Image string `json:"image_key"`
		File  string `json:"file_key"`
	}
	if json.Unmarshal([]byte(raw), &keys) != nil {
		return ""
	}
	key := keys.File
	if typ == "image" {
		key = keys.Image
	}
	if !resourceID.MatchString(key) {
		return ""
	}
	return key
}

// Wait for the SDK's first successful connection. Upstream owns reconnection.
type gatewayReady struct{ live chan struct{} }

func (s gatewayReady) OnPlatformReady(core.Platform) {
	select {
	case s.live <- struct{}{}:
	default:
	}
}
func (s gatewayReady) OnPlatformUnavailable(core.Platform, error) {}
