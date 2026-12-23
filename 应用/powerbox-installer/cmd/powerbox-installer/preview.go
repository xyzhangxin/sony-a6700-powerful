//go:build pba_debug

package main

import (
	"flag"
	"fmt"
	"os"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/web"
)

func main() {
	export := flag.Bool("print-html", false, "Write standalone preview to stdout")
	flag.Parse()
	html := web.PreviewHTML()
	if *export {
		fmt.Print(html)
		return
	}
	if err := runGUI(desktopWindow{title: "PowerBox 助手 · 开发调试", html: html, width: 1000, height: 798}); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
