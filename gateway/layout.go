package feishu

import (
	"encoding/json"
	"fmt"
	"math"
	"regexp"
	"strings"
	"unicode/utf8"
)

// Keep native table semantics on small screens and on quote readback.
// Use upstream parsing, width measurement, sanitization and native widgets.
func relayTable(t cardTable) obj {
	cols := cardTableColumns(t)
	widths := cardTableColumnWidths(cols)
	if len(cols) <= 8 {
		scores := make([]float64, len(cols))
		var sum float64
		for i, c := range cols {
			scores[i] = math.Sqrt(max(1.0, c.mean))
			sum += scores[i]
		}
		used := 0
		for i, score := range scores {
			n := int(math.Round(100 * (.3/float64(len(cols)) + .7*score/sum)))
			if i == len(cols)-1 {
				n = 100 - used
			}
			widths[i] = fmt.Sprintf("%d%%", n)
			used += n
		}
	}
	out := buildNativeCardTable(t, widths)
	out["row_max_height"] = "999px"
	return out
}

var headingLine = regexp.MustCompile(`^#{1,6}[ \t]+(.+)$`)

func sectionTitle(s string) string {
	if match := headingLine.FindStringSubmatch(s); match != nil {
		label := strings.TrimSpace(match[1])
		if label != "" && !strings.Contains(label, "**") {
			return "**" + label + "**"
		}
		return label
	}
	if len(s) > 4 && strings.HasPrefix(s, "**") && strings.HasSuffix(s, "**") && strings.Count(s, "**") == 2 && utf8.RuneCountInString(s) <= 60 {
		return s
	}
	return ""
}

func relaySections(text string) []obj {
	var result []obj
	var lines []string
	heading := ""
	flush := func() {
		var elements []obj
		if heading != "" {
			elements = append(elements, obj{"tag": "markdown", "content": heading})
		}
		body := strings.Trim(strings.Join(lines, "\n"), "\n")
		if strings.TrimSpace(body) != "" {
			elements = append(elements, obj{"tag": "markdown", "content": body})
		}
		if len(elements) > 1 {
			result = append(result, obj{"tag": "column_set", "flex_mode": "none", "columns": []obj{{"tag": "column", "width": "weighted", "weight": 1, "vertical_spacing": "4px", "elements": elements}}})
		} else {
			result = append(result, elements...)
		}
		lines = nil
	}
	fence := ""
	for _, s := range strings.Split(text, "\n") {
		trim := strings.TrimSpace(s)
		if fence != "" {
			if strings.HasPrefix(trim, fence) && strings.Trim(trim, fence[:1]) == "" {
				fence = ""
			}
		} else if strings.HasPrefix(trim, "~~~") || strings.HasPrefix(trim, "```") {
			fence = trim[:len(trim)-len(strings.TrimLeft(trim, trim[:1]))]
		} else if h := sectionTitle(s); h != "" {
			flush()
			heading = h
			continue
		}
		lines = append(lines, s)
	}
	flush()
	return result
}

func relayLayout(source, fallback string) string {
	content := prepareCardMarkdown(sanitizeMarkdownURLs(preprocessFeishuMarkdown(source)))
	var elements []obj
	start := 0
	matches := findMarkdownTablesOutsideCodeBlocks(content)
	if len(matches) > maxCardTables {
		return fallback
	}
	for _, m := range matches {
		t, ok := parseCardTable(m.raw)
		if !ok || len(t.header) > 50 || len(t.rows) == 0 {
			return fallback
		}
		elements = append(elements, relaySections(content[start:m.start])...)
		elements = append(elements, relayTable(t))
		start = m.end
	}
	elements = append(elements, relaySections(content[start:])...)
	if len(elements) == 0 || len(elements) > 60 {
		return fallback
	}
	raw, err := json.Marshal(obj{"schema": "2.0", "config": obj{"width_mode": "fill"}, "body": obj{"vertical_spacing": "12px", "padding": "12px 16px 16px 16px", "elements": elements}})
	if err != nil || len(raw) > maxRichCardJSONBytes || strings.Count(string(raw), `"tag":`) > 180 {
		return fallback
	}
	return string(raw)
}
