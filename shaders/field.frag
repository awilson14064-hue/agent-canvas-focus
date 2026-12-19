#version 330 core
// OpenGL port of mac/Field.metal. Coordinates follow the Metal top-left origin.
uniform float p[36];
#define saturate(x) clamp((x), 0.0, 1.0)
struct FieldOut {
    vec4 clip;
    float s, z, opacity;
    vec2 pulse, wave;
    vec3 lane, weight;
};
in FieldOut field;
float fieldGlow(float x) { return 1./(1.+x*x); }

vec4 fieldInk() {
    float z = field.z;
    vec2 ink;
    if (p[25] == 0.) {
        // Preserve the sharp return bends and pin positions at any scale.
        float gap = float(abs(fract(field.s/312.)-.5)*312.);
        float lane = .14 + clamp((gap-66.)/110.,0.,.31);
        float via = fieldGlow((z-.62)*28.)*fieldGlow((gap-50.)/3.5);
        ink.x = fieldGlow((z-lane)*76.)*(.39+.22*field.pulse.x)+via;
        ink.y = .27*fieldGlow((z-lane-.065)*95.)
              + .58*fieldGlow((z-.62)*74.)*float(gap < 50.);
    } else if (p[25] == 1.) {
        vec3 d = z-field.lane;
        ink.x = .31*fieldGlow(d.x*24.) + .16*fieldGlow(d.x*8.);
        ink.y = .36*fieldGlow(d.y*34.) + .28*fieldGlow(d.z*51.);
    } else {
        vec3 d = (z-field.lane)*60.;
        vec3 fiber = field.weight/(1.+d*d);
        vec3 tint = vec3(.95,.06,.54);
        ink = vec2(dot(fiber,tint),dot(fiber,1.-tint));
    }
    ink *= 1. + .16*field.wave + vec2(.25,.28)*field.pulse;
    ink += field.pulse * vec2(.092*fieldGlow((z-.19)*6.),
                            .085*fieldGlow((z-.25)*5.));
    float fade = saturate(z*18.)*pow(saturate(1.-z),1.35);
    // Premultiplied ink. Bound the attenuation even at maximum strength.
    ink *= min(field.opacity*fade,.15/max(.001,ink.x+ink.y));
    vec3 rgb = vec3(p[9],p[10],p[11])*ink.x + vec3(p[12],p[13],p[14])*ink.y;
    return vec4(rgb/255.,ink.x+ink.y);
}


out vec4 color;
void main() { color = fieldInk(); }
