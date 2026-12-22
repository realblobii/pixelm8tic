package main

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"

	"github.com/ncruces/zenity"
)

func main() {
	if len(os.Args) == 3 && os.Args[1] == "--install" {
		if err := install(os.Args[2], func(i int, s string) { fmt.Println(i, s) }); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		return
	}
	title := zenity.Title("Pixelm8tic Setup")
	if !zenity.IsAvailable() {
		msg := "Install Zenity for graphical setup, or run this installer with --install /path/to/ArmorPaint"
		fmt.Fprintln(os.Stderr, msg)
		if runtime.GOOS == "linux" {
			exec.Command("notify-send", "Pixelm8tic Setup", msg).Run()
		}
		os.Exit(1)
	}
	dir := detect()
	for {
		if dir == "" {
			selection, err := zenity.SelectFile(zenity.Directory(), zenity.Title("Choose the ArmorPaint folder"))
			if err != nil {
				return
			}
			dir = selection
		}
		data := dataDir(dir)
		if data == "" {
			zenity.Error("Choose the ArmorPaint folder containing data/plugins and C plugins such as autosave.c.", title)
			dir = ""
			continue
		}
		text := "Install Pixelm8tic here?\n\n" + filepath.Join(data, "Pixelm8tic") + "\n\nClose ArmorPaint first. Setup installs private Python, the plugin and a per-user startup watcher."
		err := zenity.Question(text, title, zenity.Width(420), zenity.OKLabel("Install"), zenity.ExtraButton("Browse…"), zenity.CancelLabel("Cancel"))
		if err == zenity.ErrExtraButton {
			dir = ""
			continue
		}
		if err != nil {
			return
		}
		ctx, cancel := context.WithCancel(context.Background())
		progress, err := zenity.Progress(zenity.Context(ctx), title, zenity.NoCancel(), zenity.AutoClose(), zenity.Width(420))
		if err != nil {
			cancel()
			zenity.Error(err.Error(), title)
			return
		}
		err = install(dir, func(n int, s string) {
			if n < 100 {
				progress.Text(s)
				progress.Value(n)
			}
		})
		cancel()
		progress.Close()
		if err != nil {
			zenity.Error("Installation failed.\n\n"+err.Error(), title, zenity.Width(440))
			return
		}
		zenity.Info("Pixelm8tic installed.\n\nOpen ArmorPaint → Preferences → Plugins and enable pixelm8tic.c.", title, zenity.Width(400))
		return
	}
}
