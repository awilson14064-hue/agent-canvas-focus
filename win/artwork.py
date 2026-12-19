"""OpenGL 3.3 version of the Mac render passes. Only appearance data enters GL."""

import argparse
from array import array
import json
from pathlib import Path

import moderngl as gl

ROOT = Path(__file__).resolve().parents[1]


class Artwork:
    def __init__(self):
        ctx = self.ctx = gl.create_standalone_context(require=330)
        ctx.enable(gl.BLEND)
        ctx.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        self.passes = {}
        for name in ("rails", "letters", "field", "phi"):
            path = ROOT / "shaders" / name
            program = ctx.program(
                vertex_shader=path.with_suffix(".vert").read_text("utf-8"),
                fragment_shader=path.with_suffix(".frag").read_text("utf-8"),
            )
            self.passes[name] = ctx.vertex_array(program, [])
        self.atlas = ctx.texture((2048, 1024), 4, (ROOT / "mac/Letters.rgba").read_bytes())
        self.atlas.repeat_x = self.atlas.repeat_y = False
        self.atlas.use(0)
        self.passes["letters"].program["atlas"].value = 0
        self.buffers = {}

    def draw(self, params):
        p = array("f", params)
        size = int(p[0]), int(p[1])
        role = int(p[6])
        target = self.buffers.get(role)
        if target is None or target.size != size:
            if target:
                target.release()
            target = self.buffers[role] = self.ctx.simple_framebuffer(size, components=4)
        target.use()
        rgb = (8, 8, 8) if p[22] else (3, 8, 17)
        target.clear(*(n / 255 for n in rgb), 1)

        def draw_pass(name, instances, vertices=6):
            vao = self.passes[name]
            uniform = vao.program["p"]
            uniform.write(p[:uniform.array_length])
            vao.render(vertices=vertices, instances=instances)

        if p[32] < 2:
            if p[32] == 1:
                p[2] = 0
            if p[25] == 3:
                draw_pass("phi", 2048)
            else:
                draw_pass("field", 1024)
            p[2] = params[2]
        if p[28] != 7:
            draw_pass("letters", 30 if p[29] else 1)
        draw_pass("rails", 1, 24)
        return target.read(components=4, alignment=4)

    def close(self):
        for target in self.buffers.values():
            target.release()
        for vao in self.passes.values():
            vao.program.release()
            vao.release()
        self.atlas.release()
        self.ctx.release()


def capture():
    from PIL import Image

    parser = argparse.ArgumentParser(description="Render the fixed-clock Metal test cases on OpenGL")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    gpu = Artwork()
    try:
        for name, params in json.loads(args.manifest.read_text()).items():
            if Path(name).name != name or not name.endswith(".png"):
                raise ValueError("Invalid frame name")
            size = tuple(map(int, params[:2]))
            frame = Image.frombytes("RGBA", size, gpu.draw(params), "raw", "RGBA", 0, -1)
            frame.convert("RGB").save(args.output / name)
    finally:
        gpu.close()


if __name__ == "__main__":
    capture()
