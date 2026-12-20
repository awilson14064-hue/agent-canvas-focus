#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
if [[ ! -x "$HOME/Applications/kitty.app/Contents/MacOS/kitty" && ! -x /Applications/kitty.app/Contents/MacOS/kitty ]]; then
    echo "Install Kitty 0.50+ in /Applications or ~/Applications before building Focus." >&2
    exit 1
fi
python=python3
if [[ -x .venv/bin/python ]]; then python=.venv/bin/python; fi
if ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo "Focus requires Python 3.11 or later. Check $python before rebuilding." >&2
    exit 1
fi
xcrun --find clang >/dev/null
if [[ ! -x .venv/bin/python ]]; then python3 -m venv .venv; fi
rm -f .venv/.focus-ready
.venv/bin/python -m pip install -r mac/requirements.txt
.venv/bin/python -B mac/letters.py
bash mac/rails-build.sh
app="$HOME/Applications/Agent Canvas Focus.app"
if [[ -e "$app" && ! -f "$app/Contents/Resources/FocusRoot" ]]; then
    echo "A separate app already exists at $app" >&2
    exit 1
fi
bundle="$app/Contents"
mkdir -p build "$bundle/MacOS" "$bundle/Resources"
# An older 512px checkout must not inherit a previous build's Retina frame.
stage=$(mktemp -d build/icons.XXXXXXXX)
trap 'rm -rf "$stage"' EXIT
icons="$stage/Focus.iconset"
mkdir "$icons"
width=$(.venv/bin/python -B -c 'from PIL import Image; print(Image.open("assets/branding/agent-canvas.png").width)')
for n in 16 32 128 256 512; do
    sips -z "$n" "$n" assets/branding/agent-canvas.png --out "$icons/icon_${n}x${n}.png" >/dev/null
    if [[ $n -lt 512 || $width -ge 1024 ]]; then
        sips -z "$((2*n))" "$((2*n))" assets/branding/agent-canvas.png --out "$icons/icon_${n}x${n}@2x.png" >/dev/null
    fi
done
iconutil -c icns "$icons" -o "$bundle/Resources/Focus.icns"
# Finder-launched apps may lack access to the developer's Documents folder.
runtime="$HOME/Library/Application Support/Agent Canvas Focus/runtime"
if [[ "$PWD" != "$runtime" ]]; then
    mkdir -p "$runtime"
    # Copy runtime inputs only. Keep unrelated checkout files and sessions out.
    rsync -aR --exclude __pycache__ --exclude '*.log' .venv/ \
        AgentCanvas agent_activity.py layout.py public_feed.py windows.py \
        LICENSE NOTICE.md requirements.txt assets/branding/agent-canvas.png \
        app/focus/*.py app/focus/launch-views app/focus/shellrc.bash \
        mac/launch mac/*.sh mac/*.metal mac/Rails.m mac/Focus.m mac/letters.py \
        mac/requirements.txt mac/Rails.dylib mac/Letters.rgba "$runtime/"
fi
printf '%s\n' "$runtime" > "$bundle/Resources/FocusRoot"
cat > "$bundle/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Agent Canvas Focus</string>
<key>CFBundleIdentifier</key><string>local.agentcanvas.focus</string>
<key>CFBundleExecutable</key><string>Focus</string>
<key>CFBundleIconFile</key><string>Focus.icns</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSUIElement</key><true/>
<key>NSMicrophoneUsageDescription</key>
<string>Allow voice input and dictation in Codex and other terminal programs you start in Agent Canvas Focus.</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
clang -fobjc-arc -O2 -framework Foundation -framework AVFoundation mac/Focus.m -o build/Focus
install -m 755 build/Focus "$bundle/MacOS/Focus"
codesign --force -s - "$app"
codesign --verify "$app"
bash mac/terminal.sh
# In-place updates keep the bundle name and ID. Refresh only these two icons.
workspace="$HOME/Library/Application Support/Agent Canvas Focus/Terminal.noindex/Agent Canvas Focus.app"
touch "$app" "$workspace"
.venv/bin/python -B - "$app" "$workspace" <<'PYTHON'
import sys
from AppKit import NSWorkspace
workspace = NSWorkspace.sharedWorkspace()
for path in sys.argv[1:]:
    workspace.noteFileSystemChanged_(path)
PYTHON
touch "$runtime/.venv/.focus-ready" .venv/.focus-ready
