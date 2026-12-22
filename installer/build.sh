#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
mkdir -p payload ../dist
cp ../{pixelm8tic.c,helper.py,density.py,requirements.txt,Autostart} payload/
for target in "${@:-linux/amd64}"; do
  export GOOS=${target%/*} GOARCH=${target#*/} CGO_ENABLED=0
  suffix='' flags='-s -w'
  if [[ $GOOS == windows ]]; then suffix=.exe; flags+=' -H=windowsgui'; fi
  go build -trimpath -ldflags "$flags" -o "../dist/Pixelm8tic-$GOOS-$GOARCH$suffix" .
done
