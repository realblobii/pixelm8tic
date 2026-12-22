package main

import (
	"bytes"
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"github.com/ncruces/zenity"
)

func findArgs() []string {
	return []string{"/", "(", "-path", "/proc", "-o", "-path", "/sys", "-o", "-path", "/dev",
		"-o", "-path", "/run", "-o", "-path", "/tmp", "-o", "-path", "/var/tmp",
		"-o", "-path", "/var/lib/docker", "-o", "-path", "/var/lib/containers",
		"-o", "-name", ".git", "-o", "-name", ".cache", "-o", "-name", "Trash", "-o", "-name", ".Trash-*",
		")", "-prune", "-o", "(", "-iname", "ArmorPaint", "-o", "-ipath", "*/armorpaint/data/plugins/autosave.c", ")", "-type", "f", "-print0"}
}

type finder func(context.Context, string, ...string) ([]byte, error)

func search(ctx context.Context, run finder) []string {
	// Ignore inaccessible subtrees. find returns partial results on permission errors.
	dirs := []string{"/usr/lib/armorpaint", "/usr/share/armorpaint", "/usr/local/lib/armorpaint", "/usr/local/share/armorpaint"}
	args := append(dirs, "-maxdepth", "3", "-path", "*/data/plugins/autosave.c", "-type", "f", "-print0")
	out, _ := run(ctx, "/usr/bin/find", args...)
	for _, candidate := range bytes.Split(out, []byte{0}) {
		if len(candidate) == 0 {
			continue
		}
		dir := filepath.Dir(string(candidate))
		if data := dataDir(dir); data != "" && systemPath(data) {
			return []string{filepath.Dir(data)}
		}
	}
	if ctx.Err() != nil {
		return nil
	}
	out, _ = run(ctx, "/usr/bin/find", findArgs()...)
	var found []string
	seen := map[string]bool{}
	for _, item := range bytes.Split(out, []byte{0}) {
		path := string(item)
		if !filepath.IsAbs(path) || strings.ContainsAny(path, "\r\n") {
			continue
		}
		fi, e := os.Stat(path)
		if e != nil || !fi.Mode().IsRegular() || (!strings.EqualFold(filepath.Base(path), "autosave.c") && fi.Mode()&0111 == 0) {
			continue
		}
		dir := filepath.Dir(path)
		if data := dataDir(dir); data != "" && !seen[data] {
			seen[data] = true
			found = append(found, filepath.Dir(data))
		}
	}
	return found
}

func autoDetect() string {
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	dialog, err := zenity.Progress(zenity.Context(ctx), zenity.Title("Pixelm8tic Setup"), zenity.Pulsate(), zenity.Width(440), zenity.CancelLabel("Browse…"))
	if err == nil {
		dialog.Text("Searching for ArmorPaint…")
		go func() {
			select {
			case <-dialog.Done():
				cancel()
			case <-ctx.Done():
			}
		}()
	}
	matches := search(ctx, func(ctx context.Context, name string, args ...string) ([]byte, error) {
		cmd := exec.CommandContext(ctx, name, args...)
		cmd.WaitDelay = 2 * time.Second
		return cmd.Output()
	})
	interrupted := ctx.Err() != nil
	cancel()
	if err == nil {
		dialog.Close()
	}
	if interrupted {
		return ""
	}
	// Prefer a package installation over build artifacts and test copies.
	for _, base := range []string{"/usr/lib/armorpaint", "/usr/share/armorpaint", "/usr/local/lib/armorpaint", "/usr/local/share/armorpaint"} {
		for _, match := range matches {
			if strings.EqualFold(base, match) {
				return match
			}
		}
	}
	preferred := detect()
	for _, dir := range matches {
		if dir == preferred {
			return dir
		}
	}
	if len(matches) > 1 {
		choice, e := zenity.List("Choose an ArmorPaint installation", matches, zenity.Title("Pixelm8tic Setup"), zenity.Width(620), zenity.Height(320), zenity.CancelLabel("Browse…"))
		if e != nil {
			return ""
		}
		return choice
	}
	if len(matches) == 1 {
		return matches[0]
	}
	return preferred
}
