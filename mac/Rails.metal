#include <metal_stdlib>
using namespace metal;
// Draw only the four gutters. The center is transparent and never shaded.
vertex float4 edges(uint i [[vertex_id]],constant float *p [[buffer(0)]]) {
    float2 corners[6]={{0,0},{1,0},{0,1},{0,1},{1,0},{1,1}};
    float2 q=corners[i%6],size=float2(p[0],p[1]);
    uint side=i/6;
    float b=min(36.f,p[21]);
    float2 pos=side<2 ? float2(q.x*size.x,q.y*b+(side ? size.y-b : 0.f))
                      : float2(q.x*b+(side==3 ? size.x-b : 0.f),b+q.y*(size.y-2*b));
    return float4(pos/size*2-1,0,1);
}
float light(float x){return 1/(1+x*x);}
float rail(float d,float w,float subpixel){
    float x=d/w,v=light(x),core=v*v;
    // Average the thin core across one pixel on small panes. The wide
    // halo changes slowly enough to sample once at the center.
    if(subpixel>0 && w<2){
        float offset=subpixel/w;
        float a=light(x-offset),b=light(x+offset);
        core=(a*a+core+b*b)/3;
    }
    return .76*core+.24*light(x*.25);
}
float wave(float s,float len,float spacing,float shift){
    return sin(s*6.2831853*max(1.f,round(len/spacing))/len+shift);
}
float2 signal_at(float s,float len,float t,float gap,float rate,float offset,float freq){
    float period=len/max(2.f,2*round(len/(2*gap)));
    float x=(fract((s-rate*t+offset)/period+.5)-.5)*period;
    float w=wave(s,len,gap*1.8,-freq*t+gap*.15);
    float wake=light(x/(x>0?11.f:58.f))*(1-4*x*x/(period*period));
    return float2((.76*light(x/3.6)+.63*wake)*(.93+.17*w+.065*sin(freq*1.79*t+gap)),w);
}
float trail(float age,float mode){
    if(age<0 || age>.285 || mode==0)return 0;
    float u=age/.285;
    float f=pow(1-u,1.35)*smoothstep(0.f,mode==1?.12f:.064f,u);
    if(mode==1){
        // Three rounded pulses on a continuous, fading strand.
        float head=1.f-smoothstep(.14f,.33f,u);
        float echo=1.f-smoothstep(0.f,.14f,abs(u-.465f));
        float tail=1.f-smoothstep(0.f,.125f,abs(u-.76f));
        f*=.42f+.58f*(head+echo+tail);
    }
    if(mode==3)f*=.09+.91*pow(abs(cos(10.0531*u)),8.f);
    return f;
}
fragment half4 rails(float4 coord [[position]], constant float *p [[buffer(0)]]) {
    float W=p[0], H=p[1], t=p[2],role=p[6],style=p[7],gain=p[8];
    float x=role?W-coord.x:coord.x,y=coord.y;
    float k=clamp(min(W,H)/720,.62f,1.32f);
    float subpixel=(1.f-smoothstep(.75f,1.f,k))/(3.f*k);
    float r=36*k,w=W-2*r,h=H-2*r;
    float len=(2*(w+h)+6.2831853*r)/k;
    float edge=min(min(x,W-x),min(y,H-y));
    float z=min(edge,r)/k,s;
    // Straight runs have a constant tangent. Reserve polar coordinates for
    // the four small rounded corners. Distances still use physical pixels.
    if(x>=r && x<=W-r && edge<r){
        s=(y<r ? x-r : w+h+W-r-x+3.14159265*r)/k;
    }else if(y>=r && y<=H-r && edge<r){
        s=(x<r ? 2*w+h+H-r-y+4.712389*r : w+y-r+1.5707963*r)/k;
    }else{
        float2 xy=float2(x,y),d=xy-clamp(xy,float2(r),float2(W-r,H-r));
        z=(r-length(d))/k;
        float arc=atan2(d.x,-d.y);
        if(arc<0)arc+=6.2831853;
        float start=d.x>0 ? (d.y<0 ? w : w+h) : (d.y>0 ? 2*w+h : 2*w+2*h);
        s=(start+r*arc)/k;
    }
    float2 u=signal_at(s,len,t,417,91,21,.86),v=signal_at(s,len,t,589,58,202+7.5*sin(.65*t),.57);
    float3 A=float3(p[9],p[10],p[11]),B=float3(p[12],p[13],p[14]);
    float a=0,b=0,front=0,pin=0;
    if(style==0){
        float pitch=len/max(1.f,round(len/178)),dx=abs(fract(s/pitch)-.5)*pitch;
        front=5+clamp(32-dx,0.f,6.f);
        a=rail(z-front,.91,subpixel)*(.34+.73*u.x+.04*u.y)+(.2*rail(z-2.1,.48,subpixel)+.94*light((dx-54)/1.7)*light((z-15)/1.7))*(.88+.09*sin(.97*t));
        b=rail(z-front-4,.78,subpixel)*(.26+.71*v.x+.04*v.y)+(.37*rail(z-15,.69,subpixel)*(dx<54)+.24*rail(z-19,.6,subpixel)*(dx<36)+.26*rail(z-8.4,1.9,subpixel)*(dx>61&&dx<77))*(.94+.09*sin(.63*t+1.4));
    }else if(style==1){
        front=10+5.3*wave(s,len,294,-.68*t)+1.5*wave(s,len,137,.39*t);
        float back=11-6.4*wave(s,len,371,-.51*t+.7);
        a=rail(z-front,1.15,subpixel)*(.41+.61*u.x+.04*u.y)+rail(z-front-3,.60,subpixel)*(.13+.37*u.x)+rail(z-front,2.8,subpixel)*.46*max(0.f,u.x-.66);
        b=rail(z-back,1.49,subpixel)*(.38+.62*v.x+.05*v.y)+rail(z-back+2.8,.6,subpixel)*.22+rail(z-2,.42,subpixel)*.15;
    }else if(style==3){
        // Seven Fibonacci panels in a closed 225-unit repeat. Both halves
        // fold about the same pins, staggered by one golden angle per joint.
        float repeats=max(1.f,round(len/225)),scale=225*repeats/len;
        float at=fract(s*scale/225)*225;
        int cell=int(at>=5)+int(at>=13)+int(at>=26)+int(at>=47)
                 +int(at>=81)+int(at>=136);
        const float locks[8]={0,5,13,26,47,81,136,225};
        float width=locks[cell+1]-locks[cell],local=at-locks[cell];
        float nearest=min(local,width-local);
        float phase=(s-local/scale)*(6.2831853*max(1.f,round(repeats/5))/len);
        float opening=.64+.36*cos(phase+cell*2.39996323-.84*t);
        float rise=min(9.25f,.38f*width)*(2*nearest/width)*opening;
        float mid=z-11.5;
        front=11.5-rise;
        a=rail(mid+rise,.89,subpixel)*(.46+.64*u.x)+rail(mid-.382*rise,.56,subpixel)*(.14+.21*v.x);
        b=rail(mid-rise,1.04,subpixel)*(.42+.66*v.x)+rail(mid+.382*rise,.56,subpixel)*(.12+.19*u.x);
        float facet=saturate(rise-abs(mid))*(.04+.085*opening);
        a+=facet*(local<.5*width?1.f:.24f);
        b+=facet*(local<.5*width?.24f:1.f);
        pin=rail(mid,1.32,subpixel)*light(nearest/(scale*1.55));
    }else{
        float angle=s*6.2831853*round(len/211)/len-.68*t;
        front=10.6+9.25*sin(angle);
        for(int i=0;i<3;i++){
            float tint=i==0?.95:i==1?.06:.54,turn=angle+i*2.0943951,top=.5+.5*cos(turn);
            float dz=z-10.6-9.25*sin(turn);
            float fiber=rail(dz,.97,subpixel)*(.16+.41*top+(.26+.4*top)*mix(v.x,u.x,tint))+rail(dz-2.25,.5,subpixel)*(.06+.19*top);
            a+=tint*fiber;b+=(1-tint)*fiber;
        }
    }
    a+=(.052+.027*u.y+(.09+.032*sin(1.32*t))*u.x)*light((z-8)/9);
    b+=(.054+.029*v.y+(.084+.037*sin(.89*t+2))*v.x)*light((z-11)/11);
    float3 base=p[22]?float3(8):float3(3,8,17);
    float3 rgb=base+gain*(A*a+B*b)*saturate((27-z)/6)*saturate((z+4)/5);
    rgb+=gain*pin*(p[22]?float3(211):float3(255,198,94));
    if(p[15] && edge<3){
        float m=.5+.36*wave(s,len,720,-.38*t);
        rgb+=gain*(edge<1?1.f:edge<2?.5f:.19f)*(.36*mix(B,A,m)+.58*u.x*A+.48*v.x*B);
    }
    float period=2.35+p[17]*1.904,clock=fract(p[4]/period)*period;
    float start=2.35+p[18]*1.904;
    if(p[16]){
        float gate=(W-3*r+1.5707963*r+H*.5)/k;
        float lap=fract((gate-s)*(role==2?-1.f:1.f)/len);
        float dist=min(lap,1-lap)*len;
        float age=clock-(role?start+.382+lap*1.14:lap*2.35);
        float depth=mix(25.f,front,p[17]?smoothstep(0.f,70.f,dist):1.f);
        // When the main lap is the entire route its previous tail survives t=0.
        if(p[17]==0 && age<0) age+=period;
        if(age>=0 && age<.285){
            float power=trail(age,p[16]);
            float dz=z-depth;
            float twin=dz-8.5*sin(age*49-.91*p[4])*saturate(age*50)*saturate(1-age/.285);
            rgb+=power*(A*.42*light(dz/6)+mix(A,float3(255),.75)*rail(dz,1.9,subpixel)*1.5+B*rail(twin,1.4,subpixel));
        }
    }
    float margin=(W-x)/k;
    if(margin<32){
        for(int i=0;i<(role?1:int(p[17]));i++){
            float target=role?H*.5:H*p[23+i],dest=(target-H*.5)/k;
            float dy=(y-H*.5)/k;
            float span=abs(dest);
            float branch=length(float2(margin-20,dy-clamp(dy,min(0.f,dest),max(0.f,dest))));
            branch=min(branch,length(float2(max(0.f,margin-20),dy-dest)));
            float progress=(clamp(dy*sign(dest),0.f,span)+max(0.f,20-margin))/(span+20);
            float f=2.35+1.904*i;
            // The final returning arm begins 320 ms before the next lap.
            float returning=clock-f-1.584-.32*(1-progress);
            if(i==int(p[17])-1 && returning<0) returning+=period;
            float fire=role?trail(clock-start-.32-.062*margin/25,p[16])+trail(clock-start-1.522-.062*(1-margin/25),p[16]):
                trail(clock-f-.32*progress,p[16])+trail(returning,p[16]);
            float agePulse=p[30]-p[34];
            if(!role && agePulse>=0 && agePulse<.72 && (i==p[35] || p[17]==1)){
                float u=agePulse/.72;
                fire+=saturate(1-u)*light((progress-u)/.24);
            }
            float3 ink=i==0?A:B;
            rgb=mix(rgb,ink*(.66+.32*cos(progress*8-3*t)),rail(branch,1.2,subpixel));
            rgb+=fire*rail(branch,3,subpixel)*float3(255);
            rgb=mix(rgb,ink,1-smoothstep(2.f,3.f,length(float2(margin-4,dy-dest))));
        }
    }
    float alpha=1-smoothstep(min(36.f,p[21])-2,min(36.f,p[21]),edge);
    return half4(half3(saturate(rgb/255)*alpha),half(alpha));
}
