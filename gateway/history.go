package feishu

import (
	"context"
	"encoding/json"
	"net/url"
	"sort"
	"strconv"
	"strings"

	larkcore "github.com/larksuite/oapi-sdk-go/v3/core"
)

// A deliberately small projection of Feishu's IM API. Never send raw events,
// card actions, device tokens or file keys as model context.
type relayMessage struct {
	MessageID string `json:"message_id"`
	ChatID    string `json:"chat_id"`
	ThreadID  string `json:"thread_id"`
	MsgType   string `json:"msg_type"`
	Created   string `json:"create_time"`
	Deleted   bool   `json:"deleted"`
	Sender    struct {
		ID         string `json:"id"`
		SenderType string `json:"sender_type"`
	} `json:"sender"`
	Body struct {
		Content string `json:"content"`
	} `json:"body"`
}

type relayPage struct {
	Items []relayMessage `json:"items"`
	More  bool           `json:"has_more"`
	Next  string         `json:"page_token"`
}

func (p *Platform) relayRead(ctx context.Context, path string, params url.Values) (relayPage, error) {
	var result struct {
		Code *int      `json:"code"`
		Data relayPage `json:"data"`
	}
	resp, err := p.client.Get(ctx, "/open-apis/im/v1/messages"+path+"?"+params.Encode(), nil, larkcore.AccessTokenTypeTenant)
	if err != nil {
		return relayPage{}, err
	}
	if resp == nil || resp.StatusCode != 200 || json.Unmarshal(resp.RawBody, &result) != nil || result.Code == nil || *result.Code != 0 {
		return relayPage{}, invalid
	}
	return result.Data, nil
}
func (p *Platform) usableMessage(m relayMessage, chat string) bool {
	return msgID.MatchString(m.MessageID) && m.ChatID == chat && !m.Deleted && !p.isMessageRecalled(m.MessageID)
}
func (m relayMessage) readableText() string {
	switch m.MsgType {
	case "text":
		var body struct {
			Text string `json:"text"`
		}
		if json.Unmarshal([]byte(m.Body.Content), &body) == nil {
			return strings.TrimSpace(body.Text)
		}
	case "post":
		return strings.TrimSpace(extractPostPlainText(m.Body.Content))
	case "interactive":
		return strings.TrimSpace(relayCardText(m.Body.Content))
	}
	return ""
}
func (p *Platform) relayQuote(ctx context.Context, b binding, q command) (any, error) {
	if !msgID.MatchString(q.Parent) {
		return nil, invalid
	}
	if q.Kind == "private" && (b.Direct == "" || q.Chat != b.Direct) {
		return nil, invalid
	}
	page, err := p.relayRead(ctx, "/"+q.Parent, url.Values{"card_msg_content_type": {"raw_card_content"}})
	if err != nil {
		return nil, err
	}
	for _, m := range page.Items {
		if m.MessageID != q.Parent || !p.usableMessage(m, q.Chat) {
			continue
		}
		if q.Kind == "private" {
			if !((m.Sender.SenderType == "app" && m.Sender.ID == b.App) || (m.Sender.SenderType == "user" && m.Sender.ID == b.Owner)) {
				return nil, invalid
			}
			if m.MsgType == "image" || m.MsgType == "post" {
				data, err := quotedImages(b, q, m)
				if err != nil || data != nil {
					return data, err
				}
			}
		}
		if text := m.readableText(); text != "" {
			return text, nil
		}
		// A non-image attachment or a group image is a reference, not a
		// grant to fetch bytes from another person's message.
		switch m.MsgType {
		case "image", "audio", "file", "media":
			return "[" + m.MsgType + " attachment]", nil
		}
	}
	return nil, invalid
}

type relayLine struct {
	ID   string `json:"message_id"`
	Text string `json:"text"`
	At   int64  `json:"-"`
}

// Only an explicit [history] in the bound DM can request a history page.
// Groups use Relay's list of recent, authenticated mentions. No group list
// API call is made. Exclude the triggering event and any later messages.
func (p *Platform) relayHistory(ctx context.Context, b binding, q command) (string, error) {
	if b.Direct == "" || q.Chat != b.Direct || b.Owner == "" || !msgID.MatchString(q.Mid) || q.Before <= 0 ||
		q.Thread != "" && !threadID.MatchString(q.Thread) || q.Root != "" && !msgID.MatchString(q.Root) {
		return "", invalid
	}
	params := url.Values{"container_id_type": {"chat"}, "container_id": {q.Chat}, "page_size": {"50"}, "sort_type": {"ByCreateTimeDesc"}, "end_time": {strconv.FormatInt((q.Before+999)/1000, 10)}}
	if q.Thread != "" {
		params.Set("container_id_type", "thread")
		params.Set("container_id", q.Thread)
		params.Del("end_time")
	}
	seen := map[string]bool{q.Mid: true}
	lines := []relayLine{}
	collect := func(item relayMessage) {
		if seen[item.MessageID] || !p.usableMessage(item, q.Chat) || item.Sender.SenderType != "user" || item.Sender.ID != b.Owner {
			return
		}
		if q.Thread != "" && item.ThreadID != q.Thread && item.MessageID != q.Root {
			return
		}
		at, err := strconv.ParseInt(item.Created, 10, 64)
		if err != nil || at <= 0 || at >= q.Before {
			return
		}
		text := item.readableText()
		if text == "" || strings.HasPrefix(text, "/") {
			return
		}
		seen[item.MessageID] = true
		lines = append(lines, relayLine{item.MessageID, text, at})
	}
	for n := 0; n < 8 && len(lines) < 12; n++ {
		page, err := p.relayRead(ctx, "", params)
		if err != nil {
			return "", err
		}
		for _, item := range page.Items {
			collect(item)
		}
		if !page.More || page.Next == "" || params.Get("page_token") == page.Next {
			break
		}
		params.Set("page_token", page.Next)
	}
	if q.Root != "" && !seen[q.Root] {
		page, err := p.relayRead(ctx, "/"+q.Root, url.Values{})
		if err == nil {
			for _, m := range page.Items {
				if m.MessageID == q.Root {
					collect(m)
				}
			}
		}
	}
	return compactRelayHistory(lines, q.Root), nil
}

// Prefer exact recent messages. Use bounded excerpts for older context,
// preserving the beginning and tail without using a second model.
func compactRelayHistory(lines []relayLine, root string) string {
	sort.SliceStable(lines, func(i, j int) bool { return lines[i].At > lines[j].At })
	if len(lines) > 12 {
		for _, v := range lines[12:] {
			if v.ID == root {
				lines[11] = v
				break
			}
		}
		lines = lines[:12]
	}
	left := 6000
	for i := range lines {
		budget := min(left-100*(len(lines)-1-i), 4000)
		if i >= 6 && lines[i].ID != root {
			budget = min(budget, 320)
		}
		r := []rune(lines[i].Text)
		if len(r) > budget {
			r = append(append(r[:budget*2/3:budget*2/3], '…'), r[len(r)-(budget-budget*2/3-1):]...)
		}
		lines[i].Text = string(r)
		left -= len(r) + 1
	}
	var s strings.Builder
	enc := json.NewEncoder(&s)
	for i := len(lines) - 1; i >= 0; i-- {
		_ = enc.Encode(lines[i])
	}
	return s.String()
}
