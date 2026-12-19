#include <metal_stdlib>
using namespace metal;

// The three inset ribbons from shell_art.field. Draw 256 adjacent quads
// per side, six vertices each. Adjacent endpoints use the same sample,
// including on the opposite (rotated) copy of each strip.
struct FieldOut {
    float4 clip [[position]];
    float s;
    half z, opacity;
    half2 pulse, wave;
    half3 lane, weight;
};

vertex FieldOut fieldVertex(uint v [[vertex_id]], uint instance [[instance_id]],
                            constant float *p [[buffer(0)]]) {
    const float2 corners[6] = {{0,0},{1,0},{0,1},{0,1},{1,0},{1,1}};
    float2 q = corners[v];
    uint side = instance / 256;
    bool vertical = (side & 1) != 0;
    float2 size = float2(p[0],p[1]);
    float shorter = min(size.x,size.y);
    float scale = clamp(shorter / 720.f,0.62f,1.32f);
    float margin = round(35.f * scale);
    float depth = min(round(112.f * scale),floor(shorter * .25f) - margin);
    FieldOut out = {};
    if (depth < 8.f) {
        out.clip = float4(-2,-2,0,1);
        return out;
    }

    float lengthPx = (vertical ? size.y : size.x) - 2.f * margin;
    float x = (float(instance % 256) + q.x) * (lengthPx / 256.f);
    float s = (x + margin) / scale - 36.f;
    if (vertical) s += size.x / scale - 72.f + 18.f * M_PI_F;
    float loop = 2.f * ((size.x + size.y) / scale - 144.f) + 72.f * M_PI_F;
    float t = p[32] == 1.f ? 0.f : p[2];
    // Reuse the rail signal so the inset lights track the outer swells.
    float2 u = signal_at(s,loop,t,417,91,21,.86);
    float2 w = signal_at(s,loop,t,589,58,202 + 7.5*sin(.65*t),.57);
    out.pulse = half2(u.x,w.x);
    out.wave = half2(u.y,w.y);
    out.s = s;
    out.opacity = half(saturate(min(x,lengthPx-x) / depth) * .24f * p[27] * p[8]);

    // Evaluate the moving curves at vertices. Keep fragments local to the
    // active bands and leave the central reading area entirely unshaded.
    float extent = .76f;
    if (p[25] == 1.f) {
        float lane = .24f + .18f*sin(s*.012f-.48f*t) + .13f*sin(s*.024f-.27f*t);
        float back = .35f - .26f*sin(s*.018f-.36f*t);
        out.lane = half3(lane,back,lane+.095f);
        extent = clamp(max(lane,back)+.31f,.58f,1.f);
    } else if (p[25] == 2.f) {
        float3 turn = (2.f*M_PI_F/422.f)*s - .68f*t +
                      float3(0,1,2)*(2.f*M_PI_F/3.f);
        out.lane = half3(.31f + .265f*sin(turn));
        out.weight = half3(.44f + .21f*cos(turn));
        extent = .72f;
    }
    float z = q.y * extent;
    out.z = half(z);
    float2 xy = margin + float2(x,z*depth);
    if (vertical) xy = float2(size.x-xy.y,xy.x);
    if (side >= 2) xy = size-xy;
    if (p[6] != 0.f) xy.x = size.x-xy.x;
    out.clip = float4(xy/size*float2(2,-2)+float2(-1,1),0,1);
    return out;
}

inline half fieldGlow(half x) { return 1.h/(1.h+x*x); }

fragment half4 fieldInk(FieldOut in [[stage_in]], constant float *p [[buffer(0)]]) {
    half z = in.z;
    half2 ink;
    if (p[25] == 0.f) {
        // Preserve the sharp return bends and pin positions at any scale.
        half gap = half(abs(fract(in.s/312.f)-.5f)*312.f);
        half lane = .14h + clamp((gap-66.h)/110.h,0.h,.31h);
        half via = fieldGlow((z-.62h)*28.h)*fieldGlow((gap-50.h)/3.5h);
        ink.x = fieldGlow((z-lane)*76.h)*(.39h+.22h*in.pulse.x)+via;
        ink.y = .27h*fieldGlow((z-lane-.065h)*95.h)
              + .58h*fieldGlow((z-.62h)*74.h)*(gap < 50.h);
    } else if (p[25] == 1.f) {
        half3 d = z-in.lane;
        ink.x = .31h*fieldGlow(d.x*24.h) + .16h*fieldGlow(d.x*8.h);
        ink.y = .36h*fieldGlow(d.y*34.h) + .28h*fieldGlow(d.z*51.h);
    } else {
        half3 d = (z-in.lane)*60.h;
        half3 fiber = in.weight/(1.h+d*d);
        half3 tint = half3(.95h,.06h,.54h);
        ink = half2(dot(fiber,tint),dot(fiber,1.h-tint));
    }
    ink *= 1.h + .16h*in.wave + half2(.25h,.28h)*in.pulse;
    ink += in.pulse * half2(.092h*fieldGlow((z-.19h)*6.h),
                            .085h*fieldGlow((z-.25h)*5.h));
    half fade = saturate(z*18.h)*pow(saturate(1.h-z),1.35h);
    // Premultiplied ink. Bound the attenuation even at maximum strength.
    ink *= min(in.opacity*fade,.15h/max(.001h,ink.x+ink.y));
    half3 rgb = half3(p[9],p[10],p[11])*ink.x + half3(p[12],p[13],p[14])*ink.y;
    return half4(rgb/255.h,ink.x+ink.y);
}
