//go:build pba_debug

package web

import (
	_ "embed"
	"encoding/json"
	"strings"
)

//go:embed preview.html
var previewShell string

//go:embed preview.js
var previewJS string

// PreviewHTML supplies the production UI with an in-memory transport. Each
// reset creates a fresh document, discarding all old callbacks and timers.
func PreviewHTML() string {
	const marker = "/*__PREVIEW_SETUP__*/"
	const setup = `
  const mock = parent.makeSession(window);
  rpc = mock.request;
  startProgressPoll = () => {};
  mock.mount({renderReview, renderDone, runInspect, runExecute, loadMeta});
 `
	page := BundledHTML()
	if strings.Count(page, marker) != 1 {
		panic("missing preview setup point")
	}
	raw, err := json.Marshal(strings.Replace(page, marker, setup, 1))
	if err != nil {
		panic(err)
	}
	return strings.NewReplacer("/*__PREVIEW_JS__*/", previewJS, "/*__DOCUMENT__*/", string(raw)).Replace(previewShell)
}
