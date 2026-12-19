// Phi. Six vertices per instance, 2048 instances, premultiplied source over.
// All paths use pixel coordinates relative to the center. Only narrow strips,
// folded triangles and local light spots reach the fragment stage.
#include <metal_stdlib>
using namespace metal;

constant float phiTau = 6.28318530718f;
constant float phiStep = 2.39996322973f; // Golden angle, radians
constant float phiRatio = 1.61803398875f;

struct PhiOut {
    float4 clip [[position]];
    float2 uv;
    half4 ink;
    half radius [[flat]];
    uint kind [[flat]];
};

inline float2 phiUnit(float angle) {
    return float2(cos(angle), sin(angle));
}

inline float2 phiPerp(float2 u) { return float2(-u.y,u.x); }

inline PhiOut phiPoint(float2 xy, float2 inv, float2 uv, half3 ink,
                       float opacity, uint kind, half radius) {
    PhiOut o;
    o.clip = float4(xy * inv, 0.f, 1.f);
    o.uv = uv;
    o.ink = half4(ink,1.h) * half(saturate(opacity));
    o.radius = radius;
    o.kind = kind;
    return o;
}

// uv.y is the signed transverse distance in physical pixels.
inline PhiOut phiLine(float2 a, float2 b, float2 inv, float2 q,
                      half3 ink, float power, float width) {
    float2 d = b-a;
    float2 along = d * rsqrt(max(dot(d,d),0.00001f));
    float y = (2.f*q.y-1.f)*(0.5f*width+0.9f);
    float2 pos = mix(a,b,q.x) + phiPerp(along)*y + along*(q.x-0.5f)*0.65f;
    return phiPoint(pos,inv,float2(q.x,y),ink,power,0,half(width*0.5f));
}

inline PhiOut phiSpark(float2 pivot, float2 inv, float2 q, half3 ink,
                       float power, float extent, uint kind) {
    float2 local = 2.f*q-1.f;
    return phiPoint(pivot + local*extent, inv, local, ink, power, kind, 0.h);
}

vertex PhiOut phiVertex(uint v [[vertex_id]], uint id [[instance_id]],
                        constant float *p [[buffer(0)]]) {
    const float2 corners[6] = {{0,0},{1,0},{0,1},{0,1},{1,0},{1,1}};
    float2 q = corners[v];
    float2 size = float2(p[0],p[1]);
    float2 inv = 2.f/size;
    float R = min(size.x,size.y)*0.439f;
    float px = clamp(R/495.f,0.8f,1.65f);
    float t = p[2];
    float role = p[6];
    float origin = phiStep*role;
    float gain = clamp(p[27],0.f,2.f)*(role==0.f ? 1.f : 0.72f);
    half3 A = half3(p[9],p[10],p[11])/255.h;
    half3 B = half3(p[12],p[13],p[14])/255.h;
    half3 ice = mix(A,B,0.35h)*0.68h+0.32h;

    // 26 moving hinge lights + 26 plates of 14 facets, seams and pins.
    if (id<26 || (id>=1213 && id<1577)) {
        uint n = id<26 ? id : (id-1213)/14;
        uint part = id<26 ? 14 : (id-1213)%14;
        int band = n<5 ? 0 : n<13 ? 1 : 2;
        float count = band==0 ? 5.f : band==1 ? 8.f : 13.f;
        float k = float(n)-(band==0 ? 0.f : band==1 ? 5.f : 13.f);
        float turn = phiTau*k/count;
        float sign = band==1 ? -1.f : 1.f;
        // Phase cascades around the hub in waves. The two faces share a real
        // spine. Folding shortens their projections as the ridge rises.
        float beat = t*phiTau/(count+8.f)+turn*2.f+origin+band*phiStep;
        float opening = smoothstep(-0.87f,0.91f,cos(beat));
        float bearing = turn + origin + sign*t*0.093f*8.f/count
                      + 0.21f*sin(beat*0.5f+turn);
        float2 axis = phiUnit(bearing);
        float2 arm = phiUnit(bearing+sign*(0.56f-0.68f*opening));
        float2 blade = phiPerp(arm);
        float r = band==0 ? 0.315f : band==1 ? 0.512f : 0.717f;
        float2 pin = axis*R*(r+0.032f*sin(beat));
        float reach = R*(band==0 ? 0.208f : band==1 ? 0.199f : 0.195f);
        float lift = 1.33f-1.16f*opening;
        float2 tip = pin + arm*reach*(0.72f+0.28f*opening);
        float2 ridge = mix(pin,tip,0.418f);
        float spread = reach*0.59f*cos(lift);
        float2 left = ridge + blade*spread;
        float2 right = ridge - blade*spread;
        float sheen = 0.5f+0.5f*cos(beat-0.83f);
        float energy = gain*(0.56f+0.44f*sheen);
        half3 primary = mix(A,B,half(0.5f+0.44f*sin(turn+band+0.16f*t)));
        if(part==14)
            return phiSpark(pin,inv,q,primary,energy*0.118f,R*0.13f,2);
        if(part==0) {
            // Two separate triangle faces meet on the same hinge.
            float2 pts[6] = {pin,tip,left,tip,pin,right};
            bool sunny = v<3;
            float weight = sunny ? 0.047f+0.052f*sin(lift) : 0.026f+0.02f*opening;
            half3 hue = sunny ? primary : mix(primary,B,0.58h);
            float fall = (v==1 || v==3) ? 0.38f : 1.f;
            return phiPoint(pts[v],inv,q,hue,energy*weight*fall,1,0.h);
        }
        if(part<=5) {
            float2 edge[6] = {pin,left,tip,right,pin,tip};
            return phiLine(edge[part-1],edge[part],inv,q,part==5 ? ice : primary,
                           energy*(part==5 ? 0.163f : 0.25f),px);
        }
        if(part<=9) {
            float2 wing = (part&1) ? left : right;
            float2 from = part<=7 ? pin : tip;
            float2 end = mix(wing,ridge,0.382f);
            return phiLine(mix(from,end,0.15f),end,inv,q,primary,
                           0.18f*energy*opening,0.81f*px);
        }
        if(part==10 || part==11)
            return phiSpark(part==10 ? pin : tip,inv,q,ice,energy*0.49f,
                            px*(part==10 ? 4.25f : 2.62f),3);
        // A telescoping tab pivots out of the point and unlocks at full reach.
        float2 shoulder = tip+arm*reach*0.078f;
        float2 pivot = shoulder+arm*reach*(0.035f+0.109f*opening);
        float2 foot = shoulder+blade*((part==12 ? 1.f : -1.f)*spread*0.23f);
        return phiLine(foot,pivot,inv,q,primary,0.31f*energy,px);
    }

    // 19 equal-radius circles on a hexagonal lattice. Their centers move
    // between an exact Flower of Life and separated, interlocking orbits.
    if(id<938) {
        uint ring=(id-26)/48;
        float phase=float((id-26)%48)/48.f;
        float rot=origin-0.044f*t;
        float orbit=0.f;
        if(ring>0 && ring<=6) {
            orbit=1.f;
            rot+=float(ring-1)*phiTau/6.f;
        } else if(ring>6) {
            orbit=((ring-7)&1) ? 1.73205081f : 2.f;
            rot+=float(ring-7)*phiTau/12.f;
        }
        float spread=0.5f-0.5f*cos(phiTau*t/21.f);
        float radius=R*(0.274f-0.028f*spread);
        float2 center=phiUnit(rot)*orbit*R*(0.274f+0.042f*spread);
        float angle=phase*phiTau+rot;
        float2 a=center+phiUnit(angle)*radius;
        float2 b=center+phiUnit(angle+phiTau/48.f)*radius;
        float mask=smoothstep(R*0.17f,R*0.4f,length(a));
        float shimmer=0.5f+0.5f*cos(2.f*angle+rot-t*0.55f);
        half3 dye=mix(B,A,half(0.5f+0.42f*cos(rot)));
        return phiLine(a,b,inv,q,dye,gain*mask*(0.063f+0.097f*shimmer),px*0.88f);
    }

    // A golden spiral grows by phi per quarter-turn. Five arms with 55
    // sections each, followed by five brighter terminal rivets.
    if(id<1213 || id>=2043) {
        uint n=id>=2043 ? id-2043 : (id-938)/55;
        float f=id>=2043 ? 1.f : float((id-938)%55)/55.f;
        float rotation=float(n)*phiTau/5.f+origin+0.055f*t;
        float sweep=0.84f+0.16f*cos(t*phiTau/13.f+rotation);
        float angle=f*phiTau*0.72f*sweep;
        float dr=phiTau*0.72f*sweep/55.f;
        float radius=R*0.222f*pow(phiRatio,angle*4.f/phiTau);
        float2 a=phiUnit(rotation+angle)*radius;
        float2 b=phiUnit(rotation+angle+dr)*radius*pow(phiRatio,dr*4.f/phiTau);
        half3 dye=mix(A,B,half(f));
        float h=0.5f+0.5f*cos(f*phiTau-t*0.74f+rotation);
        if(id>=2043)return phiSpark(a,inv,q,dye,0.47f*gain,px*5.5f,3);
        return phiLine(a,b,inv,q,dye,gain*(0.065f+0.18f*h*h)*f,px*1.18f);
    }

    // Outer engraved ring and 89 index cuts. Every thirteenth notch opens.
    if(id<1755) {
        uint n=(id-1577)%89;
        float a=float(n)*phiTau/89.f+origin-0.027f*t;
        float2 ray=phiUnit(a);
        float glow=pow(0.5f+0.5f*cos(5.f*a-0.76f*t),4.f);
        if(id<1666) {
            float len=(n%13==0 ? 0.043f : 0.014f)+0.019f*glow;
            return phiLine(ray*R*0.959f,ray*R*(0.959f+len),inv,q,ice,
                           gain*(0.127f+0.2f*glow),px*1.3f);
        }
        return phiLine(ray*R*0.945f,phiUnit(a+phiTau/89.f)*R*0.945f,
                       inv,q,A,gain*(0.096f+0.155f*glow),px);
    }

    // A thin counter-rotating 55-link belt. The inner 34-step offset is
    // co-prime to 55 and distributes the glints without a hard wrap seam.
    if(id<1865) {
        uint n=(id-1755)%55;
        float a=float(n)*phiTau/55.f+origin+0.065f*t;
        float wave=0.5f+0.5f*cos(float((n*34)%55)*phiTau/55.f+t*0.84f);
        float2 from=phiUnit(a)*R*0.649f;
        float2 to=phiUnit(a+phiTau/55.f)*R*0.649f;
        float2 pivot=phiUnit(a+0.5f*phiTau/55.f)*R*(0.664f+wave*0.027f);
        return phiLine(id<1810 ? from : to,pivot,inv,q,B,
                       gain*(0.082f+0.126f*wave),0.9f*px);
    }

    // Phyllotaxis. Every seed follows the golden angle. Its faint shaft
    // traces the next 21st seed in the same spiral family.
    uint n=(id-1865)%89;
    float a=float(n)*phiStep+origin+0.037f*t;
    float glow=0.5f+0.5f*cos(t*0.92f+float(n)*0.38f);
    float r=sqrt((float(n)+8.f)/97.f);
    float2 pos=phiUnit(a)*R*(0.88f*r+0.024f*glow);
    half3 dye=mix(A,B,half(r));
    if(id<1954) {
        float2 next=phiUnit(a+21.f*phiStep)*R*(0.88f*sqrt((float(n)+29.f)/97.f));
        return phiLine(pos,mix(pos,next,0.18f+0.43f*glow),inv,q,dye,gain*0.12f*glow,0.82f*px);
    }
    return phiSpark(pos,inv,q,dye,gain*(0.13f+0.28f*glow),px*(1.9f+1.5f*glow),3);
}

fragment half4 phiInk(PhiOut i [[stage_in]]) {
    if(i.kind==0) {
        return i.ink*saturate(i.radius+0.5h-half(abs(i.uv.y)));
    }
    if(i.kind==1)return i.ink;
    half d=half(dot(i.uv,i.uv));
    half fall=saturate(1.h-d);
    half core=(i.kind==2) ? fall*fall*fall : fall*fall*(0.2h+0.8h*saturate(1.h-5.h*d));
    return i.ink*core;
}
