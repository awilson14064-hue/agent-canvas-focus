"""Project picker and live controls for the Windows host."""

import json
import os
import tempfile
from pathlib import Path

from branding import APP_NAME, DESCRIPTION, ICON
from pack import LocalPack
from preferences import COMMON, OPTIONS, config_file
from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)
from terminal import executable

from public_feed import UUID

DARK = """
QDialog {background:#0b121f; color:#e3edf9; font: 14px 'Segoe UI'}
QLabel, QCheckBox {color:#dce7f6; font:14px 'Segoe UI'}
QLabel[heading=true] {color:#7be6dc; font:bold 12px 'Segoe UI'; padding-top:8px}
QPushButton, QLineEdit, QComboBox {background:#162436; color:#e3edf9; border:1px solid #314258;
  border-radius:6px; padding:7px 10px; font:14px 'Segoe UI'}
QPushButton:hover, QComboBox:hover {background:#21384d}
QPushButton:focus, QComboBox:focus, QLineEdit:focus {border-color:#76e6d9}
QPushButton:disabled {color:#8091a5}
QPushButton[primary=true] {background:#7be6dc; color:#081125; font-weight:bold}
QPushButton[primary=true]:hover {background:#a0f4ec}
QComboBox QAbstractItemView {color:#e3edf9; background:#122336; selection-background-color:#245663}
"""


class Form(QDialog):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setStyleSheet(DARK)
        self.setWindowTitle(title)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(25, 19, 25, 22)
        self.grid.setSpacing(10)

    def heading(self, title, row, col=0, span=2):
        label = QLabel(title)
        label.setProperty("heading", True)
        self.grid.addWidget(label, row, col, 1, span)

    def button(self, title, slot, row, col, span=1, primary=False):
        button = QPushButton(title)
        button.setProperty("primary", primary)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: slot())
        self.grid.addWidget(button, row, col, 1, span)
        return button


class Chooser(Form):
    def __init__(self, args):
        super().__init__(APP_NAME)
        self.args = args
        self.setMinimumWidth(548)
        self.remember = config_file().with_name("last-project.json")
        self.project = args.cwd or Path.home()
        if not args.cwd:
            try:
                saved = Path(json.loads(self.remember.read_bytes())["folder"])
                if saved.is_absolute() and saved.is_dir():
                    self.project = saved
            except (OSError, KeyError, TypeError, ValueError):
                pass
        header = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(QIcon(str(ICON)).pixmap(QSize(64, 64), self.devicePixelRatioF()))
        header.addWidget(icon)
        copy = QVBoxLayout()
        copy.setSpacing(2)
        title = QLabel(APP_NAME)
        title.setStyleSheet("color:#f2f6ff; font:600 26px 'Segoe UI'")
        copy.addWidget(title)
        subtitle = QLabel(DESCRIPTION)
        subtitle.setStyleSheet("color:#b5c8e1; font:15px 'Segoe UI'")
        copy.addWidget(subtitle)
        header.addLayout(copy, 1)
        self.grid.addLayout(header, 0, 0, 2, 4)
        self.heading("PROJECT FOLDER", 2)
        self.folder = self.button("", self.pick_folder, 3, 0, 4)
        self.show_folder()
        self.pin = QCheckBox("Keep both views beside the terminal")
        self.pin.setChecked(True)
        self.grid.addWidget(self.pin, 4, 0, 1, 4)
        self.updates = QCheckBox("Include filtered public updates from Codex")
        self.grid.addWidget(self.updates, 5, 0, 1, 4)
        for col, name, label in ((0, "codex", "Codex"), (2, "claude", "Claude Code")):
            exe = executable(name)
            self.button(
                "Start " + label if exe else label + " unavailable",
                lambda e=exe: self.launch(e),
                6,
                col,
                2,
                bool(exe and not col),
            ).setEnabled(bool(exe))
        self.button("Watch guided replay", lambda: self.launch(demo=True), 7, 0, 2)
        self.button("Open local shell", lambda: self.launch("powershell.exe"), 7, 2, 2)
        self.grid.addWidget(QLabel("Background resolution"), 8, 0, 1, 2)
        self.quality = QComboBox()
        self.quality.addItems(
            ["OpenGL  ·  60 fps target", "Balanced", "1× display points", "Native pixels"]
        )
        self.quality.setCurrentIndex(QUALITIES.index(args.quality))
        self.grid.addWidget(self.quality, 8, 2, 1, 2)
        self.heading("FOLLOW AN EXISTING SESSION", 9, 0, 4)
        self.ident = QLineEdit()
        self.ident.setPlaceholderText("Codex session ID from /status")
        self.grid.addWidget(self.ident, 10, 0, 1, 3)
        self.button("Follow Codex", self.follow, 10, 3)
        self.button("Claude transcript…", self.transcript, 11, 0, 2)
        self.pack = self.button("Local artwork pack…", self.pick_pack, 11, 2, 2)
        self.grid.addWidget(
            QLabel("Replay works offline. Following a session never sends a prompt."), 12, 0, 1, 4
        )
        self.button(
            "Microphone settings…",
            lambda: QDesktopServices.openUrl(QUrl("ms-settings:privacy-microphone")),
            13,
            0,
            2,
        )
        self.grid.addWidget(QLabel("Your agent handles voice input."), 13, 2, 1, 2)
        for i in (1, 2, 3):
            self.grid.setColumnStretch(i, 1 if i != 1 else 2)

    def show_folder(self):
        self.folder.setText(
            self.folder.fontMetrics().elidedText(str(self.project), Qt.TextElideMode.ElideLeft, 440)
        )
        self.folder.setToolTip(str(self.project))

    def pick_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Project folder", str(self.project))
        if path:
            self.project = Path(path)
            self.show_folder()
            try:
                self.remember.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    "w", dir=self.remember.parent, delete=False
                ) as out:
                    json.dump({"folder": path}, out)
                os.replace(out.name, self.remember)
            except OSError:
                QMessageBox.warning(self, APP_NAME, "Using this project for this run only.")

    def pick_pack(self):
        path = None
        if not self.args.pack:
            path, _ = QFileDialog.getOpenFileName(
                self, "Local artwork pack", "", "Manifest (*.json)"
            )
            if not path:
                return
            try:
                LocalPack(path)
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, APP_NAME, str(exc))
                return
        self.args.pack = path
        self.pack.setText("Remove pack" if path else "Local artwork pack…")

    def follow(self):
        ident = self.ident.text().strip().lower()
        if not UUID.fullmatch(ident):
            QMessageBox.warning(self, APP_NAME, "Enter the Codex session ID from /status.")
            return
        self.args.codex = ident
        self.launch()

    def transcript(self):
        path, _ = QFileDialog.getOpenFileName(self, "Claude transcript", "", "Transcript (*.jsonl)")
        if path:
            self.args.claude = path
            self.launch()

    def launch(self, program=None, demo=False):
        if program and not self.project.is_dir():
            QMessageBox.warning(self, APP_NAME, "Choose an existing project folder.")
            return
        args = self.args
        args.program = [program] if program else None
        args.watch, args.demo = not program, demo
        args.cwd, args.hold = self.project, not program or self.pin.isChecked()
        args.public_updates = self.updates.isChecked()
        args.quality = QUALITIES[self.quality.currentIndex()]
        self.accept()


QUALITIES = ("gl", "balanced", "1x", "native")
FIELDS = [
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


class Studio(Form):
    def __init__(self, host, mode):
        title = "Live Studio" if mode == "studio" else "Settings"
        super().__init__(APP_NAME + "  ·  " + title, host.main)
        self.host = host
        self.controls = {}
        for i, group in enumerate(FIELDS):
            col = i * 2
            self.heading(("WORKSPACE", "LIVE STUDIO")[i], 0, col)
            for row, (name, label) in enumerate(group, 1):
                self.grid.addWidget(QLabel(label), row, col)
                box = self.controls[name] = QComboBox()
                for value in COMMON.get(name) or OPTIONS[name]:
                    if value == "Pack" and not host.pack:
                        continue
                    text = ("On" if value else "Off") if type(value) is bool else str(value)
                    if name == "delay":
                        text = f"{value} sec" if value else "Never"
                    box.addItem(text, value)
                box.activated.connect(lambda n, k=name: self.change(f"set/{k}/{n}"))
                self.grid.addWidget(box, row, col + 1)
        self.status = QLabel()
        self.grid.addWidget(self.status, 12, 0, 1, 4)
        self.button("Reset theme", lambda: self.change("reset"), 13, 0)
        self.button("Keyboard guide", lambda: self.change("?"), 13, 1)
        self.button("Done", self.accept, 13, 3, primary=True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(700)
        self.refresh()
        self.setMinimumWidth(600)

    def change(self, key):
        self.host.action("main", key)
        self.refresh()

    def refresh(self):
        for name, box in self.controls.items():
            box.setCurrentIndex(box.findData(getattr(self.host.session, name)))
        self.controls["fps"].setEnabled(not self.host.accelerated)
        self.status.setText(self.host.session.prefs.problem or self.host.performance())
