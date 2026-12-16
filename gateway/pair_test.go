package feishu

import (
	"encoding/json"
	im "github.com/larksuite/oapi-sdk-go/v3/service/im/v1"
	"testing"
)

func TestRelayPairing(t *testing.T) {
	r := ingress{binding: binding{App: "cli_a", Bot: "ou_bot", Owner: "ou_me", PairCode: "/panel"}, claim: make(chan obj, 1)}
	emit := func(id, kind, text string, override obj) {
		m := obj{"chat_id": "oc_dm", "chat_type": kind, "message_id": "om_m", "message_type": "text", "content": `{"text":"` + text + `"}`}
		for k, v := range override {
			m[k] = v
		}
		data, _ := json.Marshal(obj{"header": obj{"app_id": "cli_a", "tenant_key": "t"}, "event": obj{"message": m, "sender": obj{"sender_id": obj{"open_id": id}, "sender_type": "user"}}})
		var event im.P2MessageReceiveV1
		if json.Unmarshal(data, &event) != nil || r.message(&Platform{}, &event) != nil {
			t.Fatal("event")
		}
	}
	emit("ou_other", "p2p", "/panel", nil)
	emit("ou_me", "group", "/panel", nil)
	emit("ou_me", "p2p", "/panel", obj{"parent_id": "om_prev"})
	emit("ou_me", "p2p", "run a task", nil)
	if len(r.claim) != 0 {
		t.Fatal("unsafe pairing")
	}
	emit("ou_me", "p2p", "/panel", nil)
	if len(r.claim) != 1 {
		t.Fatal("missing owner")
	}
	result := <-r.claim
	if result["owner"] != "ou_me" || result["chat"] != "oc_dm" || result["tenant"] != "t" {
		t.Fatal("bad binding")
	}
	r.Owner = ""
	r.PairCode = "/pair 0011223344556677"
	emit("ou_other", "p2p", "/panel", nil)
	emit("ou_me", "p2p", r.PairCode, nil)
	if len(r.claim) != 1 || (<-r.claim)["owner"] != "ou_me" {
		t.Fatal("challenge")
	}
}
