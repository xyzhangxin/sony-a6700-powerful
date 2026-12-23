package web

import (
	_ "embed"
	"encoding/base64"
	"strings"
)

//go:embed index.html
var indexHTML string

//go:embed app.css
var appCSS string

//go:embed app.js
var appJS string

//go:embed app_icon_128.png
var appIconPNG []byte

// BundledHTML returns a self-contained single-document HTML page with CSS, JS, and icon inlined
// so WKWebView / Edge --app can load it with zero external requests or temp files.
func BundledHTML() string {
	iconURI := "data:image/png;base64," + base64.StdEncoding.EncodeToString(appIconPNG)
	out := strings.Replace(indexHTML, "/*__INLINE_CSS__*/", appCSS, 1)
	out = strings.ReplaceAll(out, "__APP_ICON_DATA_URI__", iconURI)
	out = strings.Replace(out, "/*__INLINE_JS__*/", appJS, 1)
	return out
}
