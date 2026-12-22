//go:build !linux

package main

import "fmt"

func autoDetect() string { return detect() }

func protected(string) bool      { return false }
func authorize(string) error     { return nil }
func prepareSystem(string) error { return fmt.Errorf("Linux only") }
