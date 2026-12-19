#version 330 core
// OpenGL port of mac/Rails.metal. Coordinates follow the Metal top-left origin.
uniform float p[36];
void main() {
    int i = gl_VertexID;
    vec2 corners[6]=vec2[6](vec2(0,0),vec2(1,0),vec2(0,1),vec2(0,1),vec2(1,0),vec2(1,1));
    vec2 q=corners[i%6],size=vec2(p[0],p[1]);
    int side=i/6;
    float b=min(36.,p[21]);
    vec2 pos=side<2 ? vec2(q.x*size.x,q.y*b+(side != 0 ? size.y-b : 0.))
                      : vec2(q.x*b+(side==3 ? size.x-b : 0.),b+q.y*(size.y-2*b));
    gl_Position = vec4(pos/size*2-1,0,1);
}
