package feishu

import "regexp"
import app "github.com/larksuite/oapi-sdk-go/v3/service/application/v6"

var navKey = regexp.MustCompile(`^orca_(go|up)_[0-9a-f]{20}$`)
var needsKey = regexp.MustCompile(`^orca_need_[1-9][0-9]{0,11}$`)

// Feishu supplies no chat or message id. Use only a previously pinned DM.
func (r *ingress) menu(ev *app.P2BotMenuV6) error {
	if r.claim != nil || r.SenderOnly || !chatID.MatchString(r.Direct) || ev == nil || ev.EventV2Base == nil || ev.EventV2Base.Header == nil || ev.Event == nil {
		return nil
	}
	h, x := ev.EventV2Base.Header, ev.Event
	if h.EventType != "application.bot.menu_v6" || h.EventID == "" || h.AppID == "" || h.AppID != r.App || h.TenantKey == "" || h.TenantKey != r.Tenant || x.EventKey == nil || x.Operator == nil || x.Operator.OperatorId == nil || x.Operator.OperatorId.OpenId == nil || r.Owner == "" || *x.Operator.OperatorId.OpenId != r.Owner {
		return nil
	}
	switch *x.EventKey {
	case "orca_panel", "orca_status", "orca_queue", "orca_needs", "orca_active", "orca_plans", "orca_ideas", "orca_help":
	default:
		if !needsKey.MatchString(*x.EventKey) && !navKey.MatchString(*x.EventKey) {
			return nil
		}
	}
	return r.persist(obj{"type": "menu", "id": h.EventID, "app": r.App, "tenant": r.Tenant, "owner": r.Owner, "chat": r.Direct, "key": *x.EventKey, "at": h.CreateTime})
}
