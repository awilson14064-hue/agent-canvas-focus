"""GTK entry point for Agent Canvas. Only an explicitly chosen project is saved."""

import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk, Pango

from preferences import config_file
from portable import host_env, python_command

HERE = Path(__file__).resolve().parent
ICON = HERE.parents[1] / "assets/branding/agent-canvas-app.png"
SESSION = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
CSS = b"""
#canvas { background: #0b1120; color: #edf4ff; font-size: 15px; }
#canvas label { color: inherit; }
#canvas #brand { font-weight: 800; font-size: 26px; letter-spacing: -1px; }
#canvas #muted { color: #a7b8d4; font-size: 14px; }
#canvas #caption { color: #75e6db; font-size: 12px; font-weight: 700; letter-spacing: 1.8px; }
#canvas button, #canvas entry {
    border: 1px solid #364461; border-radius: 10px; background: #162036;
    color: #edf4ff; font-weight: 600; padding: 7px 13px; box-shadow: none;
    min-height: 25px; text-shadow: none;
}
#canvas entry, #canvas #folder { background: #10192b; font-weight: normal; }
#canvas #codex { background: #7de6de; border-color: #7de6de; color: #0b2030; }
#canvas #claude { background: #c3adff; border-color: #c3adff; color: #211435; }
#canvas #claude, #canvas #codex { padding: 13px 8px; font-weight: 700; }
#canvas button:hover, #canvas #folder:hover { background: #253453; border-color: #9ebcff; }
#canvas #codex:hover { background: #a9fff0; }
#canvas #claude:hover { background: #daccff; }
#canvas button:disabled { opacity: 0.54; }
#canvas button:focus, #canvas entry:focus { outline: 2px solid #f3f8ff; outline-offset: 2px; }
#canvas #extra { color: #c3adff; font-size: 14px; }
#canvas #error { color: #ffb99a; font-size: 14px; }
#canvas separator { background: #28334c; }
"""


def executable(name):
    path = shutil.which(name, path=host_env().get("PATH", os.defpath)) or shutil.which(
        name, path=str(Path.home() / ".local/bin")
    )
    # Keep the CLI's public name even when it is a symlink to a versioned binary.
    return os.path.abspath(path) if path else None


def project_file():
    return config_file().with_name("last-project.json")


def last_project():
    path = project_file()
    try:
        if path.is_file() and path.stat().st_size <= 16384:
            folder = Path(json.loads(path.read_text())["folder"])
            if folder.is_absolute() and folder.is_dir():
                return folder
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    return Path.home()


def remember(folder):
    path = project_file()
    pending = None
    try:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
            pending = Path(f.name)
            json.dump({"folder": str(folder)}, f)
        os.replace(pending, path)
    finally:
        if pending:
            pending.unlink(missing_ok=True)


def label(text, name="muted"):
    obj = Gtk.Label(label=text, xalign=0)
    obj.set_name(name)
    return obj


def button(text, callback, name=None):
    obj = Gtk.Button.new_with_label(text)
    obj.connect("clicked", lambda _: callback())
    if name:
        obj.set_name(name)
    return obj


def row(*widgets):
    box = Gtk.Box(spacing=10, homogeneous=True)
    for widget in widgets:
        box.add(widget)
    return box


class Chooser(Gtk.Window):
    def __init__(self):
        super().__init__(title="Agent Canvas Focus")
        self.set_name("canvas")
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_resizable(False)
        self.connect("destroy", lambda *_: Gtk.main_quit())
        self.folder = last_project()
        self.pack = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
        box.set_size_request(434, -1)
        self.add(box)
        head = Gtk.Box(spacing=14, margin_bottom=10)
        if ICON.is_file():
            self.set_icon_from_file(str(ICON))
            head.add(
                Gtk.Image.new_from_pixbuf(
                    GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ICON), 58, 58, True)
                )
            )
        title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title.add(label("Agent Canvas Focus", "brand"))
        title.add(label("Talk to your agent on the left. Follow its work on the right."))
        head.add(title)
        box.add(head)
        box.add(label("PROJECT FOLDER", "caption"))
        self.project = button("", self.choose_folder, "folder")
        self.project.get_child().set_ellipsize(Pango.EllipsizeMode.START)
        self.project.get_child().set_max_width_chars(34)
        self.project.get_child().set_xalign(0)
        self.show_folder()
        box.add(self.project)
        actions = []
        missing = []
        for name, text in [("codex", "Codex"), ("claude", "Claude Code")]:
            path = executable(name)
            action = button("Start " + text, lambda p=path: self.start(p), name)
            if not path:
                action.set_sensitive(False)
                missing.append(text)
            actions.append(action)
        box.add(row(*actions))
        self.pin = Gtk.CheckButton(label="Keep Activity and Progress beside the live CLI")
        self.pin.set_active(True)
        box.add(self.pin)
        self.updates = Gtk.CheckButton(label="Include filtered public updates from Codex")
        box.add(self.updates)
        if missing:
            box.add(label("Missing from PATH and ~/.local/bin   ·   " + ", ".join(missing)))
        box.add(row(
            button("▷   Watch guided replay", lambda: self.watch("--demo")),
            button("Open local shell", lambda: self.start(None)),
        ))
        box.add(Gtk.Separator())
        extra = Gtk.Expander(label="Read-only timeline   ·   Artwork")
        extra.set_name("extra")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12)
        extra.add(body)
        box.add(extra)
        body.add(label("FOLLOW AN EXISTING SESSION", "caption"))
        self.ident = Gtk.Entry(placeholder_text="Codex session ID from /status")
        self.ident.connect("activate", lambda _: self.codex())
        line = Gtk.Box(spacing=8)
        line.pack_start(self.ident, True, True, 0)
        line.add(button("Follow Codex", self.codex))
        body.add(line)
        body.add(
            row(
                button("Claude transcript…", self.transcript),
                button("Canvas director", lambda: self.watch("--director")),
            )
        )
        self.art = button("Choose a local artwork pack…", self.artwork)
        self.art.get_child().set_ellipsize(Pango.EllipsizeMode.END)
        self.art.get_child().set_max_width_chars(34)
        body.add(self.art)
        self.error = label("", "error")
        self.error.set_no_show_all(True)
        self.error.set_line_wrap(True)
        self.error.set_max_width_chars(48)
        box.add(self.error)

    def show_folder(self):
        self.project.get_child().set_text("▸   " + str(self.folder))
        self.project.set_tooltip_text(str(self.folder))

    def warn(self, text):
        self.error.set_text(text)
        self.error.show()

    def choose(self, title, start, pattern=None):
        action = Gtk.FileChooserAction.OPEN if pattern else Gtk.FileChooserAction.SELECT_FOLDER
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self, modal=True, action=action)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Select", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.set_current_folder(str(start if start.is_dir() else Path.home()))
        if pattern:
            f = Gtk.FileFilter()
            f.set_name(pattern)
            f.add_pattern(pattern)
            dialog.add_filter(f)
        try:
            if dialog.run() == Gtk.ResponseType.OK:
                return dialog.get_filename()
        finally:
            dialog.destroy()

    def choose_folder(self):
        path = self.choose("Choose project folder", self.folder)
        if path:
            self.folder = Path(path)
            self.show_folder()
            self.error.hide()
            try:
                remember(self.folder)
            except OSError:
                self.warn("This folder is available for this launch only.")

    def artwork(self):
        if self.pack:
            self.pack = None
            self.art.get_child().set_text("Choose a local artwork pack…")
            return
        path = self.choose("Choose artwork manifest", self.folder, "*.json")
        if path:
            from pack import LocalPack
            from PIL.Image import DecompressionBombError

            try:
                LocalPack(path)
            except (OSError, ValueError, TypeError, RecursionError, DecompressionBombError):
                self.warn("Choose a valid Agent Canvas artwork pack.")
                return
            self.error.hide()
            self.pack = path
            self.art.get_child().set_text("Remove pack   ·   " + Path(path).name)

    def transcript(self):
        path = self.choose(
            "Choose Claude Code transcript", Path.home() / ".claude/projects", "*.jsonl"
        )
        if path:
            self.watch("--claude", path)

    def codex(self):
        ident = self.ident.get_text().strip().lower()
        if not SESSION.fullmatch(ident):
            self.warn("Enter the single session ID shown by Codex /status.")
            self.ident.grab_focus()
            return
        self.watch("--codex", ident, *(["--public-updates"] if self.updates.get_active() else []))

    def start(self, path):
        if not self.folder.is_dir():
            self.warn("Choose an existing project folder.")
            return
        options = ["--hold"] if self.pin.get_active() else []
        if path and Path(path).name == "codex" and self.updates.get_active():
            options.append("--public-updates")
        if path:
            options.extend(("--program", path))
        self.run_native("--cwd", str(self.folder), *options)

    def watch(self, *args):
        self.run_native("--watch", "--hold", *args)

    def run_native(self, *args):
        pack = ["--pack", self.pack] if self.pack else []
        python = python_command(sys.executable)
        os.execv(python, [python, "-B", str(HERE / "native.py"), *pack, *args])


def main():
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    css = Gtk.CssProvider()
    css.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    window = Chooser()
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
