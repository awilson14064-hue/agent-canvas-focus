#version 330 core
// OpenGL port of mac/Letters.metal. Coordinates follow the Metal top-left origin.
uniform float p[36];
#define saturate(x) clamp((x), 0.0, 1.0)
struct LettersQuad {
    vec4 position;
    vec2 uv;
    vec3 mark, right, down, eye;
    float yaw;
};
in LettersQuad quad;
uniform sampler2D atlas;
float letterBell(float x) { return exp(-x*x); }
float letterFalloff(float x) { return 1/(1+x*x); }
float letterBeam(vec2 uv, vec3 m, float t, float width) {
    float x = uv.x+.12*(uv.y-.5);
    float d = x-(mod(t*.21+.25,1.36)-.18);
    float beam = 101+25*sin(11*x-1.29*t)+63*letterBell(d/.075)
                    +96*letterBell(d/.008)+38*letterBell((d+.032)/.006);
    float row = min(abs(uv.y-.29),min(abs(uv.y-.48),abs(uv.y-.72)));
    float flare = saturate(1-row*width*.5)*letterFalloff(d*27);
    return m.x*(saturate(beam/255)+flare*.72)+(m.y+m.z)/3;
}

float letterHalo(vec2 uv, vec3 m, float t, float width) {
    float ink = m.y*(183+61*sin(uv.x*16-1.38*t))/255+m.z+.09*m.x;
    vec2 q = uv-.5;
    for (int i=0;i<3;i++) {
        float spin = t*.34+i*2.094;
        vec2 radius = vec2(.474-i*.019,.245+.083*cos(spin));
        float tilt = .51*sin(spin);
        vec2 orbit = vec2(q.x,q.y-q.x*tilt)/radius;
        orbit.x /= 1+.044*orbit.y;
        float a = 2*3.14159265359*fract(t*(.116+.012*i)+.31*i);
        vec2 head = vec2(cos(a),sin(a));
        vec2 dotPos = head*radius;
        dotPos.y += dotPos.x*tilt;
        dotPos.x *= 1+.044*head.y;
        float r = length((q-dotPos)*vec2(1,.5));
        float path = saturate(1.08-abs(length(orbit)-1)*width*.15);
        float tail = saturate((dot(head,orbit)-.84)*6.25);
        if (orbit.x*head.y < orbit.y*head.x) tail = 0;
        float v = max(path*(.31+.64*tail*tail),saturate(.5+(max(.00333,1/width)-r)*width));
        ink += orbit.y<0 ? .8*v*(1-m.x) : v;
    }
    return ink;
}

const int lettersBits[52] = int[52](
    0,0,0,0,0x183,0x183,0x183,0x0C6,0x0C6,0x06C,0x06C,0x038,0x038,
    0,0,0,0,0x07C,0x0FE,0x183,0x183,0x1FF,0x180,0x183,0x0FE,0x07C,
    0x1FC,0x1FE,0x183,0x183,0x183,0x1FE,0x1FC,0x1B0,0x198,0x18C,0x18C,0x186,0x183,
    0,0,0,0,0x1BC,0x1FE,0x1C3,0x183,0x183,0x183,0x183,0x183,0x183
);
float letterMatrix(vec2 uv, float t, float width) {
    vec2 cell = (uv-.5)*vec2(51,25.5)+vec2(25.5,10.5);
    if (cell.y<0 || cell.y>=21) return 0.0;
    int x=int(cell.x), y=int(cell.y);
    vec2 d = abs(fract(cell)-.5)-.26;
    float mask = saturate(.5+(.13-length(max(d,vec2(0))))*width/51);
    float delta = x-(mod(t*8.5+8,65.)-6);
    int hashValue = (x*97+y*43+x*y*11)%59;
    float veil = letterBell((delta-1)/3.2);
    float val = hashValue%7==1 ? 9+8*sin(y*.91-t*2.3) : 0;
    if (hashValue%4==0) val += veil*90;
    int col = (x-4)%11;
    if (x>=4 && x<46 && col<9 && y>=4 && y<17) {
        int bits = lettersBits[((x-4)/11)*13+y-4];
        if (((bits>>(8-col))&1)!=0) {
            float level = 172+27*sin(.43*x-t)+65*letterBell(delta/1.35);
            val += level*(hashValue%5==1 ? 1-.58*veil : 1);
        }
    }
    return mask*saturate(val/255);
}

// Intersect the extrusion's bounding box first. A cap needs one lookup.
// Only rays continuing through the side walls traverse the distance field.
float letterSolid(vec2 uv, float t) {
    vec2 screen = (uv-.5)*vec2(334,167)/.805;
    vec3 eye = quad.eye*570;
    vec3 ray = normalize(screen.x*quad.right+screen.y*quad.down-eye);
    vec3 box = vec3(168,51,12);
    vec3 inv = 1/mix(ray,vec3(1e-6),lessThan(abs(ray),vec3(1e-6)));
    vec3 a = (-box-eye)*inv, b = (box-eye)*inv;
    vec3 entry = min(a,b), exit = max(a,b);
    float nearZ = max(entry.x,max(entry.y,entry.z));
    float farZ = min(exit.x,min(exit.y,exit.z));
    if (nearZ>farZ) return 0.0;
    vec2 scale = .82/vec2(334,167);
    float stepScale = .93/max(.001,length(ray.xy));
    float aa = clamp(207./quad.mark.x,.15,1.1);
    float z = nearZ;
    for (int k=0;k<16 && z<=farZ;k++) {
        vec3 pos = eye+z*ray;
        vec2 coord = pos.xy*scale+.5;
        vec4 texel = textureLod(atlas,coord,0.0);
        float distance = (texel.a*255-128)*.5;
        if (k==0 && entry.z==nearZ && texel.x>.5) {
            float glint = letterBell((uv.x-.5-.44*sin(t*2*3.14159265359/5))/.042);
            float cap = 114+63*abs(cos(quad.yaw))+54*glint+17*cos(uv.x*8-quad.yaw);
            return (eye.z<0 ? .64 : 1)*cap/255+.15*texel.y;
        }
        if (distance<aa) {
            vec2 gradient = vec2(
                textureLod(atlas,coord+vec2(scale.x,0),0.0).a,
                textureLod(atlas,coord+vec2(0,scale.y),0.0).a)-texel.a;
            vec2 normal = gradient*inversesqrt(max(1e-8,dot(gradient,gradient)));
            vec3 sun = -.44*quad.right-.72*quad.down+.33*quad.eye;
            float rim = saturate(1-(12-abs(pos.z))/max(aa*2,.7));
            return (52+81*max(0.,dot(normal,sun.xy))+22*abs(normal.x*quad.eye.x)+82*rim)/255;
        }
        z += distance*stepScale;
    }
    return 0.0;
}

float letterPattern(vec2 uv, vec3 m, float t, int effect) {
    if (effect==4) {
        vec2 grid = uv*vec2(30,15);
        vec2 cell = floor(grid);
        float parity = float((int(cell.x)+int(cell.y))&1);
        float delay = .205*cell.x+.16*cell.y+.72*parity;
        float opening = .5+.5*cos(delay-t*3.14159265359/4);
        vec2 edge = abs(fract(grid)-.5);
        float gain = saturate((69+186*smoothstep(0.,1.,opening)-440*max(edge.x,edge.y))/56);
        gain *= (118+54*(1-parity)+56*opening)/255;
        return m.x*(.19+.8*gain)+.3*m.y;
    }
    float x=uv.x*2-1, y=uv.y*2-1, a=t*3.14159265359/6;
    float d = y-.14*sin(5*x-2*a)-.24*cos(a)-.075*sin(11*x+a+2*sin(3*x-2*a));
    float ripple = sin(12*x-3*a+y*6+.9*sin(7*x+a));
    float wet = .5+.5*tanh(d*9);
    float crest = 90*letterFalloff(d*29)+42*letterFalloff((d-.09)*53);
    float water = .30*letterFalloff(d*52)+.11*letterFalloff((d-.09)*38);
    return m.x*(47+(110+31*ripple)*wet+crest)/255+water*saturate((.95-abs(x))*5)+(m.y+m.z)/3.5;
}

vec4 lettersInk() {
    vec2 px = vec2(gl_FragCoord.x, p[1] - gl_FragCoord.y);
    if (any(lessThan(min(px,vec2(p[0],p[1])-px), vec2(quad.mark.z)))) return vec4(0);
    float width = quad.mark.x, t = p[30];
    int effect = int(p[28]), detail = int(p[31]);
    vec2 uv = quad.uv;
    vec2 cell = vec2(1), grid = vec2(0), local = vec2(0);
    if (detail>0) {
        if (detail<=3) cell = vec2(7,12);
        else if (detail==4) cell = vec2(6,10);
        else if (detail==5) cell = vec2(8);
        else if (detail==6) cell = vec2(4,8);
        else if (detail==7) cell = vec2(4,16./3);
        else if (detail<=9) cell = vec2(4);
        else if (detail<=11) cell = vec2(2);
        vec2 cells = max(vec2(1),floor(vec2(width,width*.5)/cell));
        grid = floor(uv*cells);
        local = fract(uv*cells);
        uv = (grid+.5)/cells;
    }
    vec3 m = textureLod(atlas,uv,0.0).rgb;
    float ink;
    if (effect==0) ink = letterBeam(uv,m,t,width);
    else if (effect==1) ink = letterHalo(uv,m,t,width);
    else if (effect==2) ink = letterMatrix(uv,t,width);
    else if (effect==3 || effect==6) ink = letterSolid(uv,t);
    else ink = letterPattern(uv,m,t,effect);
    ink = saturate(ink);
    if (detail>=1 && detail<=3 && ink>0) {
        int index = min(9,int(ceil(ink*12.75)));
        if (detail==2) index = (int(grid.x+grid.y)+int(t*1.2))&3;
        if (detail==3) {
            vec2 delta = vec2(2,4)/width;
            float dx = textureLod(atlas,uv+vec2(delta.x,0),0.0).x-m.x;
            float dy = textureLod(atlas,uv+vec2(0,delta.y),0.0).x-m.x;
            index = abs(dx)+abs(dy)<.02 ? 4 : int(round(atan(dx,dy)*4/3.14159265359))&3;
        }
        ivec2 tile = ivec2(index*7,(detail-1)*12)+ivec2(local*cell);
        ink = .16*ink+.84*texelFetch(atlas,tile,0).a*saturate(ink*255/94);
    } else if (detail==4) {
        ivec2 bit = ivec2(px)&1;
        float threshold = bit.y==0 ? .5*bit.x : .75-.5*bit.x;
        ink = ink>threshold ? .86 : 0;
    } else if (detail==8) {
        vec2 dots = abs(floor(local*4)-1);
        ink = dots.x+dots.y<=1 ? saturate(ink*1.8) : 0;
    } else if (detail>=5) {
        if (detail==10 || detail==12) ink = smoothstep(.04,.86,ink);
        ink = saturate(ink*1.12);
    }
    float split = saturate(.05+.89*saturate((uv.x-.481)/.023)+.045*sin(12*uv.x-t));
    vec3 color = mix(vec3(p[9],p[10],p[11]),vec3(p[12],p[13],p[14]),split)/255;
    float alpha = min(.15,.135*p[27]*quad.mark.y*ink);
    return vec4(color*alpha,alpha);
}


out vec4 color;
void main() { color = lettersInk(); }
