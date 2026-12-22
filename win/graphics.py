"""Present the shared shaders directly in each window, without GPU readback."""

from collections import deque
from time import perf_counter

from gl_scene import Renderer
from PySide6.QtCore import Qt
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface


def presentation_time(now, deadline, interval):
    """Keep one regular presentation timeline for all three GL windows.

    Reserve half a frame for Qt to paint and swap. A late callback eats
    into that allowance. After a missed frame, rebase instead of queueing
    back-to-back updates to catch up.
    """
    return max(now, deadline + interval / 2)


def configure():
    # Avoid competing Qt Quick and OpenGL compositors on the terminal surface.
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setSwapInterval(0)  # Three top-level windows share one 60 Hz timer.
    QSurfaceFormat.setDefaultFormat(fmt)


class Artwork(QOpenGLWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.params = self.renderer = self.target = None
        self.problem = ""
        self.stamps = deque(maxlen=241)
        self.frameSwapped.connect(self.swapped)
        self.aboutToResize.connect(self.drop_target)

    def swapped(self):
        if self.params:
            self.stamps.append(perf_counter())

    def drop_target(self):
        self.target = None

    def initializeGL(self):
        try:
            import moderngl

            self.renderer = Renderer(moderngl.create_context(require=330))
            self.context().aboutToBeDestroyed.connect(self.release)
        except Exception as exc:
            self.problem = str(exc) or "OpenGL unavailable"

    def release(self):
        if self.renderer:
            self.makeCurrent()
            self.target = None
            self.renderer.close()
            self.renderer = None
            self.doneCurrent()

    def paintGL(self):
        if not self.renderer or not self.params or self.problem:
            return
        try:
            handle = self.defaultFramebufferObject()
            if self.target is None or self.target.glo != handle:
                self.target = self.renderer.ctx.detect_framebuffer(handle)
            self.params[:2] = self.target.size
            self.renderer.paint(self.target, self.params)
        except Exception as exc:
            self.problem = str(exc) or "OpenGL failed"
