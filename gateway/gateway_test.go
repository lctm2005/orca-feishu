package feishu

import (
	"context"
	"encoding/json"
	"github.com/larksuite/oapi-sdk-go/v3/event/dispatcher/callback"
	im "github.com/larksuite/oapi-sdk-go/v3/service/im/v1"
	"strings"
	"testing"
)

func TestRelayIngress(t *testing.T) {
	var events []obj
	r := ingress{binding: binding{App: "cli_lab", Owner: "ou_me", Tenant: "tenant", Bot: "ou_bot", Group: "ou_bot"}, persist: func(e obj) error { events = append(events, e); return nil }}
	p := &Platform{botOpenID: "ou_bot"}
	base := `{"schema":"2.0","header":{"app_id":"cli_lab","tenant_key":"tenant","event_id":"evt"},"event":{"sender":{"sender_type":"user","sender_id":{"open_id":"ou_me"}},"message":{"message_id":"om_trigger","chat_id":"oc_lab","chat_type":"group","message_type":"text","mentions":[{"id":{"open_id":"ou_bot"},"key":"@_user_1"}],"content":"{\"text\":\"@_user_1 test\"}"}}}`
	send := func(s string) {
		var ev im.P2MessageReceiveV1
		if err := json.Unmarshal([]byte(s), &ev); err != nil {
			t.Fatal(err)
		}
		if err := r.message(p, &ev); err != nil {
			t.Fatal(err)
		}
	}
	for _, val := range []string{"ou_me", "cli_lab", "tenant", "ou_bot", "user", "oc_lab"} {
		send(strings.ReplaceAll(base, val, "wrong"))
	}
	send(strings.Replace(base, "@_user_1 test", "@_user_12 test", 1))
	if len(events) > 0 {
		t.Fatal("wrong sender, app, tenant or mention accepted")
	}
	send(base)
	if len(events) != 1 || events[0]["text"] != "test" || events[0]["group"] != true {
		t.Fatal(events)
	}
	post := strings.Replace(base, `"message_type":"text"`, `"message_type":"post"`, 1)
	post = strings.Replace(post, `{\"text\":\"@_user_1 test\"}`, `{\"content\":[[{\"tag\":\"at\",\"user_id\":\"ou_bot\"},{\"tag\":\"a\",\"text\":\"ref\",\"href\":\"https://example.org\"}]]}`, 1)
	send(post)
	if len(events) != 2 || events[1]["text"] != "ref https://example.org" {
		t.Fatal(events)
	}
	var c callback.CardActionTriggerEvent
	err := json.Unmarshal([]byte(`{"schema":"2.0","header":{"app_id":"cli_lab","tenant_key":"tenant","event_id":"evt"},"event":{"operator":{"open_id":"ou_me"},"context":{"open_message_id":"om_test","open_chat_id":"oc_lab"},"action":{"tag":"button","name":"answer_ref","form_value":{"q0":["v0","v1"]}}}}`), &c)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = r.click(&c); err != nil || len(events) != 3 || events[2]["tag"] != "button" || events[2]["fields"] == nil || events[2]["name"] != "answer_ref" {
		t.Fatal("callback fields lost")
	}
	c.Event.Operator.OpenID = "ou_wrong"
	r.click(&c)
	if len(events) != 3 {
		t.Fatal("foreign callback")
	}
}
func TestRelayInvalidTarget(t *testing.T) {
	p := &Platform{}
	for _, q := range []command{{Op: "send", Chat: ""}, {Op: "reply", Chat: "oc_test"}, {Op: "fetch", Chat: "oc_test", Mid: "om_test", Resource: "../file"}} {
		if _, err := p.relayCommand(context.Background(), q); err == nil {
			t.Fatal("bad target")
		}
	}
}

func TestRelayMediaAndScope(t *testing.T) {
	var events []obj
	r := ingress{binding: binding{App: "cli_lab", Owner: "ou_me", Tenant: "tenant", Bot: "ou_bot", Group: "ou_bot", Direct: "oc_dm", Room: "oc_only"}, persist: func(e obj) error { events = append(events, e); return nil }}
	p := &Platform{botOpenID: "ou_bot"}
	for _, kind := range []string{"image", "file", "media", "audio"} {
		for _, chat := range []string{"oc_other", "oc_only", "oc_dm"} {
			raw, _ := json.Marshal(obj{"image_key": "img_aa", "file_key": "file_bb", "file_name": "sample"})
			message := obj{"message_type": kind, "chat_id": chat, "chat_type": "p2p", "content": string(raw), "message_id": "om_s", "parent_id": "om_q"}
			if chat == "oc_only" {
				message["chat_type"] = "group"
				message["mentions"] = []obj{{"id": obj{"open_id": "ou_bot"}, "key": "@_user_1"}}
			}
			event, _ := json.Marshal(obj{"schema": "2.0", "header": obj{"app_id": "cli_lab", "tenant_key": "tenant", "event_id": "eid"}, "event": obj{"sender": obj{"sender_type": "user", "sender_id": obj{"open_id": "ou_me"}}, "message": message}})
			var ev im.P2MessageReceiveV1
			if err := json.Unmarshal(event, &ev); err != nil {
				t.Fatal(err)
			}
			if err := r.message(p, &ev); err != nil {
				t.Fatal(err)
			}
		}
	}
	if len(events) != 4 {
		t.Fatal("media outside DM")
	}
	for _, e := range events {
		if e["chat"] != "oc_dm" || e["parent"] != "om_q" || e["images"] == nil && e["resource"] == nil {
			t.Fatal("incomplete media")
		}
	}
}

func TestRelayImageQuotes(t *testing.T) {
	b := binding{App: "cli_lab", Owner: "ou_me", Direct: "oc_dm"}
	q := command{Op: "quote", Kind: "private", Parent: "om_img", Chat: "oc_dm"}
	item := relayMessage{MessageID: q.Parent, ChatID: q.Chat, MsgType: "image"}
	item.Body.Content = `{"image_key":"img_quote"}`
	item.Sender.ID = b.App
	item.Sender.SenderType = "app"
	check := func(i relayMessage, want bool) {
		t.Helper()
		v, err := quotedImages(b, q, i)
		if want {
			if err != nil || v["mid"] != "om_img" || v["images"].([]string)[0] != "img_quote" {
				t.Fatal(v, err)
			}
		} else if err == nil || v != nil {
			t.Fatal("out-of-scope quote", v)
		}
	}
	check(item, true)
	item.Sender.ID = b.Owner
	item.Sender.SenderType = "user"
	check(item, true)
	item.MsgType = "post"
	item.Body.Content = `{"content":[[{"tag":"img","image_key":"img_quote"}]]}`
	check(item, true)
	bad := item
	bad.Deleted = true
	check(bad, false)
	bad = item
	bad.ChatID = "oc_other"
	check(bad, false)
	bad = item
	bad.MessageID = "om_other"
	check(bad, false)
	bad = item
	bad.Sender.ID = "ou_alice"
	check(bad, false)
	bad = item
	bad.Body.Content = `{"content":[[{"tag":"img","image_key":"file_no"}]]}`
	check(bad, false)
	q.Kind = "text"
	check(item, false)
}

func TestRelayDMThreadMention(t *testing.T) {
	var got obj
	r := ingress{binding: binding{App: "cli_lab", Owner: "ou_me", Tenant: "tenant", Bot: "ou_bot", Direct: "oc_dm"}, persist: func(e obj) error { got = e; return nil }}
	for input, want := range map[string]string{
		"@_user_1 图片什么颜色？":     "图片什么颜色？",
		"@_user_1 /panel":      "/panel",
		"@_user_10 /panel":     "@_user_10 /panel",
		"@_user_1 @_user_2 你好": "@Test 你好",
	} {
		content, _ := json.Marshal(obj{"text": input})
		raw, _ := json.Marshal(obj{"schema": "2.0", "header": obj{"tenant_key": "tenant", "app_id": "cli_lab"}, "event": obj{"sender": obj{"sender_type": "user", "sender_id": obj{"open_id": "ou_me"}}, "message": obj{"parent_id": "om_img", "chat_type": "p2p", "message_id": "om_reply", "chat_id": "oc_dm", "message_type": "text", "content": string(content), "mentions": []obj{{"id": obj{"open_id": "ou_bot"}, "key": "@_user_1"}, {"id": obj{"open_id": "ou_person"}, "key": "@_user_2", "name": "Test"}}}}})
		var e im.P2MessageReceiveV1
		if err := json.Unmarshal(raw, &e); err != nil {
			t.Fatal(err)
		}
		got = nil
		if err := r.message(&Platform{}, &e); err != nil || got["text"] != want || got["parent"] != "om_img" {
			t.Fatal(got, err)
		}
	}
}
