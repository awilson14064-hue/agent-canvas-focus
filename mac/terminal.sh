#!/bin/bash
# Keep the user's Kitty installation and default document handlers unchanged.
set -eu
# Keep the embedded terminal out of Spotlight and Launchpad.
support="$HOME/Library/Application Support/Agent Canvas Focus"
base="$support/Terminal.noindex"
legacy="$support/Terminal/Agent Canvas Focus.app"
register=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
if [[ ! -e "$base" && -d "$legacy" ]] && [[ "$(plutil -extract CFBundleIdentifier raw "$legacy/Contents/Info.plist")" == local.agentcanvas.focus.workspace ]]; then
    "$register" -u "$legacy" || true
    mv "$support/Terminal" "$base"
fi
src="$HOME/Applications/kitty.app"
[[ -x "$src/Contents/MacOS/kitty" ]] || src=/Applications/kitty.app
# Copy the bundle itself when the installed application is a symlink.
# Never customize a link that points back to the owner's original app.
src=$(cd "$src" && pwd -P)
mkdir -p "$base"
chflags hidden "$base"
target="$base/Agent Canvas Focus.app"
icon="$HOME/Applications/Agent Canvas Focus.app/Contents/Resources/Focus.icns"
version=$(shasum "$src/Contents/MacOS/kitty" "$icon" "$0")
if [[ -x "$target/Contents/MacOS/kitty" && -f "$base/version" && "$(cat "$base/version")" == "$version" ]]; then exit 0; fi
tmp=$(mktemp -d "$base/install.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
app="$tmp/Agent Canvas Focus.app"
cp -cR "$src" "$app" || ditto "$src" "$app"
[[ ! -L "$app" ]] || exit 1
plist="$app/Contents/Info.plist"
for key in CFBundleName CFBundleDisplayName; do
    plutil -replace "$key" -string 'Agent Canvas Focus' "$plist"
done
plutil -replace CFBundleIdentifier -string local.agentcanvas.focus.workspace "$plist"
for key in CFBundleDocumentTypes CFBundleURLTypes NSServices CFBundleIconName; do
    plutil -remove "$key" "$plist" || true
done
cp "$icon" "$app/Contents/Resources/kitty.icns"
codesign --force -s - "$app"
codesign --verify "$app"
if [[ -e "$target" ]]; then
    [[ "$(plutil -extract CFBundleIdentifier raw "$target/Contents/Info.plist")" == local.agentcanvas.focus.workspace ]]
    mv "$target" "$tmp/previous.app"
fi
mv "$app" "$target"
printf '%s\n' "$version" > "$base/version"
