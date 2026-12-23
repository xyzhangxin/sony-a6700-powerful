//go:build darwin

package main

/*
#cgo CFLAGS: -x objective-c -fobjc-arc
#cgo LDFLAGS: -framework Cocoa -framework WebKit

#include <stdlib.h>

void pb_macos_run_window(const char *title, const char *html, int width, int height);
void pb_macos_eval_js(const char *js);
*/
import "C"

import (
	"encoding/json"
	"fmt"
	"runtime"
	"unsafe"
)

func init() {
	runtime.LockOSThread()
}

var nativeWindow desktopWindow

func runGUI(ui desktopWindow) error {
	nativeWindow = ui
	title := C.CString(ui.title)
	html := C.CString(ui.html)
	defer C.free(unsafe.Pointer(title))
	defer C.free(unsafe.Pointer(html))
	C.pb_macos_run_window(title, html, C.int(ui.width), C.int(ui.height))
	return nil
}

//export goHandleWebMessage
func goHandleWebMessage(rawC *C.char) {
	raw := C.GoString(rawC)
	go func() {
		var msg struct {
			ID     int64           `json:"id"`
			Method string          `json:"method"`
			Params json.RawMessage `json:"params"`
		}
		if err := json.Unmarshal([]byte(raw), &msg); err != nil {
			return
		}
		progress := func(line string) {
			enc, _ := json.Marshal(line)
			evalJS(fmt.Sprintf("window.__pbOnProgress && window.__pbOnProgress(%s);", string(enc)))
		}
		res, err := nativeWindow.dispatch(msg.Method, msg.Params, progress)
		if err != nil {
			errJSON, _ := json.Marshal(err.Error())
			evalJS(fmt.Sprintf("window.__pbOnReply && window.__pbOnReply(%d, false, %s);", msg.ID, string(errJSON)))
			return
		}
		resJSON, _ := json.Marshal(res)
		evalJS(fmt.Sprintf("window.__pbOnReply && window.__pbOnReply(%d, true, %s);", msg.ID, string(resJSON)))
	}()
}

//export goOnAppWillTerminate
func goOnAppWillTerminate() {
	if nativeWindow.shutdown != nil {
		nativeWindow.shutdown()
	}
}

func evalJS(script string) {
	cs := C.CString(script)
	C.pb_macos_eval_js(cs)
	C.free(unsafe.Pointer(cs))
}
