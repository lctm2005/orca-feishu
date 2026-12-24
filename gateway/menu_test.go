package feishu

import (
	"encoding/json"
	app "github.com/larksuite/oapi-sdk-go/v3/service/application/v6"
	"strings"
	"testing"
)

func TestRelayFloatingMenu(t *testing.T) {
	var items []obj
	r := ingress{binding: binding{Owner: "ou_me", App: "cli_lab", Tenant: "corp", Direct: "oc_dm"}, persist: func(e obj) error { items = append(items, e); return nil }}
	raw := `{"schema":"2.0","header":{"event_type":"application.bot.menu_v6","event_id":"evt","app_id":"cli_lab","tenant_key":"corp"},"event":{"operator":{"operator_id":{"open_id":"ou_me"}},"event_key":"orca_panel"}}`
	send := func(s string) {
		var ev app.P2BotMenuV6
		if err := json.Unmarshal([]byte(s), &ev); err != nil {
			t.Fatal(err)
		}
		if err := r.menu(&ev); err != nil {
			t.Fatal(err)
		}
	}
	for _, part := range []string{"application.bot.menu_v6", "cli_lab", "corp", "ou_me", "operator_id", "orca_panel", "event_id"} {
		send(strings.Replace(raw, part, "invalid", 1))
	}
	r.Direct = ""
	send(raw)
	r.Direct = "oc_dm"
	r.claim = make(chan obj)
	send(raw)
	r.claim = nil
	if len(items) != 0 {
		t.Fatal("unexpected accepted event")
	}
	send(raw)
	if len(items) != 1 || items[0]["chat"] != "oc_dm" || items[0]["key"] != "orca_panel" || items[0]["text"] != nil || items[0]["id"] != "evt" {
		t.Fatal(items)
	}

	for _, k := range []string{"orca_need_42", "orca_need_0", "orca_need_-1", "orca_need_1 /stop", "orca_need_12x", "orca_need_1234567890123"} {
		send(strings.Replace(raw, "orca_panel", k, 1))
	}
	if len(items) != 2 || items[1]["key"] != "orca_need_42" {
		t.Fatal("unexpected needs menu routing")
	}

	for _, k := range []string{"orca_go_1234567890abcdef1234", "orca_up_1234567890abcdef1234", "orca_go_1", "orca_go_1234567890abcdef1234x", "orca_go_abc /stop"} {
		send(strings.Replace(strings.Replace(raw, "orca_panel", k, 1), `"header":{`, `"header":{"create_time":"1770000000000",`, 1))
	}
	if len(items) != 4 || items[2]["at"] != "1770000000000" || items[3]["text"] != nil {
		t.Fatal("navigation ingress")
	}
}
