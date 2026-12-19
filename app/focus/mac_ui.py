"""AppKit replacements for the Linux GTK launcher and settings views."""

from pathlib import Path
import json, os, re, shutil, sys, tempfile
import subprocess
import AppKit as A
from preferences import COMMON, OPTIONS, config_file

HERE = Path(__file__).resolve().parent
ICON = HERE.parents[1] / "assets/branding/agent-canvas-app.png"
app = A.NSApplication.sharedApplication()
app.setActivationPolicy_(
    A.NSApplicationActivationPolicyRegular
    if len(sys.argv) == 1
    else A.NSApplicationActivationPolicyAccessory
)
app.setAppearance_(A.NSAppearance.appearanceNamed_(A.NSAppearanceNameDarkAqua))
icon = A.NSImage.alloc().initWithContentsOfFile_(str(ICON))
app.setApplicationIconImage_(icon)
menu = A.NSMenu.alloc().init()
for title, commands in [
    ("Focus", [("Quit Focus", "terminate:", "q")]),
    (
        "Edit",
        [
            ("Cut", "cut:", "x"),
            ("Copy", "copy:", "c"),
            ("Paste", "paste:", "v"),
            ("Select All", "selectAll:", "a"),
        ],
    ),
]:
    parent = menu.addItemWithTitle_action_keyEquivalent_(title, None, "")
    sub = A.NSMenu.alloc().initWithTitle_(title)
    for name, selector, key in commands:
        sub.addItemWithTitle_action_keyEquivalent_(name, selector, key)
    parent.setSubmenu_(sub)
app.setMainMenu_(menu)


class Handler(A.NSObject):
    def click_(self, sender):
        try:
            actions[sender.tag()](sender)
        except Exception as exc:
            alert = A.NSAlert.alloc().init()
            alert.setMessageText_("Agent Canvas Focus")
            alert.setInformativeText_(str(exc))
            alert.runModal()

    def tick_(self, timer):
        try:
            refresh("")
        except (OSError, ValueError):
            app.terminate_(None)

    def windowWillClose_(self, note):
        app.terminate_(None)


handler = Handler.alloc().init()
actions = []


def bind(view, fn):
    view.setTag_(len(actions))
    actions.append(fn)
    view.setTarget_(handler)
    view.setAction_("click:")
    return view


def window(title, width, height):
    global win, H
    H = height
    win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        ((0, 0), (width, height)),
        A.NSWindowStyleMaskTitled
        | A.NSWindowStyleMaskClosable
        | A.NSWindowStyleMaskMiniaturizable,
        A.NSBackingStoreBuffered,
        False,
    )
    win.setTitle_(title)
    win.setReleasedWhenClosed_(False)
    win.setDelegate_(handler)
    win.setBackgroundColor_(
        A.NSColor.colorWithSRGBRed_green_blue_alpha_(0.043, 0.071, 0.122, 1)
    )
    win.setTitlebarAppearsTransparent_(True)
    win.center()


def add(view, x, y, w, h):
    view.setFrame_(((x, H - y - h), (w, h)))
    win.contentView().addSubview_(view)
    return view


def text(title, x, y, w, size=13, accent=False):
    v = A.NSTextField.labelWithString_(title)
    v.setFont_(
        A.NSFont.systemFontOfSize_weight_(size, 0.35 if accent or size > 18 else 0)
    )
    if accent:
        v.setTextColor_(
            A.NSColor.colorWithSRGBRed_green_blue_alpha_(0.48, 0.90, 0.86, 1)
        )
    return add(v, x, y, w, size + 8)


def button(title, x, y, w, fn, primary=False):
    b = A.NSButton.buttonWithTitle_target_action_(title, None, None)
    b.setBezelStyle_(A.NSBezelStyleRounded)
    b.setControlSize_(A.NSControlSizeLarge)
    if primary:
        b.setKeyEquivalent_("\r")
    return add(bind(b, lambda _: fn()), x, y, w, 39)


def check(title, y, value):
    b = A.NSButton.checkboxWithTitle_target_action_(title, None, None)
    b.setState_(int(value))
    return add(b, 30, y, 495, 22)


def popup(titles, x, y, w):
    v = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(((0, 0), (w, 27)), False)
    v.addItemsWithTitles_(titles)
    return add(v, x, y, w, 27)


def select(directory=False):
    panel = A.NSOpenPanel.openPanel()
    panel.setCanChooseFiles_(not directory)
    panel.setCanChooseDirectories_(directory)
    panel.setAllowsMultipleSelection_(False)
    if panel.runModal() == A.NSModalResponseOK:
        return Path(panel.URL().path())


def choose_folder():
    global project
    path = select(True)
    if not path:
        return
    project = path
    folder.setTitle_(str(project))
    remember.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile("w", dir=remember.parent, delete=False) as f:
        json.dump({"folder": str(project)}, f)
    os.replace(f.name, remember)


def pick_pack():
    global pack
    if pack:
        pack = None
    else:
        path = select()
        if not path:
            return
        from pack import LocalPack

        LocalPack(path)
        pack = path
    pack_button.setTitle_("Remove pack" if pack else "Local artwork pack…")


def run(*args):
    opts = ["--pack", str(pack)] if pack else []
    os.environ["FOCUS_QUALITY"] = ("balanced", "1x", "retina", "metal")[
        quality.indexOfSelectedItem()
    ]
    # exec keeps the chooser PID alive as a headless controller.
    # Release its Dock slot before the workspace becomes the visible app.
    app.setActivationPolicy_(A.NSApplicationActivationPolicyAccessory)
    try:
        os.execv(
            sys.executable,
            [sys.executable, "-B", str(HERE / "native.py"), *opts, *args],
        )
    except OSError:
        app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
        raise


def live(name):
    if not project.is_dir():
        raise ValueError("Choose a project folder.")
    args = ["--cwd", str(project)]
    if pin.state():
        args += ["--hold"]
    if name == "codex" and updates.state():
        args += ["--public-updates"]
    run(*args, "--program", shutil.which(name))


def follow():
    ident = entry.stringValue().strip().lower()
    if not re.fullmatch("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", ident):
        raise ValueError("Enter a Codex session ID from /status.")
    run(
        "--watch",
        "--hold",
        "--codex",
        ident,
        *(["--public-updates"] if updates.state() else []),
    )


def transcript():
    path = select()
    if path:
        run("--watch", "--hold", "--claude", str(path))


def microphone_status(request=False):
    helper = Path.home() / "Applications/Agent Canvas Focus.app/Contents/MacOS/Focus"
    if not helper.is_file():
        return "Rebuild the Mac app"
    return subprocess.check_output(
        [str(helper), "--mic-request" if request else "--mic-status"], text=True
    ).strip()


def chooser():
    global project, folder, remember, pack, pack_button, entry, pin, updates, quality
    window("Agent Canvas Focus", 540, 585)
    mark = A.NSImageView.alloc().init()
    mark.setImage_(icon)
    add(mark, 27, 9, 62, 62)
    text("Agent Canvas Focus", 102, 14, 414, 24)
    text("Run one CLI and follow its work in Activity and Inside.", 103, 47, 410)
    text("PROJECT FOLDER", 30, 91, 450, 11, True)
    remember = config_file().with_name("last-project.json")
    project = Path.home()
    try:
        saved = Path(json.loads(remember.read_text())["folder"])
        if saved.is_absolute() and saved.is_dir():
            project = saved
    except (OSError, KeyError, TypeError, ValueError):
        pass
    pack = None
    folder = button(str(project), 24, 109, 492, choose_folder)
    folder.cell().setLineBreakMode_(A.NSLineBreakByTruncatingHead)
    pin = check("Keep both views beside the CLI", 157, True)
    updates = check("Include filtered public updates from Codex", 183, False)
    for i, (name, label) in enumerate([("codex", "Codex"), ("claude", "Claude Code")]):
        installed = shutil.which(name)
        b = button(
            ("Start " + label) if installed else label + " unavailable",
            24 + i * 249,
            217,
            243,
            lambda n=name: live(n),
        )
        b.setEnabled_(bool(installed))
    button(
        "Watch guided replay", 24, 260, 243, lambda: run("--watch", "--demo", "--hold")
    )
    button(
        "Open local shell", 273, 260, 243, lambda: run("--hold", "--cwd", str(project))
    )
    text("Background resolution", 30, 318, 200)
    quality = popup(
        ["Balanced", "1× display points", "Retina 2×", "Retina · Metal (60 fps target)"],
        260,
        313,
        250,
    )
    if (HERE.parents[1] / "mac/Rails.dylib").is_file():
        quality.selectItemAtIndex_(3)
    text("FOLLOW AN EXISTING SESSION", 30, 370, 460, 11, True)
    entry = add(A.NSTextField.alloc().init(), 30, 401, 321, 26)
    entry.setPlaceholderString_("Codex session ID from /status")
    button("Follow Codex", 356, 393, 160, follow)
    button("Claude transcript…", 24, 441, 243, transcript)
    pack_button = button("Local artwork pack…", 273, 441, 243, pick_pack)
    text(
        "Replay works offline. Following a session never sends a prompt.",
        30,
        493,
        485,
        12,
    )
    mic_label = text("Microphone", 30, 537, 302, 13, True)

    def update_mic(request=False):
        status = microphone_status(request)
        mic_label.setStringValue_("Microphone  ·  " + status)
        if request and status in ("Denied", "Restricted", "No input device"):
            target = (
                "com.apple.Sound-Settings.extension?input"
                if status == "No input device"
                else "com.apple.preference.security?Privacy_Microphone"
            )
            A.NSWorkspace.sharedWorkspace().openURL_(
                A.NSURL.URLWithString_("x-apple.systempreferences:" + target)
            )

    button("Microphone…", 342, 527, 174, lambda: update_mic(True))
    update_mic()
    win.makeFirstResponder_(folder)


def refresh(key):
    from native import request

    data = request(sys.argv[1], "main:" + key)
    for name, view in fields.items():
        if name == "fps":
            view.setEnabled_(not data.get("metal"))
        choices = COMMON.get(name) or OPTIONS[name]
        if data[name] in choices:
            view.selectItemAtIndex_(choices.index(data[name]))
    status.setStringValue_(data["problem"] or data["performance"])


def settings():
    global status, fields
    window(
        "Agent Canvas Focus  ·  Live Studio"
        if sys.argv[2] == "studio"
        else "Agent Canvas Focus  ·  Settings",
        640,
        574,
    )
    from native import request

    data = request(sys.argv[1], "main:")
    fields = {}
    cols = [
        [
            ("style", "Theme"),
            ("layout", "Layout"),
            ("insight", "Activity"),
            ("energy", "Motion"),
            ("light", "Working light"),
            ("edge", "Border glyphs"),
            ("wordmark", "veRn"),
            ("detail", "veRn glyphs"),
            ("still", "Still frame"),
            ("fps", "CPU frame limit"),
            ("delay", "Auto fold"),
        ],
        [
            ("background", "Background"),
            ("inner", "Inner pattern"),
            ("react", "Action pulses"),
            ("placement", "veRn position"),
            ("arrangement", "veRn layout"),
            ("outer", "Outer line"),
            ("palette", "Palette"),
            ("mono", "Monochrome"),
            ("speed", "Speed"),
            ("strength", "Glow"),
        ],
    ]
    for col, items in enumerate(cols):
        x = 26 + col * 307
        text(["WORKSPACE", "LIVE STUDIO"][col], x, 15, 286, 12, True)
        for i, (name, label) in enumerate(items):
            y = 47 + i * 38
            text(label, x, y + 4, 122)
            values = COMMON.get(name) or OPTIONS[name]
            if name == "background" and not data["packed"]:
                values = values[:-1]
            titles = [
                ("On" if v else "Off") if type(v) == bool else str(v) for v in values
            ]
            if name == "delay":
                titles = ["12 sec", "4 sec", "30 sec", "Never"]
            control = popup(titles, x + 116, y, 168)
            fields[name] = bind(
                control, lambda v, k=name: refresh(f"set/{k}/{v.indexOfSelectedItem()}")
            )
    status = text("", 27, 474, 580, 13, True)
    button("Reset theme", 21, 509, 166, lambda: refresh("reset"))
    button("Keyboard guide", 191, 509, 170, lambda: refresh("?"))
    button("Done", 487, 509, 130, lambda: app.terminate_(None), True)
    refresh("")
    A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        1.0, handler, "tick:", None, True
    )


if len(sys.argv) == 1:
    chooser()
else:
    settings()
win.makeKeyAndOrderFront_(None)
app.activateIgnoringOtherApps_(True)
app.run()
