"""Create optional per-user launchers without changing existing desktop entries."""

from pathlib import Path
import re

from gi.repository import GLib


def create_shortcut(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(contents)
        path.chmod(0o755)
        print(f"Created {path}")
    except FileExistsError:
        print(f"Existing shortcut left unchanged at {path}")


def main():
    root = Path(__file__).resolve().parents[1]
    # The same path is used in both quoted Exec and plain TryExec fields.
    if re.search(r'[\x00-\x1f"$`%\\]', str(root)):
        raise SystemExit("For shortcuts, choose a simple folder name. Spaces are fine.")
    template = (root / "scripts/agent-canvas-focus.desktop.in").read_text(encoding="utf-8")
    paths = {"LAUNCHER": root / "AgentCanvas", "ICON": root / "assets/branding/agent-canvas-app.png"}
    entry = re.sub(r"@(LAUNCHER|ICON)@", lambda m: str(paths[m[1]]), template)
    menu = Path(GLib.get_user_data_dir()) / "applications"
    create_shortcut(menu / "agent-canvas-focus-portable.desktop", entry)
    desktop = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
    if desktop and Path(desktop).is_dir() and Path(desktop) != Path.home():
        create_shortcut(Path(desktop) / "Agent Canvas Focus (Portable).desktop", entry)
        print("Your desktop may ask you to allow launching the shortcut.")


if __name__ == "__main__":
    main()
