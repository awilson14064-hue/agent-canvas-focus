"""Offscreen Linux EGL rendering. The context belongs to one worker thread."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
SHADERS = ROOT / "shaders"
ATLAS = ROOT / "mac/Letters.rgba"


class RenderError(RuntimeError):
    pass


def frame_size(rect):
    """Stay within Kitty's Linux private-frame limit, preserving aspect ratio."""
    w, h = rect[2:]
    scale = min(1, 8192 / max(w, h), (2097152 / (w*h)) ** 0.5)
    return max(1, int(w * scale)), max(1, int(h * scale))


def timed_parameters(params, size, dt):
    """Advance the three Mac clocks to the requested presentation timestamp."""
    p = list(params)
    p[:2] = size
    for clock, rate in ((2, 3), (4, 5), (30, 33)):
        p[clock] += dt * p[rate]
    return p


class Renderer:
    def __init__(self):
        import moderngl as gl

        self.ctx = ctx = gl.create_standalone_context(require=330, backend="egl")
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
            self.atlas.use(0)
            ctx.enable(gl.BLEND)
            ctx.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        except Exception:
            ctx.release()
            raise

    def draw(self, name, params, instances, vertices=6):
        uniform, vao = self.passes[name]
        uniform.value = params[:uniform.array_length]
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
        fb.use()
        fb.clear(3/255, 8/255, 17/255, 1)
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
        raw = fb.read(components=4)
        image = Image.frombytes("RGBA", size, raw, "raw", "RGBA", 0, -1)
        return size, image.tobytes()

    def close(self):
        self.ctx.release()


def start(stack):
    """Return a worker and renderer, or leave the existing CPU path intact."""
    import os
    from concurrent.futures import ThreadPoolExecutor

    if os.getenv("FOCUS_QUALITY") == "cpu" or not ATLAS.is_file():
        return None
    pool = stack.enter_context(ThreadPoolExecutor(max_workers=1, thread_name_prefix="EGL"))
    try:
        renderer = pool.submit(Renderer).result()
    except Exception as exc:
        print("Focus: using CPU artwork:", exc, file=sys.stderr)
        return None
    stack.callback(lambda: pool.submit(renderer.close).result())
    print("Focus OpenGL:", renderer.device, file=sys.stderr, flush=True)
    return pool, renderer
