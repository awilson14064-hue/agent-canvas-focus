#version 330 core
// Phi. Six vertices per instance, 2048 instances, premultiplied source over.
// All paths use pixel coordinates relative to the center. Only narrow strips,
// folded triangles and local light spots reach the fragment stage.
uniform float p[36];
out vec2 uv;
out vec4 ink;
flat out float radius;
flat out int kind;

const float phiTau = 6.28318530718;
const float phiStep = 2.39996322973; // Golden angle, radians
const float phiRatio = 1.61803398875;

struct PhiOut {
    vec4 clip;
    vec2 uv;
    vec4 ink;
    float radius;
    int kind;
};

vec2 phiUnit(float angle) {
    return vec2(cos(angle), sin(angle));
}

vec2 phiPerp(vec2 u) { return vec2(-u.y,u.x); }

PhiOut phiPoint(vec2 xy, vec2 inv, vec2 uv, vec3 ink,
                       float opacity, int kind, float radius) {
    PhiOut o;
    o.clip = vec4(xy * inv, 0., 1.);
    o.uv = uv;
    o.ink = vec4(ink,1.) * float(clamp(opacity,0.0,1.0));
    o.radius = radius;
    o.kind = kind;
    return o;
}

// uv.y is the signed transverse distance in physical pixels.
PhiOut phiLine(vec2 a, vec2 b, vec2 inv, vec2 q,
                      vec3 ink, float power, float width) {
    vec2 d = b-a;
    vec2 along = d * inversesqrt(max(dot(d,d),0.00001));
    float y = (2.*q.y-1.)*(0.5*width+0.9);
    vec2 pos = mix(a,b,q.x) + phiPerp(along)*y + along*(q.x-0.5)*0.65;
    return phiPoint(pos,inv,vec2(q.x,y),ink,power,0,float(width*0.5));
}

PhiOut phiSpark(vec2 pivot, vec2 inv, vec2 q, vec3 ink,
                       float power, float extent, int kind) {
    vec2 local = 2.*q-1.;
    return phiPoint(pivot + local*extent, inv, local, ink, power, kind, 0.);
}

PhiOut phiVertex(int v, int id) {
    const vec2 corners[6] = vec2[6](vec2(0,0),vec2(1,0),vec2(0,1),
                                    vec2(0,1),vec2(1,0),vec2(1,1));
    vec2 q = corners[v];
    vec2 size = vec2(p[0],p[1]);
    vec2 inv = 2./size;
    float R = min(size.x,size.y)*0.439;
    float px = clamp(R/495.,0.8,1.65);
    float t = p[2];
    float role = p[6];
    float origin = phiStep*role;
    float gain = clamp(p[27],0.,2.)*(role==0. ? 1. : 0.72);
    vec3 A = vec3(p[9],p[10],p[11])/255.;
    vec3 B = vec3(p[12],p[13],p[14])/255.;
    vec3 ice = mix(A,B,0.35)*0.68+0.32;

    // 26 moving hinge lights + 26 plates of 14 facets, seams and pins.
    if (id<26 || (id>=1213 && id<1577)) {
        int n = id<26 ? id : (id-1213)/14;
        int part = id<26 ? 14 : (id-1213)%14;
        int band = n<5 ? 0 : n<13 ? 1 : 2;
        float count = band==0 ? 5. : band==1 ? 8. : 13.;
        float k = float(n)-(band==0 ? 0. : band==1 ? 5. : 13.);
        float turn = phiTau*k/count;
        float direction = band==1 ? -1. : 1.;
        // Phase cascades around the hub in waves. The two faces share a real
        // spine. Folding shortens their projections as the ridge rises.
        float beat = t*phiTau/(count+8.)+turn*2.+origin+band*phiStep;
        float opening = smoothstep(-0.87,0.91,cos(beat));
        float bearing = turn + origin + direction*t*0.093*8./count
                      + 0.21*sin(beat*0.5+turn);
        vec2 axis = phiUnit(bearing);
        vec2 arm = phiUnit(bearing+direction*(0.56-0.68*opening));
        vec2 blade = phiPerp(arm);
        float r = band==0 ? 0.315 : band==1 ? 0.512 : 0.717;
        vec2 pin = axis*R*(r+0.032*sin(beat));
        float reach = R*(band==0 ? 0.208 : band==1 ? 0.199 : 0.195);
        float lift = 1.33-1.16*opening;
        vec2 tip = pin + arm*reach*(0.72+0.28*opening);
        vec2 ridge = mix(pin,tip,0.418);
        float spread = reach*0.59*cos(lift);
        vec2 left = ridge + blade*spread;
        vec2 right = ridge - blade*spread;
        float sheen = 0.5+0.5*cos(beat-0.83);
        float energy = gain*(0.56+0.44*sheen);
        vec3 primary = mix(A,B,float(0.5+0.44*sin(turn+band+0.16*t)));
        if(part==14)
            return phiSpark(pin,inv,q,primary,energy*0.118,R*0.13,2);
        if(part==0) {
            // Two separate triangle faces meet on the same hinge.
            vec2 pts[6] = vec2[6](pin,tip,left,tip,pin,right);
            bool sunny = v<3;
            float weight = sunny ? 0.047+0.052*sin(lift) : 0.026+0.02*opening;
            vec3 hue = sunny ? primary : mix(primary,B,0.58);
            float fall = (v==1 || v==3) ? 0.38 : 1.;
            return phiPoint(pts[v],inv,q,hue,energy*weight*fall,1,0.);
        }
        if(part<=5) {
            vec2 edge[6] = vec2[6](pin,left,tip,right,pin,tip);
            return phiLine(edge[part-1],edge[part],inv,q,part==5 ? ice : primary,
                           energy*(part==5 ? 0.163 : 0.25),px);
        }
        if(part<=9) {
            vec2 wing = (part&1)!=0 ? left : right;
            vec2 from = part<=7 ? pin : tip;
            vec2 end = mix(wing,ridge,0.382);
            return phiLine(mix(from,end,0.15),end,inv,q,primary,
                           0.18*energy*opening,0.81*px);
        }
        if(part==10 || part==11)
            return phiSpark(part==10 ? pin : tip,inv,q,ice,energy*0.49,
                            px*(part==10 ? 4.25 : 2.62),3);
        // A telescoping tab pivots out of the point and unlocks at full reach.
        vec2 shoulder = tip+arm*reach*0.078;
        vec2 pivot = shoulder+arm*reach*(0.035+0.109*opening);
        vec2 foot = shoulder+blade*((part==12 ? 1. : -1.)*spread*0.23);
        return phiLine(foot,pivot,inv,q,primary,0.31*energy,px);
    }

    // 19 equal-radius circles on a hexagonal lattice. Their centers move
    // between an exact Flower of Life and separated, interlocking orbits.
    if(id<938) {
        int ring=(id-26)/48;
        float phase=float((id-26)%48)/48.;
        float rot=origin-0.044*t;
        float orbit=0.;
        if(ring>0 && ring<=6) {
            orbit=1.;
            rot+=float(ring-1)*phiTau/6.;
        } else if(ring>6) {
            orbit=((ring-7)&1)!=0 ? 1.73205081 : 2.;
            rot+=float(ring-7)*phiTau/12.;
        }
        float spread=0.5-0.5*cos(phiTau*t/21.);
        float radius=R*(0.274-0.028*spread);
        vec2 center=phiUnit(rot)*orbit*R*(0.274+0.042*spread);
        float angle=phase*phiTau+rot;
        vec2 a=center+phiUnit(angle)*radius;
        vec2 b=center+phiUnit(angle+phiTau/48.)*radius;
        float mask=smoothstep(R*0.17,R*0.4,length(a));
        float shimmer=0.5+0.5*cos(2.*angle+rot-t*0.55);
        vec3 dye=mix(B,A,float(0.5+0.42*cos(rot)));
        return phiLine(a,b,inv,q,dye,gain*mask*(0.063+0.097*shimmer),px*0.88);
    }

    // A golden spiral grows by phi per quarter-turn. Five arms with 55
    // sections each, followed by five brighter terminal rivets.
    if(id<1213 || id>=2043) {
        int n=id>=2043 ? id-2043 : (id-938)/55;
        float f=id>=2043 ? 1. : float((id-938)%55)/55.;
        float rotation=float(n)*phiTau/5.+origin+0.055*t;
        float sweep=0.84+0.16*cos(t*phiTau/13.+rotation);
        float angle=f*phiTau*0.72*sweep;
        float dr=phiTau*0.72*sweep/55.;
        float radius=R*0.222*pow(phiRatio,angle*4./phiTau);
        vec2 a=phiUnit(rotation+angle)*radius;
        vec2 b=phiUnit(rotation+angle+dr)*radius*pow(phiRatio,dr*4./phiTau);
        vec3 dye=mix(A,B,float(f));
        float h=0.5+0.5*cos(f*phiTau-t*0.74+rotation);
        if(id>=2043)return phiSpark(a,inv,q,dye,0.47*gain,px*5.5,3);
        return phiLine(a,b,inv,q,dye,gain*(0.065+0.18*h*h)*f,px*1.18);
    }

    // Outer engraved ring and 89 index cuts. Every thirteenth notch opens.
    if(id<1755) {
        int n=(id-1577)%89;
        float a=float(n)*phiTau/89.+origin-0.027*t;
        vec2 ray=phiUnit(a);
        float glow=pow(0.5+0.5*cos(5.*a-0.76*t),4.);
        if(id<1666) {
            float len=(n%13==0 ? 0.043 : 0.014)+0.019*glow;
            return phiLine(ray*R*0.959,ray*R*(0.959+len),inv,q,ice,
                           gain*(0.127+0.2*glow),px*1.3);
        }
        return phiLine(ray*R*0.945,phiUnit(a+phiTau/89.)*R*0.945,
                       inv,q,A,gain*(0.096+0.155*glow),px);
    }

    // A thin counter-rotating 55-link belt. The inner 34-step offset is
    // co-prime to 55 and distributes the glints without a hard wrap seam.
    if(id<1865) {
        int n=(id-1755)%55;
        float a=float(n)*phiTau/55.+origin+0.065*t;
        float wave=0.5+0.5*cos(float((n*34)%55)*phiTau/55.+t*0.84);
        vec2 from=phiUnit(a)*R*0.649;
        vec2 to=phiUnit(a+phiTau/55.)*R*0.649;
        vec2 pivot=phiUnit(a+0.5*phiTau/55.)*R*(0.664+wave*0.027);
        return phiLine(id<1810 ? from : to,pivot,inv,q,B,
                       gain*(0.082+0.126*wave),0.9*px);
    }

    // Phyllotaxis. Every seed follows the golden angle. Its faint shaft
    // traces the next 21st seed in the same spiral family.
    int n=(id-1865)%89;
    float a=float(n)*phiStep+origin+0.037*t;
    float glow=0.5+0.5*cos(t*0.92+float(n)*0.38);
    float r=sqrt((float(n)+8.)/97.);
    vec2 pos=phiUnit(a)*R*(0.88*r+0.024*glow);
    vec3 dye=mix(A,B,float(r));
    if(id<1954) {
        vec2 next=phiUnit(a+21.*phiStep)*R*(0.88*sqrt((float(n)+29.)/97.));
        return phiLine(pos,mix(pos,next,0.18+0.43*glow),inv,q,dye,gain*0.12*glow,0.82*px);
    }
    return phiSpark(pos,inv,q,dye,gain*(0.13+0.28*glow),px*(1.9+1.5*glow),3);
}

void main() {
    PhiOut vertex = phiVertex(gl_VertexID, gl_InstanceID);
    gl_Position = vertex.clip;
    uv = vertex.uv;
    ink = vertex.ink;
    radius = vertex.radius;
    kind = vertex.kind;
}
