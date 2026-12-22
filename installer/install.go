package main

import (
	"archive/tar"
	"archive/zip"
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	"embed"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	p "path/filepath"
	"runtime"
	"strings"
	"time"
)

//go:embed payload/* register.py
var assets embed.FS

const windows = runtime.GOOS == "windows"

func file(f string) bool { s, e := os.Stat(f); return e == nil && s.Mode().IsRegular() }
func dataDir(dir string) string {
	dir = strings.Trim(strings.TrimSpace(dir), "\"")
	if dir == "" {
		return ""
	}
	if file(dir) {
		dir = p.Dir(dir)
	}
	dir, _ = p.Abs(dir)
	for _, d := range []string{p.Join(dir, "data"), dir, p.Dir(dir), p.Join(dir, "Contents", "Resources", "data"), p.Join(dir, "Contents", "MacOS", "data")} {
		if strings.EqualFold(p.Base(d), "data") && (file(p.Join(d, "plugins", "hello_world.c")) || file(p.Join(d, "plugins", "autosave.c")) || file(p.Join(d, "plugins", "pixelm8tic.c"))) {
			return d
		}
	}
	return ""
}
func detect() string {
	home, _ := os.UserHomeDir()
	exe, _ := os.Executable()
	dirs := []string{"/usr/lib/armorpaint", p.Dir(exe), ".", p.Join(home, "pixelm8tic", "ArmorPaint"), "/opt/ArmorPaint", "/Applications/ArmorPaint.app", "/usr/share/armorpaint"}
	for _, base := range []string{home, p.Join(home, "Downloads"), p.Join(home, "Desktop"), p.Join(home, "Applications"), p.Join(home, ".local", "share"), os.Getenv("ProgramFiles"), os.Getenv("LOCALAPPDATA"), os.Getenv("ProgramFiles(x86)")} {
		if base == "" {
			continue
		}
		for _, pat := range []string{"*rmor*aint*", "Programs/ArmorPaint*", "Steam/steamapps/common/ArmorPaint*", ".local/share/Steam/steamapps/common/ArmorPaint*"} {
			matches, _ := p.Glob(p.Join(base, pat))
			dirs = append(dirs, matches...)
		}
	}
	for _, d := range dirs {
		if found := dataDir(d); found != "" {
			return p.Dir(found)
		}
	}
	return ""
}
func command(name string, args ...string) *exec.Cmd {
	c := exec.Command(name, args...)
	hide(c)
	return c
}

var client = http.Client{Timeout: 3 * time.Minute}

func fetch(url string, limit int64) ([]byte, error) {
	r, e := client.Get(url)
	if e != nil {
		return nil, e
	}
	defer r.Body.Close()
	if r.StatusCode != 200 {
		return nil, fmt.Errorf("Download failed (%s) from %s", r.Status, url)
	}
	return io.ReadAll(io.LimitReader(r.Body, limit))
}
func uvBinary(dest string) error {
	arch := map[string]string{"amd64": "x86_64", "arm64": "aarch64"}[runtime.GOARCH]
	name := "uv-" + arch + "-" + map[string]string{"linux": "unknown-linux-gnu.tar.gz", "windows": "pc-windows-msvc.zip", "darwin": "apple-darwin.tar.gz"}[runtime.GOOS]
	meta, e := fetch("https://api.github.com/repos/astral-sh/uv/releases/latest", 4<<20)
	if e != nil {
		return e
	}
	var release struct {
		Tag    string `json:"tag_name"`
		Assets []struct{ Name, Digest string }
	}
	if e = json.Unmarshal(meta, &release); e != nil {
		return e
	}
	digest := ""
	for _, a := range release.Assets {
		if a.Name == name {
			digest = a.Digest
		}
	}
	if digest == "" {
		return fmt.Errorf("Missing uv release checksum for %s", name)
	}
	raw, e := fetch("https://github.com/astral-sh/uv/releases/download/"+release.Tag+"/"+name, 100<<20)
	if e != nil {
		return e
	}
	if fmt.Sprintf("sha256:%x", sha256.Sum256(raw)) != digest {
		return fmt.Errorf("uv download checksum mismatch")
	}
	save := func(r io.Reader) error {
		b, e := io.ReadAll(io.LimitReader(r, 200<<20))
		if e != nil {
			return e
		}
		return os.WriteFile(dest, b, 0700)
	}
	if windows {
		z, e := zip.NewReader(bytes.NewReader(raw), int64(len(raw)))
		if e != nil {
			return e
		}
		for _, f := range z.File {
			if p.Base(f.Name) == "uv.exe" {
				r, e := f.Open()
				if e != nil {
					return e
				}
				defer r.Close()
				return save(r)
			}
		}
	} else {
		gz, e := gzip.NewReader(bytes.NewReader(raw))
		if e != nil {
			return e
		}
		defer gz.Close()
		t := tar.NewReader(gz)
		for {
			h, e := t.Next()
			if e == io.EOF {
				break
			}
			if e != nil {
				return e
			}
			if p.Base(h.Name) == "uv" && h.Typeflag == tar.TypeReg {
				return save(t)
			}
		}
	}
	return fmt.Errorf("Missing uv executable")
}
func install(dir string, progress func(int, string)) error {
	data := dataDir(dir)
	if data == "" {
		return fmt.Errorf("Choose an ArmorPaint folder containing data/plugins and C plugins such as autosave.c.")
	}
	if err := compatible(data); err != nil {
		return err
	}
	system := protected(data)
	if system {
		progress(4, "Requesting permission to install in "+data)
		if err := authorize(data); err != nil {
			return err
		}
	}
	root := p.Join(data, "Pixelm8tic")
	if strings.ContainsAny(root, "\r\n\"") || len(root) > 750 {
		return fmt.Errorf("Choose a shorter path without quotes or line breaks")
	}
	if _, e := os.Lstat(root); e == nil && !file(p.Join(root, ".pixelm8tic")) {
		return fmt.Errorf("An unrelated Pixelm8tic folder already exists. Choose another installation.")
	}
	if e := os.MkdirAll(root, 0755); e != nil {
		return fmt.Errorf("Cannot write to ArmorPaint. Choose a writable copy. %w", e)
	}
	if e := os.WriteFile(p.Join(root, ".pixelm8tic"), []byte("Pixelm8tic installer"), 0644); e != nil {
		return e
	}
	tmp, e := os.MkdirTemp("", "pixelm8tic-")
	if e != nil {
		return e
	}
	defer os.RemoveAll(tmp)
	py := p.Join(root, "py")
	if e = os.MkdirAll(py, 0755); e != nil {
		return e
	}
	uv := p.Join(tmp, "uv")
	python := p.Join(py, "venv", "bin", "python")
	if windows {
		uv += ".exe"
		python = p.Join(py, "venv", "Scripts", "python.exe")
	}
	progress(12, "Downloading and verifying uv")
	if e = uvBinary(uv); e != nil {
		return e
	}
	run := func(exe string, args ...string) (string, error) {
		c := command(exe, args...)
		c.Dir = root
		c.Env = append(os.Environ(), "UV_PYTHON_INSTALL_DIR="+p.Join(py, "runtime"), "UV_PYTHON_BIN_DIR="+p.Join(py, "bin"), "UV_CACHE_DIR="+p.Join(tmp, "cache"), "UV_NO_CONFIG=1", "PYTHONUTF8=1", "UV_LINK_MODE=copy")
		b, e := c.CombinedOutput()
		s := strings.TrimSpace(string(b))
		if e != nil {
			if len(s) > 1000 {
				s = s[len(s)-1000:]
			}
			return "", fmt.Errorf("%v %s", e, s)
		}
		return s, nil
	}
	progress(30, "Installing the latest stable Python 3")
	if _, e = run(uv, "python", "install", "3", "--upgrade", "--no-bin", "--no-registry"); e != nil {
		return e
	}
	if _, e = run(uv, "venv", "--managed-python", "--python", "3", "--allow-existing", p.Join(py, "venv")); e != nil {
		return e
	}
	progress(53, "Installing NumPy, Pillow and SciPy")
	req, _ := assets.ReadFile("payload/requirements.txt")
	if e = os.WriteFile(p.Join(tmp, "requirements.txt"), req, 0600); e != nil {
		return e
	}
	if _, e = run(uv, "pip", "install", "--python", python, "--only-binary", ":all:", "-r", p.Join(tmp, "requirements.txt")); e != nil {
		return e
	}
	progress(80, "Checking dependencies and installing the plugin")
	for _, name := range []string{"register.py", "payload/helper.py", "payload/density.py", "payload/Autostart", "payload/pixelm8tic.c", "payload/requirements.txt"} {
		b, e := assets.ReadFile(name)
		if e != nil {
			return e
		}
		if e = os.WriteFile(p.Join(root, p.Base(name)), b, 0644); e != nil {
			return e
		}
	}
	args := []string{"-X", "utf8", "register.py"}
	if system {
		args = append(args, "--system")
	}
	version, e := run(python, args...)
	if e != nil {
		return e
	}
	lines := strings.Split(version, "\n")
	progress(100, "Installed with Python "+lines[len(lines)-1])
	return nil
}

func compatible(data string) error {
	for _, sample := range []string{"autosave.c", "hello_world.c"} {
		b, err := os.ReadFile(p.Join(data, "plugins", sample))
		if err == nil && bytes.Contains(b, []byte("ui_handle_create(")) {
			return fmt.Errorf("This ArmorPaint build uses an older plugin API. Install the latest upstream ArmorPaint (armorpaint-git on Arch) and try again.")
		}
	}
	return nil
}
