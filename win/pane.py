"""Borderless owned windows. Only the terminal widget accepts CLI input."""

import re

from branding import APP_NAME
from graphics import Artwork
from native import SHORTCUTS
from panels import PanelView
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter
from PySide6.QtWidgets import QWidget
from surface import click, draw

COLOR = re.compile(r"\x1b\[38;2;(\d+);(\d+);(\d+)m")
RUN = re.compile(r"[!-~]+|[^\x20-\x7e]")
LABELS = {
    "main": APP_NAME,
    "activity": APP_NAME + "  ·  Activity",
    "progress": APP_NAME + "  ·  Inside",
}


class TextLayer(QWidget):
    """Cache the read-only cell grid separately from the faster GL surface."""

    def paintEvent(self, event):
        if self.parent().overlay:
            with QPainter(self) as painter:
                painter.drawImage(0, 0, self.parent().overlay)


class Pane(QWidget):
    def __init__(self, workspace, name, parent=None):
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(LABELS[name])
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, parent is not None)
        self.setMouseTracking(True)
        self.host, self.name = workspace, name
        self.panel = PanelView() if name == "progress" else None
        self.terminal = None
        self.background = self.overlay = self.snapshot = self.drag = None
        self.grid = self.lines = None
        self.art = Artwork(self) if workspace.args.quality == "gl" else None
        self.text = TextLayer(self)
        self.text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def resizeEvent(self, event):
        self.text.setGeometry(self.rect())
        if self.art:
            self.art.setGeometry(self.rect())
        gutter = max(17, round(34 / self.devicePixelRatioF()))
        if self.terminal:
            self.terminal.view.setGeometry(self.rect().adjusted(gutter, gutter, -gutter, -gutter))
        self.grid = None

    def update_text(self, data):
        if self.terminal:
            return
        self.snapshot = self.panel.present(data) if self.panel else data
        if not self.grid:
            w, h = self.width(), self.height()
            pad = max(16, round(32 / self.devicePixelRatioF()))
            font = QFont("Consolas")
            font.setPixelSize(15 if self.name == "main" or w >= 540 else 13)
            metrics = QFontMetricsF(font)
            self.dx = metrics.horizontalAdvance("M")
            self.dy = round(metrics.height() + 1)
            cols = min(360, int((w - 2 * pad) / self.dx))
            rows = min(140, (h - 2 * pad) // self.dy)
            self.grid = cols, rows
            self.x0, self.y0 = (w - cols * self.dx) / 2, (h - rows * self.dy) / 2
            self.font_face = font
            self.ascent = metrics.ascent()
            self.lines = None
        lines = draw(self.name, self.snapshot, *self.grid, data["phase"])
        if lines == self.lines:
            return
        # Keep static rows in place. Re-shaping every fallback glyph in the
        # diagrams can otherwise take longer than a full animation frame.
        full = self.lines is None or len(self.lines) != len(lines)
        if full:
            dpr = self.devicePixelRatioF()
            self.overlay = QImage(self.size() * dpr, QImage.Format.Format_ARGB32_Premultiplied)
            self.overlay.setDevicePixelRatio(dpr)
            self.overlay.fill(Qt.GlobalColor.transparent)
        with QPainter(self.overlay) as painter:
            painter.setFont(self.font_face)
            for i, row in enumerate(lines):
                if not full and self.lines[i] == row:
                    continue
                top = self.y0 + i * self.dy
                strip = QRectF(0, top, self.width(), self.dy)
                painter.setClipRect(strip)
                if not full:
                    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
                    painter.fillRect(strip, Qt.GlobalColor.transparent)
                    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                    self.text.update(strip.toAlignedRect())
                painter.setPen(QColor(227, 237, 249))
                y = top + self.ascent
                x = self.x0
                # Use fixed cell positions for symbols in fallback fonts too.
                pieces = COLOR.split(row.removesuffix("\x1b[0m"))
                for j in range(0, len(pieces), 4):
                    if j:
                        painter.setPen(QColor(*map(int, pieces[j - 3 : j])))
                    for run in RUN.finditer(pieces[j]):
                        painter.drawText(QPointF(x + run.start() * self.dx, y), run.group())
                    x += self.dx * len(pieces[j])
        self.lines = lines
        if full:
            self.text.update()

    def frame(self, size, pixels):
        self.background = QImage(pixels, *size, size[0] * 4, QImage.Format.Format_RGBA8888)
        if self.art:
            self.art.hide()
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as painter:
            if self.background is None:
                painter.fillRect(self.rect(), QColor(3, 8, 17))
            else:
                painter.drawImage(self.rect(), self.background)

    def dispatch(self, key):
        if self.panel and self.grid:
            key = self.panel.route(key, self.snapshot, *self.grid)
        self.host.action(self.name, key)

    def event(self, event):
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Tab and self.panel:
            self.dispatch("\t")
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        mods = event.modifiers()
        ctrl_shift = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        if mods & ctrl_shift == ctrl_shift:
            key = chr(event.key()).lower() if event.key() < 128 else ""
            if key and key in SHORTCUTS + " ":
                self.dispatch(key)
                return
        if not self.terminal and not mods & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
        ):
            key = event.text().lower()
            if len(key) == 1:
                self.dispatch(key)
                return
        super().keyPressEvent(event)

    def pointer(self, point, button):
        if not self.snapshot or not self.grid:
            return
        x = int((point.x() - self.x0) // self.dx) + 1
        y = int((point.y() - self.y0) // self.dy) + 1
        raw = f"\x1b[<{button};{x};{y}M".encode()
        key = click(self.name, self.snapshot, *self.grid, raw)
        if key:
            self.dispatch(key)

    def wheelEvent(self, event):
        if event.angleDelta().y():
            self.pointer(event.position(), 64 if event.angleDelta().y() > 0 else 65)

    def grip(self, pos):
        if self.width() - pos.x() <= 18 and self.height() - pos.y() <= 18:
            return "size"
        if not self.rect().adjusted(15, 15, -15, -15).contains(pos.toPoint()):
            return "move"

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        kind = self.grip(event.position())
        if kind:
            self.drag = kind, event.globalPosition().toPoint(), QRect(self.host.area)
        elif self.terminal:
            self.terminal.view.setFocus()
        else:
            self.pointer(event.position(), 0)

    def mouseMoveEvent(self, event):
        if self.drag:
            kind, start, area = self.drag
            delta = event.globalPosition().toPoint() - start
            if kind == "size":
                self.host.arrange(
                    QRect(
                        area.x(),
                        area.y(),
                        max(690, area.width() + delta.x()),
                        max(415, area.height() + delta.y()),
                    )
                )
            else:
                self.host.arrange(area.translated(delta))
        else:
            shape = {"move": Qt.CursorShape.SizeAllCursor, "size": Qt.CursorShape.SizeFDiagCursor}
            self.setCursor(shape.get(self.grip(event.position()), Qt.CursorShape.ArrowCursor))

    def mouseReleaseEvent(self, event):
        self.drag = None

    def mouseDoubleClickEvent(self, event):
        if self.grip(event.position()) == "move":
            self.host.arrange(self.host.bounds)

    def closeEvent(self, event):
        if self.name == "main":
            if not self.host.finish():
                event.ignore()
        else:
            event.ignore()
            self.host.action(self.name, "q")
