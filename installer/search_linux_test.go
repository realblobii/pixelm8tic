package main

import (
	"bytes"
	"context"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestSystemSearch(t *testing.T) {
	root := filepath.Join(t.TempDir(), "My Apps", "ArmorPaint")
	plugins := filepath.Join(root, "data", "plugins")
	if err := os.MkdirAll(plugins, 0755); err != nil {
		t.Fatal(err)
	}
	exe := filepath.Join(root, "ArmorPaint")
	for _, f := range []string{exe, filepath.Join(plugins, "autosave.c")} {
		if err := os.WriteFile(f, nil, 0755); err != nil {
			t.Fatal(err)
		}
	}

	run := func(_ context.Context, name string, args ...string) ([]byte, error) {
		if name == "/usr/bin/find" && args[0] == "/usr/lib/armorpaint" {
			return nil, nil
		}
		if name != "/usr/bin/find" || !reflect.DeepEqual(args, findArgs()) {
			t.Fatal("search must run directly without elevation")
		}
		return []byte("/missing/ArmorPaint\x00" + exe + "\x00" + exe + "\x00"), errors.New("inaccessible subtree")
	}
	got := search(context.Background(), run)
	if len(got) != 1 || got[0] != root {
		t.Fatalf("bad result: %v", got)
	}
}
func TestSystemPaths(t *testing.T) {
	for _, path := range []string{"/usr/lib/armorpaint/data", "/usr/share/ArmorPaint/data", "/usr/local/lib/armorpaint/data"} {
		if !systemPath(path) {
			t.Fatal(path)
		}
	}
	for _, path := range []string{"/usr/lib/other/data", "/tmp/usr/lib/armorpaint/data", "/usr/lib/../share/armorpaint/data", "/home/foo/ArmorPaint/data", "/usr/lib/armorpaint/data/plugins"} {
		if systemPath(path) {
			t.Fatal(path)
		}
	}
	if prepareSystem("/tmp/data") == nil {
		t.Fatal("invalid target accepted")
	}
}
func TestLegacyAPI(t *testing.T) {
	dir := t.TempDir()
	os.Mkdir(filepath.Join(dir, "plugins"), 0755)
	os.WriteFile(filepath.Join(dir, "plugins", "autosave.c"), []byte("ui_handle_create();"), 0644)
	if compatible(dir) == nil {
		t.Fatal("old UI API accepted")
	}
}

func TestPublishInSandbox(t *testing.T) {
	data := t.TempDir()
	plugins := filepath.Join(data, "plugins")
	if e := os.Mkdir(plugins, 0755); e != nil {
		t.Fatal(e)
	}
	for i := 0; i < 2; i++ {
		if e := publishLoader(data, os.Getuid()); e != nil {
			t.Fatal(e)
		}
	}
	root := filepath.Join(data, "Pixelm8tic")
	info, e := os.Stat(root)
	if e != nil || info.Mode().Perm() != 0700 {
		t.Fatal("worker directory must be private")
	}
	b, e := os.ReadFile(filepath.Join(plugins, "pixelm8tic.c"))
	if e != nil || !bytes.Contains(b, []byte(filepath.Join(root, "jobs", "wake"))) || bytes.Contains(b, []byte("@READY@")) {
		t.Fatal("incorrect loader")
	}
	if e := os.Remove(root); e != nil {
		t.Fatal(e)
	}
	if e := os.Symlink(plugins, root); e != nil {
		t.Fatal(e)
	}
	if publishLoader(data, os.Getuid()) == nil {
		t.Fatal("accepted a symlink")
	}
}
