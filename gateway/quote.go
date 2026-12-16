package feishu

import (
	"encoding/json"
	"strings"
)

// Only an explicit quote in the pinned DM can promote a message resource to
// model input. Keep automatic history and group context text-only.
func quotedImages(b binding, q command, item relayMessage) (obj, error) {
	if q.Kind != "private" || b.Direct == "" || b.Direct != q.Chat || item.ChatID != q.Chat ||
		q.Parent != item.MessageID || item.Deleted || !msgID.MatchString(q.Parent) {
		return nil, invalid
	}
	if !(item.Sender.SenderType == "app" && item.Sender.ID == b.App ||
		item.Sender.SenderType == "user" && item.Sender.ID == b.Owner) {
		return nil, invalid
	}
	var keys []string
	text := ""
	switch item.MsgType {
	case "image":
		var v struct {
			Image string `json:"image_key"`
		}
		if err := json.Unmarshal([]byte(item.Body.Content), &v); err != nil {
			return nil, invalid
		}
		keys = append(keys, v.Image)
	case "post":
		var v struct {
			postBody
			Zh *postBody `json:"zh_cn"`
			En *postBody `json:"en_us"`
		}
		if err := json.Unmarshal([]byte(item.Body.Content), &v); err != nil {
			return nil, invalid
		}
		post := v.postBody
		if v.Zh != nil {
			post = *v.Zh
		} else if v.En != nil {
			post = *v.En
		}
		for _, row := range post.Content {
			for _, el := range row {
				if el.Tag == "img" {
					keys = append(keys, el.Image)
				}
			}
		}
		if len(keys) == 0 {
			return nil, nil
		}
		text = extractPostPlainText(item.Body.Content)
	default:
		return nil, nil
	}
	if len(keys) > 6 {
		return nil, invalid
	}
	for _, key := range keys {
		if !strings.HasPrefix(key, "img_") || !resourceID.MatchString(key) {
			return nil, invalid
		}
	}
	return obj{"mid": item.MessageID, "images": keys, "text": text}, nil
}

// Feishu returns responsive rows under property.columns. The upstream text
// reader walks property.elements. Normalize the containers without treating
// a native table's column definitions or callback values as visible text.
func relayCardText(raw string) string {
	var wrapper struct {
		JSON string `json:"json_card"`
	}
	if json.Unmarshal([]byte(raw), &wrapper) == nil && wrapper.JSON != "" {
		raw = wrapper.JSON
	}
	var doc obj
	if json.Unmarshal([]byte(raw), &doc) != nil {
		return ""
	}
	var visit func(obj)
	visit = func(n obj) {
		prop, ok := n["property"].(obj)
		if !ok {
			prop = n
		}
		if n["tag"] == "column_set" && prop["columns"] != nil {
			prop["elements"] = prop["columns"]
		}
		if children, ok := prop["elements"].([]any); ok {
			for _, v := range children {
				if child, ok := v.(obj); ok {
					visit(child)
				}
			}
		}
	}
	if body, ok := doc["body"].(obj); ok {
		visit(body)
	}
	data, err := json.Marshal(doc)
	if err != nil {
		return ""
	}
	return extractInteractiveCardText(string(data))
}
