package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestDetect(t *testing.T) {
	base := filepath.Join(t.TempDir(), "Armor Paint")
	data := filepath.Join(base, "data")
	plugins := filepath.Join(data, "plugins")
	if err := os.MkdirAll(plugins, 0755); err != nil {
		t.Fatal(err)
	}
	if dataDir(base) != "" {
		t.Fatal("accepted an unrelated folder")
	}
	if err := os.WriteFile(filepath.Join(plugins, "autosave.c"), nil, 0644); err != nil {
		t.Fatal(err)
	}
	for _, in := range []string{base, data, plugins} {
		if got := dataDir(in); got != data {
			t.Fatalf("%s: got %q", in, got)
		}
	}
}
