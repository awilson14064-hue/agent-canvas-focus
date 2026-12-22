"""Common OpenGL passes for Linux EGL, Windows and frame tests."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHADERS = ROOT / "shaders"
ATLAS = ROOT / "mac/Letters.rgba"


def timed_parameters(params, size, dt):
    """Advance the three Mac clocks to the requested presentation timestamp."""
    p = list(params)
    p[:2] = size
    for clock, rate in ((2, 3), (4, 5), (30, 33)):
        p[clock] += dt * p[rate]
    return p


class RenderError(RuntimeError):
    pass


class Renderer:
    def __init__(self, ctx=None):
        import moderngl as gl

        if ctx is None:
            backend = {"backend": "egl"} if sys.platform.startswith("linux") else {}
            ctx = gl.create_standalone_context(require=330, **backend)
        self.ctx = ctx
        self.device = ctx.info["GL_RENDERER"]
        self.buffers = {}
        self.passes = {}
        try:
            for name in ("rails", "letters", "phi", "field"):
                program = ctx.program(
                    vertex_shader=(SHADERS / (name + ".vert")).read_text(),
                    fragment_shader=(SHADERS / (name + ".frag")).read_text(),
                )
                self.passes[name] = (program["p"], ctx.vertex_array(program, []))
            self.atlas = ctx.texture((2048, 1024), 4, ATLAS.read_bytes())
            self.atlas.repeat_x = self.atlas.repeat_y = False
            self.atlas.filter = gl.LINEAR, gl.LINEAR
            self.passes["letters"][1].program["atlas"].value = 0
        except Exception:
            ctx.release()
            raise

    def draw(self, name, params, instances, vertices=6):
        uniform, vao = self.passes[name]
        uniform.value = params[: uniform.array_length]
        vao.render(vertices=vertices, instances=instances)

    def render(self, params):
        """Return top-down opaque RGBA, in the same format as prepare_pixels."""
        try:
            return self._frame(params)
        except Exception as exc:
            raise RenderError(str(exc)) from exc

    def _frame(self, params):
        from PIL import Image

        size = tuple(map(int, params[:2]))
        role = params[6]
        fb = self.buffers.get(role)
        if fb is None or fb.size != size:
            if fb is not None:
                fb.release()
            fb = self.ctx.simple_framebuffer(size, components=4)
            self.buffers[role] = fb
        self.paint(fb, params)
        raw = fb.read(components=4)
        image = Image.frombytes("RGBA", size, raw, "raw", "RGBA", 0, -1)
        return size, image.tobytes()

    def paint(self, fb, params):
        """Use the current GL context, including a Qt-owned framebuffer."""
        import moderngl as gl

        fb.use()
        self.ctx.enable_only(gl.BLEND)
        self.ctx.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        self.atlas.use(0)
        fb.clear(3 / 255, 8 / 255, 17 / 255, 1)
        if params[32] < 2:
            field = params.copy()
            if params[32] == 1:
                field[2] = 0
            if params[25] == 3:
                self.draw("phi", field, 2048)
            else:
                self.draw("field", field, 1024)
        if params[28] != 7:
            self.draw("letters", params, 1 if params[29] == 0 else 30)
        self.draw("rails", params, 1, vertices=24)

    def close(self):
        self.ctx.release()
