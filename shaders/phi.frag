#version 330 core
// Premultiplied source over. See mac/Phi.metal, phiInk.
in vec2 uv;
in vec4 ink;
flat in float radius;
flat in int kind;
out vec4 color;

void main() {
    float coverage = 1.0;
    if (kind == 0) {
        coverage = clamp(radius + 0.5 - abs(uv.y), 0.0, 1.0);
    } else if (kind != 1) {
        float d = dot(uv, uv);
        float fall = clamp(1.0 - d, 0.0, 1.0);
        float core = kind == 2 ? fall : 0.2 + 0.8 * clamp(1.0 - 5.0*d, 0.0, 1.0);
        coverage = fall * fall * core;
    }
    color = ink * coverage;
}
