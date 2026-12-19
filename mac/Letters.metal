
#include <metal_stdlib>
using namespace metal;

// Focus's original outline atlas, built once by letters.py. All animation
// stays on the same continuous clock as the border, including tiled marks.
struct LettersQuad {
    float4 position [[position]];
    float2 uv;
    float3 layout [[flat]]; // width in pixels, gain, clip margin
    float3 right [[flat]], down [[flat]], eye [[flat]];
    float yaw [[flat]];
};
constexpr sampler letterFilter(coord::normalized, address::clamp_to_edge, filter::linear);

vertex LettersQuad lettersVertex(uint i [[vertex_id]], uint instance [[instance_id]],
                                 constant float *p [[buffer(0)]],
                                 constant float4 &bounds [[buffer(1)]]) {
    float2 corners[6] = {{0,0},{1,0},{0,1},{0,1},{1,0},{1,1}};
    LettersQuad out = {};
    out.position = float4(-2,-2,0,1);
    if (p[27]<=0 || p[28]>=7) return out;
    float2 frame = float2(p[0],p[1]);
    float margin = max(32.f,min(1.32f,min(frame.x,frame.y)/720)*35);
    float2 room = frame-2*margin;
    float t = p[30];
    float w = min(.866f*frame.x,min(room.x,2*room.y));
    float2 center = frame*.5;
    float gain = 1;
    int columns = min(5,int(room.x/162));
    if (p[29]>0 && columns>=2 && room.y>=158) {
        float pitch = room.x/columns;
        int rows = clamp(int(round(room.y/(pitch*.57))),2,6);
        if (int(instance)>=columns*rows) return out;
        float2 stepSize = float2(pitch,room.y/rows);
        int col = int(instance)%columns, row = int(instance)/columns;
        center = margin+(float2(col,row)+.5)*stepSize;
        w = min(pitch,stepSize.y*2);
        float phase = .85*t-col*.52-row*.71+M_PI_F*((col+row)&1);
        gain = .12+.68*smoothstep(0.f,1.f,.5f+.5f*cos(phase));
        if (p[29]==2)
            center += stepSize*float2(.16*sin(.29*t+row*1.5),.14*cos(.39*t+col*1.34));
    } else if (instance!=0) return out;
    if (w<1) return out;
    out.uv = corners[i];
    // Keep the original mapping, skip only fully transparent margins.
    // Halo, Tide, Matrix, 3D and glyph modes can draw outside these bounds.
    if ((p[28]==0 || p[28]==4) && p[31]==0)
        out.uv = mix(bounds.xy,bounds.zw,out.uv);
    out.layout = float3(w,gain,margin);
    float2 xy = center+(out.uv-.5)*float2(w,.5*w);
    out.position = float4(xy/frame*float2(2,-2)+float2(-1,1),0,1);

    // Inverse camera rotation for the perspective Turn and Tilt views.
    if (p[28]==3 || p[28]==6) {
        float a = t*M_PI_F/5;
        float yaw = a-.83*sin(a), pitch = 0, roll = 0;
        if (p[28]==6) {
            yaw = .53*sin(a+.35);
            pitch = .42*cos(2*a-.24)+.08*sin(a);
            roll = .095*sin(a-.35)-.035*sin(2*a);
        }
        float c=cos(yaw), s=sin(yaw), cp=cos(pitch), sp=sin(pitch);
        float3 x = float3(c,s*sp,s*cp), y = float3(0,cp,-sp);
        out.right = cos(roll)*x-sin(roll)*y;
        out.down = sin(roll)*x+cos(roll)*y;
        out.eye = float3(-s,c*sp,c*cp);
        out.yaw = yaw;
    }
    return out;
}

float letterBell(float x) { return exp(-x*x); }
float letterFalloff(float x) { return 1/(1+x*x); }
float letterBeam(float2 uv, float3 m, float t, float width) {
    float x = uv.x+.12*(uv.y-.5);
    float d = x-(fmod(t*.21f+.25f,1.36f)-.18);
    float beam = 101+25*sin(11*x-1.29*t)+63*letterBell(d/.075)
                    +96*letterBell(d/.008)+38*letterBell((d+.032)/.006);
    float row = min(abs(uv.y-.29),min(abs(uv.y-.48),abs(uv.y-.72)));
    float flare = saturate(1-row*width*.5)*letterFalloff(d*27);
    return m.x*(saturate(beam/255)+flare*.72)+(m.y+m.z)/3;
}

float letterHalo(float2 uv, float3 m, float t, float width) {
    float ink = m.y*(183+61*sin(uv.x*16-1.38*t))/255+m.z+.09*m.x;
    float2 q = uv-.5;
    for (int i=0;i<3;i++) {
        float spin = t*.34+i*2.094;
        float2 radius = float2(.474-i*.019,.245+.083*cos(spin));
        float tilt = .51*sin(spin);
        float2 orbit = float2(q.x,q.y-q.x*tilt)/radius;
        orbit.x /= 1+.044*orbit.y;
        float a = 2*M_PI_F*fract(t*(.116+.012*i)+.31*i);
        float2 head = float2(cos(a),sin(a));
        float2 dotPos = head*radius;
        dotPos.y += dotPos.x*tilt;
        dotPos.x *= 1+.044*head.y;
        float r = length((q-dotPos)*float2(1,.5));
        float path = saturate(1.08-abs(length(orbit)-1)*width*.15);
        float tail = saturate((dot(head,orbit)-.84)*6.25);
        if (orbit.x*head.y < orbit.y*head.x) tail = 0;
        float v = max(path*(.31+.64*tail*tail),saturate(.5+(max(.00333f,1/width)-r)*width));
        ink += orbit.y<0 ? .8*v*(1-m.x) : v;
    }
    return ink;
}

constant ushort lettersBits[52] = {
    0,0,0,0,0x183,0x183,0x183,0x0C6,0x0C6,0x06C,0x06C,0x038,0x038,
    0,0,0,0,0x07C,0x0FE,0x183,0x183,0x1FF,0x180,0x183,0x0FE,0x07C,
    0x1FC,0x1FE,0x183,0x183,0x183,0x1FE,0x1FC,0x1B0,0x198,0x18C,0x18C,0x186,0x183,
    0,0,0,0,0x1BC,0x1FE,0x1C3,0x183,0x183,0x183,0x183,0x183,0x183
};
float letterMatrix(float2 uv, float t, float width) {
    float2 cell = (uv-.5)*float2(51,25.5)+float2(25.5,10.5);
    if (cell.y<0 || cell.y>=21) return 0;
    int x=int(cell.x), y=int(cell.y);
    float2 d = abs(fract(cell)-.5)-.26;
    float mask = saturate(.5+(.13-length(max(d,float2(0))))*width/51);
    float delta = x-(fmod(t*8.5f+8,65.f)-6);
    int noise = (x*97+y*43+x*y*11)%59;
    float veil = letterBell((delta-1)/3.2);
    float val = noise%7==1 ? 9+8*sin(y*.91-t*2.3) : 0;
    if (noise%4==0) val += veil*90;
    int col = (x-4)%11;
    if (x>=4 && x<46 && col<9 && y>=4 && y<17) {
        int bits = lettersBits[((x-4)/11)*13+y-4];
        if ((bits>>(8-col))&1) {
            float level = 172+27*sin(.43*x-t)+65*letterBell(delta/1.35);
            val += level*(noise%5==1 ? 1-.58*veil : 1);
        }
    }
    return mask*saturate(val/255);
}

// Intersect the extrusion's bounding box first. A cap needs one lookup.
// Only rays continuing through the side walls traverse the distance field.
float letterSolid(float2 uv, LettersQuad in, texture2d<float> atlas, float t) {
    float2 screen = (uv-.5)*float2(334,167)/.805;
    float3 eye = in.eye*570;
    float3 ray = normalize(screen.x*in.right+screen.y*in.down-eye);
    float3 box = float3(168,51,12);
    float3 inv = 1/select(ray,float3(1e-6),abs(ray)<1e-6);
    float3 a = (-box-eye)*inv, b = (box-eye)*inv;
    float3 entry = min(a,b), exit = max(a,b);
    float nearZ = max(entry.x,max(entry.y,entry.z));
    float farZ = min(exit.x,min(exit.y,exit.z));
    if (nearZ>farZ) return 0;
    float2 scale = .82/float2(334,167);
    float stepScale = .93/max(.001f,length(ray.xy));
    float aa = clamp(207.f/in.layout.x,.15f,1.1f);
    float z = nearZ;
    for (int k=0;k<16 && z<=farZ;k++) {
        float3 pos = eye+z*ray;
        float2 coord = pos.xy*scale+.5;
        float4 texel = atlas.sample(letterFilter,coord,level(0));
        float distance = (texel.a*255-128)*.5;
        if (k==0 && entry.z==nearZ && texel.x>.5) {
            float glint = letterBell((uv.x-.5-.44*sin(t*2*M_PI_F/5))/.042);
            float cap = 114+63*abs(cos(in.yaw))+54*glint+17*cos(uv.x*8-in.yaw);
            return (eye.z<0 ? .64 : 1)*cap/255+.15*texel.y;
        }
        if (distance<aa) {
            float2 gradient = float2(
                atlas.sample(letterFilter,coord+float2(scale.x,0),level(0)).a,
                atlas.sample(letterFilter,coord+float2(0,scale.y),level(0)).a)-texel.a;
            float2 normal = gradient*rsqrt(max(1e-8f,dot(gradient,gradient)));
            float3 sun = -.44*in.right-.72*in.down+.33*in.eye;
            float rim = saturate(1-(12-abs(pos.z))/max(aa*2,.7f));
            return (52+81*max(0.f,dot(normal,sun.xy))+22*abs(normal.x*in.eye.x)+82*rim)/255;
        }
        z += distance*stepScale;
    }
    return 0;
}

float letterPattern(float2 uv, float3 m, float t, int variant) {
    if (variant==4) {
        float2 grid = uv*float2(30,15);
        float2 cell = floor(grid);
        float parity = float((int(cell.x)+int(cell.y))&1);
        float delay = .205*cell.x+.16*cell.y+.72*parity;
        float opening = .5+.5*cos(delay-t*M_PI_F/4);
        float2 edge = abs(fract(grid)-.5);
        float gain = saturate((69+186*smoothstep(0.f,1.f,opening)-440*max(edge.x,edge.y))/56);
        gain *= (118+54*(1-parity)+56*opening)/255;
        return m.x*(.19+.8*gain)+.3*m.y;
    }
    float x=uv.x*2-1, y=uv.y*2-1, a=t*M_PI_F/6;
    float d = y-.14*sin(5*x-2*a)-.24*cos(a)-.075*sin(11*x+a+2*sin(3*x-2*a));
    float ripple = sin(12*x-3*a+y*6+.9*sin(7*x+a));
    float wet = .5+.5*tanh(d*9);
    float crest = 90*letterFalloff(d*29)+42*letterFalloff((d-.09)*53);
    float water = .30*letterFalloff(d*52)+.11*letterFalloff((d-.09)*38);
    return m.x*(47+(110+31*ripple)*wet+crest)/255+water*saturate((.95-abs(x))*5)+(m.y+m.z)/3.5;
}

fragment float4 lettersInk(LettersQuad in [[stage_in]], constant float *p [[buffer(0)]],
                           texture2d<float> atlas [[texture(0)]]) {
    float2 px = in.position.xy;
    if (any(min(px,float2(p[0],p[1])-px)<in.layout.z)) return float4(0);
    float width = in.layout.x, t = p[30];
    int variant = int(p[28]), detail = int(p[31]);
    float2 uv = in.uv;
    float2 cell = float2(1), grid = float2(0), local = float2(0);
    if (detail>0) {
        if (detail<=3) cell = float2(7,12);
        else if (detail==4) cell = float2(6,10);
        else if (detail==5) cell = float2(8);
        else if (detail==6) cell = float2(4,8);
        else if (detail==7) cell = float2(4,16.f/3);
        else if (detail<=9) cell = float2(4);
        else if (detail<=11) cell = float2(2);
        float2 cells = max(float2(1),floor(float2(width,width*.5)/cell));
        grid = floor(uv*cells);
        local = fract(uv*cells);
        uv = (grid+.5)/cells;
    }
    float3 m = atlas.sample(letterFilter,uv,level(0)).rgb;
    float ink;
    if (variant==0) ink = letterBeam(uv,m,t,width);
    else if (variant==1) ink = letterHalo(uv,m,t,width);
    else if (variant==2) ink = letterMatrix(uv,t,width);
    else if (variant==3 || variant==6) ink = letterSolid(uv,in,atlas,t);
    else ink = letterPattern(uv,m,t,variant);
    ink = saturate(ink);
    if (detail>=1 && detail<=3 && ink>0) {
        int index = min(9,int(ceil(ink*12.75)));
        if (detail==2) index = (int(grid.x+grid.y)+int(t*1.2))&3;
        if (detail==3) {
            float2 delta = float2(2,4)/width;
            float dx = atlas.sample(letterFilter,uv+float2(delta.x,0),level(0)).x-m.x;
            float dy = atlas.sample(letterFilter,uv+float2(0,delta.y),level(0)).x-m.x;
            index = abs(dx)+abs(dy)<.02 ? 4 : int(round(atan2(dx,dy)*4/M_PI_F))&3;
        }
        uint2 tile = uint2(index*7,(detail-1)*12)+uint2(local*cell);
        ink = .16*ink+.84*atlas.read(tile).a*saturate(ink*255/94);
    } else if (detail==4) {
        int2 bit = int2(px)&1;
        float threshold = bit.y==0 ? .5*bit.x : .75-.5*bit.x;
        ink = ink>threshold ? .86 : 0;
    } else if (detail==8) {
        float2 dots = abs(floor(local*4)-1);
        ink = dots.x+dots.y<=1 ? saturate(ink*1.8) : 0;
    } else if (detail>=5) {
        if (detail==10 || detail==12) ink = smoothstep(.04f,.86f,ink);
        ink = saturate(ink*1.12);
    }
    float split = saturate(.05+.89*saturate((uv.x-.481)/.023)+.045*sin(12*uv.x-t));
    float3 color = mix(float3(p[9],p[10],p[11]),float3(p[12],p[13],p[14]),split)/255;
    float alpha = min(.15f,.135f*p[27]*in.layout.y*ink);
    return float4(color*alpha,alpha);
}
