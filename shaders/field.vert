#version 330 core
// OpenGL port of mac/Field.metal. Coordinates follow the Metal top-left origin.
uniform float p[36];
#define saturate(x) clamp((x), 0.0, 1.0)
float light(float x){return 1/(1+x*x);}
float rail(float d,float w){float x=d/w,v=light(x);return .76*v*v+.24*light(x*.25);}
float wave(float s,float len,float spacing,float shift){
    return sin(s*6.2831853*max(1.,round(len/spacing))/len+shift);
}
vec2 signal_at(float s,float len,float t,float gap,float rate,float offset,float freq){
    float period=len/max(2.,2*round(len/(2*gap)));
    float x=(fract((s-rate*t+offset)/period+.5)-.5)*period;
    float w=wave(s,len,gap*1.8,-freq*t+gap*.15);
    float wake=light(x/(x>0?11.:58.))*(1-4*x*x/(period*period));
    return vec2((.76*light(x/3.6)+.63*wake)*(.93+.17*w+.065*sin(freq*1.79*t+gap)),w);
}
struct FieldOut {
    vec4 clip;
    float s, z, opacity;
    vec2 pulse, wave;
    vec3 lane, weight;
};
out FieldOut field;
FieldOut fieldVertex(int v, int instance) {
    const vec2 corners[6] = vec2[6](vec2(0,0),vec2(1,0),vec2(0,1),vec2(0,1),vec2(1,0),vec2(1,1));
    vec2 q = corners[v];
    int side = instance / 256;
    bool vertical = (side & 1) != 0;
    vec2 size = vec2(p[0],p[1]);
    float shorter = min(size.x,size.y);
    float scale = clamp(shorter / 720.,0.62,1.32);
    float margin = round(35. * scale);
    float depth = min(round(112. * scale),floor(shorter * .25) - margin);
    FieldOut vert;
    vert.lane = vert.weight = vec3(0.0);
    if (depth < 8.) {
        vert.clip = vec4(-2,-2,0,1);
        return vert;
    }

    float lengthPx = (vertical ? size.y : size.x) - 2. * margin;
    float x = (float(instance % 256) + q.x) * (lengthPx / 256.);
    float s = (x + margin) / scale - 36.;
    if (vertical) s += size.x / scale - 72. + 18. * 3.14159265359;
    float loop = 2. * ((size.x + size.y) / scale - 144.) + 72. * 3.14159265359;
    float t = p[32] == 1. ? 0. : p[2];
    // Reuse the rail signal so the inset lights track the outer swells.
    vec2 u = signal_at(s,loop,t,417,91,21,.86);
    vec2 w = signal_at(s,loop,t,589,58,202 + 7.5*sin(.65*t),.57);
    vert.pulse = vec2(u.x,w.x);
    vert.wave = vec2(u.y,w.y);
    vert.s = s;
    vert.opacity = float(saturate(min(x,lengthPx-x) / depth) * .24 * p[27] * p[8]);

    // Evaluate the moving curves at vertices. Keep fragments local to the
    // active bands and leave the central reading area entirely unshaded.
    float extent = .76;
    if (p[25] == 1.) {
        float lane = .24 + .18*sin(s*.012-.48*t) + .13*sin(s*.024-.27*t);
        float back = .35 - .26*sin(s*.018-.36*t);
        vert.lane = vec3(lane,back,lane+.095);
        extent = clamp(max(lane,back)+.31,.58,1.);
    } else if (p[25] == 2.) {
        vec3 turn = (2.*3.14159265359/422.)*s - .68*t +
                      vec3(0,1,2)*(2.*3.14159265359/3.);
        vert.lane = vec3(.31 + .265*sin(turn));
        vert.weight = vec3(.44 + .21*cos(turn));
        extent = .72;
    }
    float z = q.y * extent;
    vert.z = float(z);
    vec2 xy = margin + vec2(x,z*depth);
    if (vertical) xy = vec2(size.x-xy.y,xy.x);
    if (side >= 2) xy = size-xy;
    if (p[6] != 0.) xy.x = size.x-xy.x;
    vert.clip = vec4(xy/size*vec2(2,-2)+vec2(-1,1),0,1);
    return vert;
}


void main() {
    field = fieldVertex(gl_VertexID, gl_InstanceID);
    gl_Position = field.clip;
}
