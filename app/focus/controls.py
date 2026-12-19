"""Native controls for one running Agent Canvas. Never send keys to a CLI."""

from pathlib import Path
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from native import request
from preferences import COMMON, OPTIONS, STYLES
import shell_art

CSS = b"""
window, headerbar { background: #0b121f; color: #eef6ff; }
headerbar { border: none; box-shadow: none; padding: 5px 10px; }
label { color: #e1edf9; font-size: 14px; }
label.title { font-size: 17px; font-weight: bold; }
label.caption { color: #9eb4d0; font-size: 13px; }
label.section { color: #78dfd4; font-weight: bold; font-size: 12px; letter-spacing: 1.4px; }
button { background: #162337; color: #cadcf4; border: 1px solid #293c55; border-radius: 9px;
         padding: 6px 8px; min-height: 20px; box-shadow: none; text-shadow: none; }
button label { font-size: 13px; color: inherit; }
button:hover { background: #22354a; border-color: #7799bd; }
button:checked { color: #8ff9e7; background: #123337; border-color: #58ccbd; }
button:focus { outline-color: #ad97f9; outline-offset: -4px; }
button.primary { color: #09131e; background: #89eadc; font-weight: bold; }
button.card { padding: 9px; }
button.card label { font-size: 14px; font-weight: bold; }
scrolledwindow, viewport { background: #0b121f; }
separator { background: #213248; min-height: 1px; }
scale highlight { background: #63d4c1; }
scale trough { background: #24384c; }
"""

LAYOUT_HELP = {
    "Auto": "Views open as work begins and fold away after the turn ends.",
    "Keep open": "Activity and Progress stay beside the main window.",
    "Focus": "Only the main window stays open. Use Views to peek at activity.",
}


def label(text, cls=None):
    obj = Gtk.Label(label=text, xalign=0)
    if cls:
        obj.get_style_context().add_class(cls)
    return obj


def row(*parts, equal=False):
    box = Gtk.Box(spacing=5, homogeneous=equal)
    for part in parts:
        box.pack_start(part, True, True, 0)
    return box


def action(title, fn, cls=None):
    button = Gtk.Button(label=title)
    button.connect("clicked", lambda _: fn())
    if cls:
        button.get_style_context().add_class(cls)
    return button


def thumbnail(style):
    image = shell_art.render(style, 204, 104, 0.8, targets=(0.32, 0.68))
    image = shell_art.field(image, style, 0.8, strength=2.0)
    image = shell_art.draw_outer(image, style, 0.8, targets=(0.32, 0.68))
    pixels = GLib.Bytes.new(image.tobytes())
    pix = GdkPixbuf.Pixbuf.new_from_bytes(pixels, GdkPixbuf.Colorspace.RGB, False, 8, 204, 104, 612)
    return Gtk.Image.new_from_pixbuf(pix.scale_simple(118, 60, GdkPixbuf.InterpType.BILINEAR))


class Panel(Gtk.Window):
    def __init__(self, address, studio):
        super().__init__(title="Agent Canvas")
        icon = Path(__file__).resolve().parents[2] / "assets/branding/agent-canvas-app.png"
        if icon.is_file():
            self.set_icon_from_file(str(icon))
        self.address = address
        self.studio = studio
        self.widgets = {}
        self.images = []
        self.updating = False
        self.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
        self.set_keep_above(True)
        self.set_resizable(False)
        self.set_border_width(0)
        self.set_role("agent-canvas-controls")
        self.connect("destroy", lambda *_: Gtk.main_quit())
        self.connect("key-press-event", self.on_key)
        bar = Gtk.HeaderBar(title="Agent Canvas", show_close_button=True)
        self.set_titlebar(bar)
        self.pages = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE,
            transition_duration=120,
            homogeneous=False,
        )
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=14)
        self.add(body)

        def add(obj):
            body.pack_start(obj, False, False, 0)

        self.page_button = action("", self.change_page)
        header = row(label("THEME", "section"))
        header.pack_end(self.page_button, False, False, 0)
        add(header)
        add(self.choices("style", STYLES, images=True))
        add(self.pages)
        basic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        monitor = self.get_display().get_primary_monitor() or self.get_display().get_monitor(0)
        height = monitor.get_workarea().height if monitor else 688
        if height < 680:
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_min_content_height(max(100, height - 325))
            scroll.add(basic)
            self.pages.add_named(scroll, "basic")
        else:
            self.pages.add_named(basic, "basic")
        basic.add(label("WORKSPACE", "section"))
        basic.add(self.choices("layout", COMMON["layout"]))
        self.help_label = label("", "caption")
        basic.add(self.help_label)
        basic.add(Gtk.Separator())
        basic.add(self.setting("Activity view", "insight", COMMON["insight"]))
        basic.add(self.setting("Border motion", "energy", OPTIONS["energy"]))
        basic.add(self.setting("Working light", "light", OPTIONS["light"]))
        basic.add(self.selector("Border glyphs", "edge", OPTIONS["edge"]))
        basic.add(self.selector("veRn backdrop", "wordmark", OPTIONS["wordmark"]))
        basic.add(self.selector("veRn glyphs", "detail", OPTIONS["detail"]))
        basic.add(self.setting("Motion", "still", ["Live", "Still"]))

        advanced = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(min(410, max(156, height - 267)))
        scroller.add(advanced)
        self.pages.add_named(scroller, "studio")
        advanced.add(label("LIVE STUDIO   /   PER THEME", "section"))
        self.current = request(address, "main:")
        backgrounds = (
            OPTIONS["background"] if self.current["packed"] else OPTIONS["background"][:-1]
        )
        advanced.add(self.setting("Background", "background", backgrounds))
        advanced.add(self.setting("Inner pattern", "inner", OPTIONS["inner"]))
        advanced.add(self.setting("Border motion", "energy", OPTIONS["energy"], mirror=True))
        advanced.add(self.setting("Action pulses", "react", ["On", "Off"]))
        advanced.add(self.setting("veRn placement", "placement", OPTIONS["placement"]))
        advanced.add(self.setting("veRn layout", "arrangement", OPTIONS["arrangement"]))
        advanced.add(self.setting("Outer line", "outer", ["On", "Off"]))
        advanced.add(self.setting("Palette", "palette", OPTIONS["palette"]))
        advanced.add(self.setting("Color", "mono", ["Full", "Mono"]))
        advanced.add(self.slider("Speed", "speed"))
        advanced.add(self.slider("Glow", "strength"))
        advanced.add(Gtk.Separator())
        advanced.add(self.setting("CPU frame limit", "fps", ["24 fps", "15 fps", "30 fps"]))
        self.performance = label("", "caption")
        advanced.add(self.performance)
        advanced.add(self.setting("Auto fold", "delay", ["12s", "4s", "30s", "Never"]))
        advanced.add(
            row(
                action("Reset this theme", lambda: self.send("reset")),
                action("Keyboard guide", lambda: self.send("?")),
            )
        )
        add(Gtk.Separator())
        foot = Gtk.Box(spacing=12)
        self.notice = label("", "caption")
        foot.pack_start(self.notice, True, True, 0)
        foot.pack_end(action("Done", self.destroy, "primary"), False, False, 0)
        add(foot)
        self.show_all()
        self.show_page()
        self.refresh(self.current)
        GLib.timeout_add(600, self.poll)

    def on_key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        return False

    def show_page(self):
        for image in self.images:
            image.set_visible(not self.studio)
        self.page_button.set_label("Back to settings" if self.studio else "Open Studio")
        self.pages.set_visible_child_name("studio" if self.studio else "basic")
        self.resize(1, 1)
        self.set_position(Gtk.WindowPosition.CENTER_ALWAYS)

    def change_page(self):
        self.studio = not self.studio
        self.show_page()
        self.refresh(self.current)

    def choices(self, name, labels, images=False, mirror=False):
        buttons = []
        for i, title in enumerate(labels):
            btn = Gtk.ToggleButton()
            if images:
                content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                self.images.append(thumbnail(title))
                content.add(self.images[-1])
                content.add(Gtk.Label(label=title.title()))
                btn.add(content)
                btn.get_style_context().add_class("card")
            else:
                btn.set_label(title[0].upper() + title[1:])
            btn.get_accessible().set_name(name + " " + title)
            if name == "light":
                btn.set_tooltip_text("This stripe appears only while the task is working.")
            if name == "energy":
                btn.set_tooltip_text(
                    (
                        "Dim, slow movement for quiet work",
                        "Gentle waves and glints that rise and fade",
                        "Stronger, more frequent waves of light",
                    )[i]
                )
            btn.connect("clicked", lambda _button, idx=i: self.send(f"set/{name}/{idx}"))
            buttons.append(btn)
        self.widgets[name + ("-studio" if mirror else "")] = buttons
        return row(*buttons, equal=True)

    def setting(self, title, name, labels, mirror=False):
        view = Gtk.Box(spacing=10)
        text = label(title)
        text.set_size_request(130, -1)
        view.pack_start(text, False, False, 0)
        view.pack_start(self.choices(name, labels, mirror=mirror), True, True, 0)
        return view

    def selector(self, title, name, labels):
        view = Gtk.Box(spacing=10)
        text = label(title)
        text.set_size_request(130, -1)
        view.pack_start(text, False, False, 0)
        combo = Gtk.ComboBoxText()
        for value in labels:
            combo.append_text(value)
        combo.get_accessible().set_name(title)
        combo.connect("changed", lambda c: self.send(f"set/{name}/{c.get_active()}"))
        self.widgets[name] = combo

        def step(direction):
            idx = (combo.get_active() + direction) % len(labels)
            self.send(f"set/{name}/{idx}")

        prev = action("‹", lambda: step(-1))
        prev.get_accessible().set_name("Previous " + title)
        following = action("›", lambda: step(1))
        following.get_accessible().set_name("Next " + title)
        view.pack_start(prev, False, False, 0)
        view.pack_start(combo, True, True, 0)
        view.pack_start(following, False, False, 0)
        return view

    def slider(self, title, name):
        view = Gtk.Box(spacing=10)
        caption = label(title)
        caption.set_size_request(130, -1)
        view.pack_start(caption, False, False, 0)
        value = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, len(OPTIONS[name]) - 1, 1)
        value.get_accessible().set_name(title)
        value.set_draw_value(False)
        value.set_round_digits(0)
        value.connect("value-changed", lambda w: self.send(f"set/{name}/{round(w.get_value())}"))
        view.pack_start(value, True, True, 0)
        readout = label("", "caption")
        readout.set_size_request(48, -1)
        view.pack_end(readout, False, False, 0)
        self.widgets[name] = value, readout
        return view

    def refresh(self, data):
        self.updating = True
        self.current = data
        for name, widgets in self.widgets.items():
            name = name.removesuffix("-studio")
            idx = (COMMON.get(name) or OPTIONS[name]).index(data[name])
            if isinstance(widgets, Gtk.ComboBoxText):
                widgets.set_active(idx)
            elif isinstance(widgets, tuple):
                widgets[0].set_value(idx)
                widgets[1].set_text(f"{data[name]:g}x")
            else:
                for i, button in enumerate(widgets):
                    button.set_active(i == idx)
                    button.set_sensitive(name != "inner" or data["background"] in ("Flow", "Still"))
        self.help_label.set_text(LAYOUT_HELP[data["layout"]])
        self.performance.set_text(data.get("performance", "Measuring delivery…"))
        self.notice.set_text(
            data["problem"]
            or (
                "Editing " + data["style"].title() + "  ·  Changes save automatically"
                if self.studio
                else "Changes apply immediately and save automatically."
            )
        )
        self.updating = False

    def send(self, key):
        if self.updating:
            return
        try:
            self.refresh(request(self.address, "main:" + key))
        except (OSError, ValueError):
            self.destroy()

    def poll(self):
        self.send("")
        return self.get_visible()


if __name__ == "__main__":
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    css = Gtk.CssProvider()
    css.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    panel = Panel(sys.argv[1], sys.argv[2] == "studio")
    Gtk.main()
