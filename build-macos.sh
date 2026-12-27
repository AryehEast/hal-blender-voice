#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then echo 'Hal Voice Studio currently requires macOS.' >&2; exit 1; fi
command -v xcrun >/dev/null || { echo 'Install Xcode Command Line Tools: xcode-select --install' >&2; exit 1; }
root="$PWD"
mkdir -p dist
xcrun swiftc -O -assert-config Debug "$root/native/main.swift" -o "$root/hal_voice_native/hal_native" \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker "$root/native/Info.plist"
xcrun swiftc -O "$root/native/keychain.swift" -o "$root/hal_voice_native/hal_keychain"
codesign --force --sign - "$root/hal_voice_native/hal_native"
codesign --force --sign - "$root/hal_voice_native/hal_keychain"
"$root/hal_voice_native/hal_native" --self-test
archive="$root/dist/hal-voice-studio-macos-$(uname -m).zip"
rm -f "$archive"
zip -q "$archive" hal_voice_native/__init__.py hal_voice_native/studio_tools.py hal_voice_native/hal_native hal_voice_native/hal_keychain
echo "Install from Disk: $archive"
