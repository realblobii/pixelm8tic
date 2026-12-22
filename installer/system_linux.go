package main

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"

	"golang.org/x/sys/unix"
)

// Accept package-owned ArmorPaint installations only. Never grant an
// arbitrary path from the search results elevated filesystem access.
func systemPath(data string) bool {
	if !filepath.IsAbs(data) || filepath.Clean(data) != data || filepath.Base(data) != "data" {
		return false
	}
	app := filepath.Dir(data)
	if !strings.EqualFold(filepath.Base(app), "armorpaint") {
		return false
	}
	switch filepath.Dir(app) {
	case "/usr/lib", "/usr/share", "/usr/local/lib", "/usr/local/share":
		return true
	}
	return false
}
func protected(data string) bool {
	return systemPath(data) && (unix.Access(data, unix.W_OK) != nil || unix.Access(filepath.Join(data, "plugins"), unix.W_OK) != nil)
}
func authorize(data string) error {
	if !systemPath(data) {
		return fmt.Errorf("Unsupported installation folder")
	}
	exe, e := os.Executable()
	if e != nil {
		return e
	}
	if !file("/usr/bin/pkexec") {
		return fmt.Errorf("Install polkit and a desktop authentication agent, then try again.")
	}
	c := exec.Command("/usr/bin/pkexec", "--disable-internal-agent", exe, "--prepare-system", data)
	msg, e := c.CombinedOutput()
	if e != nil {
		if c.ProcessState != nil && c.ProcessState.ExitCode() == 126 {
			return fmt.Errorf("Authorization cancelled. No installation started.")
		}
		return fmt.Errorf("Could not install the protected plugin files. %s", strings.TrimSpace(string(msg)))
	}
	return nil
}

// This is the entire elevated operation. No user programs, package
// downloads or shell commands run with administrator privileges.
func prepareSystem(data string) error {
	uid, e := strconv.Atoi(os.Getenv("PKEXEC_UID"))
	if e != nil || uid <= 0 || os.Geteuid() != 0 || !systemPath(data) {
		return fmt.Errorf("Invalid system installation request")
	}
	plugins := filepath.Join(data, "plugins")
	for dir := plugins; dir != "/"; dir = filepath.Dir(dir) {
		info, e := os.Lstat(dir)
		if e != nil || !info.IsDir() || info.Mode().Perm()&0022 != 0 || info.Sys().(*syscall.Stat_t).Uid != 0 {
			return fmt.Errorf("Expected a root-owned system folder without symlinks: %s", dir)
		}
	}
	if !file(filepath.Join(plugins, "autosave.c")) && !file(filepath.Join(plugins, "hello_world.c")) {
		return fmt.Errorf("No ArmorPaint C plugins found")
	}
	return publishLoader(data, uid)
}

// Called only after validating the system directories above.
func publishLoader(data string, uid int) error {
	var e error
	plugins := filepath.Join(data, "plugins")
	root := filepath.Join(data, "Pixelm8tic")
	if e = os.Mkdir(root, 0700); e == nil {
		if e = os.Chown(root, uid, -1); e != nil {
			os.Remove(root)
			return e
		}
	} else if os.IsExist(e) {
		info, err := os.Lstat(root)
		if err != nil || !info.IsDir() || info.Sys().(*syscall.Stat_t).Uid != uint32(uid) || info.Mode().Perm() != 0700 {
			return fmt.Errorf("Pixelm8tic folder is already in use or belongs to another user")
		}
	} else {
		return e
	}
	// Never traverse the user-owned directory while elevated.
	code, e := assets.ReadFile("payload/pixelm8tic.c")
	if e != nil {
		return e
	}
	for _, key := range []string{"ready", "wake"} {
		code = bytes.ReplaceAll(code, []byte("@"+strings.ToUpper(key)+"@"), []byte(filepath.Join(root, "jobs", key)))
	}
	tmp, e := os.CreateTemp(plugins, ".pixelm8tic-*")
	if e != nil {
		return e
	}
	defer os.Remove(tmp.Name())
	if _, e = tmp.Write(code); e == nil {
		e = tmp.Chmod(0644)
	}
	closeErr := tmp.Close()
	if e != nil {
		return e
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(tmp.Name(), filepath.Join(plugins, "pixelm8tic.c"))
}
