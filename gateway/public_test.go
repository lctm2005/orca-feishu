package feishu

import (
	"context"
	"encoding/json"
	"fmt"
	lark "github.com/larksuite/oapi-sdk-go/v3"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestRelayPublicHistory(t *testing.T) {
	requests := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/open-apis/auth/v3/tenant_access_token/internal" {
			fmt.Fprint(w, `{"code":0,"tenant_access_token":"fixture","expire":7200}`)
			return
		}
		requests++
		if r.URL.Path != "/open-apis/im/v1/messages" || r.URL.Query().Get("container_id") != "oc_dm" || r.URL.Query().Get("container_id_type") != "chat" {
			t.Error("unsafe destination")
			w.WriteHeader(400)
			return
		}
		msg := func(id, chat, user, at, text string) obj {
			content, _ := json.Marshal(obj{"text": text})
			return obj{"message_id": id, "chat_id": chat, "msg_type": "text", "sender": obj{"sender_type": "user", "id": user}, "create_time": at, "body": obj{"content": string(content)}}
		}
		var rows []obj
		first := r.URL.Query().Get("page_token") == ""
		if first {
			rows = []obj{msg("om_a", "oc_dm", "ou_owner", "99", "ok"), msg("om_b", "oc_dm", "ou_other", "98", "foreign"), msg("om_c", "oc_other", "ou_owner", "97", "wrong chat"), msg("om_d", "oc_dm", "ou_owner", "103", "future"), msg("om_e", "oc_dm", "ou_owner", "76", "/panel"), msg("om_trigger", "oc_dm", "ou_owner", "75", "trigger")}
		} else {
			rows = []obj{msg("om_f", "oc_dm", "ou_owner", "65", "earlier"), msg("om_a", "oc_dm", "ou_owner", "99", "duplicate")}
		}
		json.NewEncoder(w).Encode(obj{"code": 0, "data": obj{"items": rows, "has_more": first, "page_token": "second"}})
	}))
	defer srv.Close()
	p := &Platform{client: lark.NewClient("cli_test_history", "fake", lark.WithOpenBaseUrl(srv.URL))}
	b := binding{Direct: "oc_dm", Owner: "ou_owner"}
	cmd := command{Mid: "om_trigger", Before: 100, Chat: "oc_outside"}
	if _, err := p.relayHistory(context.Background(), b, cmd); err == nil || requests != 0 {
		t.Fatal("non-DM history allowed")
	}
	cmd.Chat = b.Direct
	value, err := p.relayHistory(context.Background(), b, cmd)
	if err != nil || requests != 2 || value != "{\"message_id\":\"om_f\",\"text\":\"earlier\"}\n{\"message_id\":\"om_a\",\"text\":\"ok\"}\n" {
		t.Fatal(value, err, requests)
	}
}

func TestRelayHistoryBounded(t *testing.T) {
	var lines []relayLine
	for i := 1; i <= 20; i++ {
		lines = append(lines, relayLine{fmt.Sprintf("om_%d", i), strings.Repeat("中", 6100) + "end", int64(i)})
	}
	raw := compactRelayHistory(lines, "om_1")
	if strings.Count(raw, "message_id") != 12 || !strings.Contains(raw, `"om_1"`) || !strings.Contains(raw, `"om_20"`) {
		t.Fatal("history bound or root lost")
	}
	total := 0
	for _, s := range strings.Split(strings.TrimSpace(raw), "\n") {
		var line relayLine
		if json.Unmarshal([]byte(s), &line) != nil || !strings.HasSuffix(line.Text, "end") {
			t.Fatal("bad excerpt")
		}
		total += len([]rune(line.Text))
	}
	if total > 6000 {
		t.Fatal(total)
	}
}
func TestRelayPublicLayout(t *testing.T) {
	s := "## 章节标题\n\n说明\n\n| 项 | 详细说明 |\n| --- | --- |\n| A | 很长很长的文字内容 |\n\n```md\n# 原文\n| a | b |\n|---|---|\n|1|2|\n```"
	raw := relayLayout(s, "fallback")
	var card struct{ Body struct{ Elements []obj } }
	if json.Unmarshal([]byte(raw), &card) != nil || len(card.Body.Elements) != 3 || card.Body.Elements[0]["tag"] != "column_set" || card.Body.Elements[1]["tag"] != "table" || !strings.Contains(raw, "# 原文") {
		t.Fatal(raw)
	}
	tb := card.Body.Elements[1]
	cols := tb["columns"].([]any)
	if cols[0].(obj)["width"] == cols[1].(obj)["width"] || tb["row_height"] != "auto" {
		t.Fatal(tb)
	}
	if relayLayout(strings.Repeat("# section\n\ntext\n", 65), "fallback") != "fallback" {
		t.Fatal("no fallback")
	}
}
func TestRelayQuoteColumns(t *testing.T) {
	raw := `{"body":{"property":{"elements":[{"tag":"column_set","property":{"columns":[{"tag":"column","property":{"elements":[{"tag":"plain_text","property":{"content":"visible"}}]}}]}},{"tag":"table","property":{"columns":[{"name":"c0","displayName":"Title"}],"rows":[{"c0":{"data":{"tag":"plain_text","property":{"content":"cell"}}}}]}}]}}}`
	wire, _ := json.Marshal(obj{"json_card": raw})
	s := relayCardText(string(wire))
	if !strings.Contains(s, "visible") || !strings.Contains(s, "| Title |") || !strings.Contains(s, "| cell |") {
		t.Fatal(s)
	}
}

func TestRelayMessageBoundMediaReceipt(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if strings.Contains(r.URL.Path, "tenant_access_token") {
			fmt.Fprint(w, `{"code":0,"tenant_access_token":"fixture","expire":7200}`)
			return
		}
		if r.Method != "POST" || r.URL.Path != "/open-apis/im/v1/messages" {
			t.Error("unexpected request")
			w.WriteHeader(400)
			return
		}
		fmt.Fprint(w, `{"code":0,"data":{"message_id":"om_sent","body":{"content":"{\"file_key\":\"file_in_message\"}"}}}`)
	}))
	defer srv.Close()
	p := &Platform{client: lark.NewClient("cli_file_fixture", "fixture", lark.WithOpenBaseUrl(srv.URL))}
	result := obj{}
	err := p.relayMedia(context.Background(), replyContext{chatID: "oc_test"}, "file", `{"file_key":"file_upload"}`, result)
	if err != nil || result["resource"] != "file_in_message" || result["upload_key"] != "file_upload" || result["mid"] != "om_sent" {
		t.Fatal(result, err)
	}
}
