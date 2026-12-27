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
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/hal_voice_native"
cp "$root/hal_voice_native/__init__.py" "$root/hal_voice_native/studio_tools.py" "$root/hal_voice_native/hal_native" "$root/hal_voice_native/hal_keychain" "$stage/hal_voice_native/"
cp "$root/LICENSE" "$root/README.md" "$stage/hal_voice_native/"
cat > "$stage/hal_voice_native/SOURCE.txt" <<'NOTICE'
Hal Voice Studio — GPL-3.0-or-later
Corresponding source and build instructions:
https://github.com/AryehEast/hal-blender-voice/tree/v0.5.1
https://github.com/AryehEast/hal-blender-voice/archive/refs/tags/v0.5.1.zip
The complete GNU GPL license is included as LICENSE.
NOTICE
rm -f "$archive"
(cd "$stage" && zip -q -r "$archive" hal_voice_native)
echo "Install from Disk: $archive"
