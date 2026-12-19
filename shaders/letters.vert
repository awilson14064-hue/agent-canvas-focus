#version 330 core
// OpenGL port of mac/Letters.metal. Coordinates follow the Metal top-left origin.
uniform float p[36];
struct LettersQuad {
    vec4 position;
    vec2 uv;
    vec3 mark, right, down, eye;
    float yaw;
};
out LettersQuad quad;
LettersQuad lettersVertex(int i, int instance) {
    vec2 corners[6] = vec2[6](vec2(0,0),vec2(1,0),vec2(0,1),vec2(0,1),vec2(1,0),vec2(1,1));
    LettersQuad vert;
    vert.right = vert.down = vert.eye = vec3(0.0);
    vert.yaw = 0.0;
    vert.position = vec4(-2,-2,0,1);
    if (p[27]<=0 || p[28]>=7) return vert;
    vec2 frame = vec2(p[0],p[1]);
    float margin = max(32.,min(1.32,min(frame.x,frame.y)/720)*35);
    vec2 room = frame-2*margin;
    float t = p[30];
    float w = min(.866*frame.x,min(room.x,2*room.y));
    vec2 center = frame*.5;
    float gain = 1;
    int columns = min(5,int(room.x/162));
    if (p[29]>0 && columns>=2 && room.y>=158) {
        float pitch = room.x/columns;
        int rows = clamp(int(round(room.y/(pitch*.57))),2,6);
        if (int(instance)>=columns*rows) return vert;
        vec2 stepSize = vec2(pitch,room.y/rows);
        int col = int(instance)%columns, row = int(instance)/columns;
        center = margin+(vec2(col,row)+.5)*stepSize;
        w = min(pitch,stepSize.y*2);
        float phase = .85*t-col*.52-row*.71+3.14159265359*((col+row)&1);
        gain = .12+.68*smoothstep(0.,1.,.5+.5*cos(phase));
        if (p[29]==2)
            center += stepSize*vec2(.16*sin(.29*t+row*1.5),.14*cos(.39*t+col*1.34));
    } else if (instance!=0) return vert;
    if (w<1) return vert;
    vert.uv = corners[i];
    vert.mark = vec3(w,gain,margin);
    vec2 xy = center+(vert.uv-.5)*vec2(w,.5*w);
    vert.position = vec4(xy/frame*vec2(2,-2)+vec2(-1,1),0,1);

    // Inverse camera rotation for the perspective Turn and Tilt views.
    if (p[28]==3 || p[28]==6) {
        float a = t*3.14159265359/5;
        float yaw = a-.83*sin(a), pitch = 0, roll = 0;
        if (p[28]==6) {
            yaw = .53*sin(a+.35);
            pitch = .42*cos(2*a-.24)+.08*sin(a);
            roll = .095*sin(a-.35)-.035*sin(2*a);
        }
        float c=cos(yaw), s=sin(yaw), cp=cos(pitch), sp=sin(pitch);
        vec3 x = vec3(c,s*sp,s*cp), y = vec3(0,cp,-sp);
        vert.right = cos(roll)*x-sin(roll)*y;
        vert.down = sin(roll)*x+cos(roll)*y;
        vert.eye = vec3(-s,c*sp,c*cp);
        vert.yaw = yaw;
    }
    return vert;
}


void main() {
    quad = lettersVertex(gl_VertexID, gl_InstanceID);
    gl_Position = quad.position;
}
