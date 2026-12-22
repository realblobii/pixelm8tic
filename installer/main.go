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
	if len(os.Args) == 3 && os.Args[1] == "--prepare-system" {
		if err := prepareSystem(os.Args[2]); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		return
	}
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
	dir := autoDetect()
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
			zenity.Error("Choose the latest upstream ArmorPaint folder containing data/plugins and C plugins such as autosave.c.", title)
			dir = ""
			continue
		}
		if e := compatible(data); e != nil {
			zenity.Error(e.Error(), title)
			dir = ""
			continue
		}
		text := "Is this the correct ArmorPaint folder?\n\n" + filepath.Dir(data) + "\n\nWe recommend the latest upstream ArmorPaint. Close ArmorPaint before installing."
		if protected(data) {
			text += "\n\nYes opens the administrator prompt for the protected plugin files."
		}
		text += "\nSetup installs private Python and a per-user startup watcher."
		err := zenity.Question(text, title, zenity.Width(420), zenity.OKLabel("Yes"), zenity.ExtraButton("No, browse…"), zenity.CancelLabel("Cancel"))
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
