// Built inside cc-connect's platform/feishu package. Route before attachment
// downloads and session creation. One bot, one tenant, one long connection.
package feishu

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"github.com/larksuite/oapi-sdk-go/v3/event/dispatcher/callback"
	im "github.com/larksuite/oapi-sdk-go/v3/service/im/v1"
	"os"
	"regexp"
	"strings"
)

type obj = map[string]any
type binding struct {
	PairCode                                                     string
	App, Secret, Owner, Tenant, Bot, Group, Direct, Room, Folder string
	SenderOnly                                                   bool
}
type ingress struct {
	claim chan obj
	binding
	persist func(obj) error
	failed  func()
}

var relay *ingress
var msgID = regexp.MustCompile(`^om_[a-zA-Z0-9_-]+$`)
var chatID = regexp.MustCompile(`^oc_[a-zA-Z0-9_-]+$`)
var mentionToken = regexp.MustCompile(`@_user_[0-9]+`)
var mentionKey = regexp.MustCompile(`^@_user_[0-9]+$`)
var resourceID = regexp.MustCompile(`^(img|file)_[a-zA-Z0-9_-]{1,256}$`)

func saveInbox(e obj) error {
	const dir = "data/inbox/"
	f, err := os.CreateTemp(dir, ".gateway-")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if err = json.NewEncoder(f).Encode(e); err == nil {
		err = f.Sync()
	}
	if ce := f.Close(); err == nil {
		err = ce
	}
	if err != nil {
		return err
	}
	id := sha256.Sum256([]byte(e["type"].(string) + "|" + e["id"].(string)))
	if err = os.Rename(f.Name(), fmt.Sprintf("%s%x.json", dir, id)); err != nil {
		return err
	}
	d, err := os.Open(dir)
	if err != nil {
		return err
	}
	defer d.Close()
	return d.Sync()
}
func (r *ingress) base(app, tenant, user, chat, mid string) obj {
	if tenant == "" || tenant != r.Tenant || app != r.App || user != r.Owner || !chatID.MatchString(chat) || !msgID.MatchString(mid) {
		return nil
	}
	return obj{"app": app, "tenant": tenant, "owner": user, "chat": chat, "msg": mid}
}
func (r *ingress) click(ev *callback.CardActionTriggerEvent) (*callback.CardActionTriggerResponse, error) {
	if r.claim != nil || ev == nil || ev.EventV2Base == nil || ev.EventV2Base.Header == nil {
		return nil, nil
	}
	h, x := ev.EventV2Base.Header, ev.Event
	if x == nil || x.Action == nil || x.Context == nil || x.Operator == nil || h.EventID == "" {
		return nil, nil
	}
	e := r.base(h.AppID, h.TenantKey, x.Operator.OpenID, x.Context.OpenChatID, x.Context.OpenMessageID)
	if e == nil || (r.Direct != "" && r.Direct != x.Context.OpenChatID) || x.Operator.TenantKey != nil && *x.Operator.TenantKey != h.TenantKey {
		return nil, nil
	}
	a := x.Action
	e["type"], e["id"], e["tag"], e["value"], e["name"], e["fields"] = "card", h.EventID, a.Tag, a.Value, a.Name, a.FormValue
	if err := r.persist(e); err != nil {
		return nil, err
	}
	return &callback.CardActionTriggerResponse{}, nil
}

type block struct {
	Tag, Text, Href string
	Image           string `json:"image_key"`
	User            string `json:"user_id"`
}
type postBody struct {
	Title   string
	Content [][]block
}

func (r *ingress) message(p *Platform, ev *im.P2MessageReceiveV1) error {
	if ev == nil || ev.EventV2Base == nil || ev.EventV2Base.Header == nil || ev.Event == nil {
		return nil
	}
	h, x := ev.EventV2Base.Header, ev.Event
	s, m := x.Sender, x.Message
	if s == nil || m == nil || s.SenderId == nil || stringValue(s.SenderType) != "user" || s.TenantKey != nil && *s.TenantKey != h.TenantKey {
		return nil
	}
	if r.claim != nil {
		// A short-lived pairing connection never writes model input or
		// processes controls. Derive every identity from the SDK envelope.
		user := stringValue(s.SenderId.OpenId)
		if h.AppID != r.App || h.TenantKey == "" || user == r.Bot || !ownerID.MatchString(user) ||
			r.Owner != "" && r.Owner != user || stringValue(m.ChatType) != "p2p" ||
			!chatID.MatchString(stringValue(m.ChatId)) || !msgID.MatchString(stringValue(m.MessageId)) ||
			stringValue(m.MessageType) != "text" || len(m.Mentions) > 0 ||
			stringValue(m.ParentId) != "" || stringValue(m.ThreadId) != "" {
			return nil
		}
		var content struct {
			Text string `json:"text"`
		}
		if json.Unmarshal([]byte(stringValue(m.Content)), &content) != nil || strings.TrimSpace(content.Text) != r.PairCode {
			return nil
		}
		select {
		case r.claim <- obj{"owner": user, "app": h.AppID, "tenant": h.TenantKey, "chat": *m.ChatId, "msg": *m.MessageId}:
		default:
		}
		return nil
	}
	e := r.base(h.AppID, h.TenantKey, stringValue(s.SenderId.OpenId), stringValue(m.ChatId), stringValue(m.MessageId))
	if e == nil {
		return nil
	}
	group := stringValue(m.ChatType) == "group"
	key := ""
	if group {
		if r.Room != "" && e["chat"] != r.Room {
			return nil
		}
		if r.Group == "" || r.Group != p.getBotOpenID() || r.Group != r.Bot {
			return nil
		}
		for _, v := range m.Mentions {
			if v != nil && v.Id != nil && stringValue(v.Id.OpenId) == r.Group {
				key = stringValue(v.Key)
				break
			}
		}
		if !mentionKey.MatchString(key) {
			return nil
		}
		e["group"], e["mention"] = true, r.Group
	} else if stringValue(m.ChatType) != "p2p" || r.Direct != "" && r.Direct != e["chat"] {
		return nil
	}
	var content struct {
		Text     string
		Image    string `json:"image_key"`
		File     string `json:"file_key"`
		Filename string `json:"file_name"`
		postBody
		Zh *postBody `json:"zh_cn"`
		En *postBody `json:"en_us"`
	}
	if json.Unmarshal([]byte(stringValue(m.Content)), &content) != nil {
		return nil
	}
	var images []string
	var text string
	typ := stringValue(m.MessageType)
	switch typ {
	case "text":
		// DM thread replies can contain the same structured self-mention
		// as a group message. Resolve exact tokens before slash classification.
		keys := map[string]*im.MentionEvent{}
		for _, v := range m.Mentions {
			if v != nil && mentionKey.MatchString(stringValue(v.Key)) {
				keys[*v.Key] = v
			}
		}
		seen := false
		text = mentionToken.ReplaceAllStringFunc(content.Text, func(token string) string {
			v := keys[token]
			if v == nil {
				return token
			}
			if v.Id != nil && stringValue(v.Id.OpenId) == r.Bot {
				seen = true
				return " "
			}
			if name := stringValue(v.Name); name != "" {
				return "@" + name
			}
			return token
		})
		if group && !seen {
			return nil
		}
	case "post":
		post := content.postBody
		if content.Zh != nil {
			post = *content.Zh
		} else if content.En != nil {
			post = *content.En
		}
		var b strings.Builder
		b.WriteString(post.Title)
		seen := false
		for _, row := range post.Content {
			b.WriteString("\n")
			for _, v := range row {
				switch v.Tag {
				case "at":
					if v.User == key || v.User == r.Bot {
						seen = true
					}
					b.WriteString(" ")
				case "md", "text":
					b.WriteString(v.Text)
				case "a":
					b.WriteString(v.Text + " " + v.Href)
				case "img":
					images = append(images, v.Image)
				}
			}
		}
		text = b.String()
		if group && !seen {
			return nil
		}
	case "image":
		images = append(images, content.Image)
	case "media", "file", "audio":
		if group || !resourceID.MatchString(content.File) {
			return nil
		}
		e["resource"] = obj{"key": content.File, "kind": typ, "name": content.Filename}
	default:
		return nil
	}
	text = strings.TrimSpace(text)
	if group && (text == "" || len(images) > 0) {
		return nil
	}
	if len(images) > 0 {
		e["images"] = images
	}
	e["text"], e["id"], e["type"], e["at"] = text, e["msg"], "im", stringValue(m.CreateTime)
	if parent := stringValue(m.ParentId); msgID.MatchString(parent) {
		e["parent"] = parent
	}
	if thread := stringValue(m.ThreadId); threadID.MatchString(thread) {
		e["thread"] = thread
	}
	if root := stringValue(m.RootId); msgID.MatchString(root) {
		e["root"] = root
	}
	return r.persist(e)
}

var regexpCode = regexp.MustCompile(`^code=[0-9]+$`)

var threadID = regexp.MustCompile(`^omt_[a-zA-Z0-9_-]+$`)

var ownerID = regexp.MustCompile(`^ou_[a-zA-Z0-9_-]+$`)
