#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {mat4 qt_Matrix;float qt_Opacity;float effectTime;vec4 box;vec4 tint;vec4 flags;vec4 more;vec4 p1;vec4 p2;};
layout(binding=1) uniform sampler2D sourceA;
layout(binding=2) uniform sampler2D sourceB;
bool outside(vec2 q){return any(lessThan(q,vec2(0.)))||any(greaterThan(q,vec2(1.)));}
vec2 placed(vec2 q){if(more.y>.5)q.x=1.-q.x;if(more.z>.5)q.y=1.-q.y;return box.xy+q*box.zw;}
vec4 SA(vec2 q){if(flags.x<.5||outside(q))return vec4(0.);return textureLod(sourceA,placed(q),0.);}
vec4 SB(vec2 q){if(flags.y<.5||outside(q))return vec4(0.);return textureLod(sourceB,placed(q),0.);}
vec4 CA(vec2 q){return SA(clamp(q,vec2(0.),vec2(1.)));}
vec4 CB(vec2 q){return SB(clamp(q,vec2(0.),vec2(1.)));}
vec4 splitTap(vec4 r,vec4 g,vec4 b){return vec4(r.r,g.g,b.b,max(g.a,max(r.r,b.b)));}
void main(){
 vec2 uv=(qt_TexCoord0-box.xy)/max(box.zw,vec2(.000001));
 if(outside(uv)||flags.x+flags.y<.5){fragColor=vec4(0.);return;}
 vec2 uvA=uv,uvB=uv,blurA=vec2(0.),blurB=vec2(0.);float weight=effectTime,gainA=1.,tintAmount=0.,glowAmount=0.,split=0.;vec3 flatColour=tint.rgb;
bool t0=(1e-06>effectTime);
float t1=(effectTime-0.0);
float t2=max(0.0001,1.0);
float t3=(t1/t2);
float t4=max(t3,0.0);
float t5=min(t4,1.0);
float t6=(t5*t5);
float t7=(2.0*t5);
float t8=(3.0-t7);
float t9=(t6*t8);
float t10=(t9*p2.x);
float t11=(uv.x+t10);
float t12=(t0?uv.x:t11);
float t13=(t9*p2.y);
float t14=(uv.y+t13);
float t15=(t0?uv.y:t14);
bool t16=(effectTime>0.999999);
float t17=(t11-p2.x);
float t18=(t16?uv.x:t17);
float t19=(t14-p2.y);
float t20=(t16?uv.y:t19);
float t21=(t0?0.0:1.0);
float t22=(t16?1.0:t21);
float t23=max(t22,0.0);
float t24=min(t23,1.0);
float t25=(effectTime*3.14159265359);
float t26=sin(t25);
float t27=(p1.x*0.3);
float t28=(t26*t27);
float t29=(t28*p2.x);
float t30=(t28*p2.y);
uvA=vec2(t12,t15);
uvB=vec2(t18,t20);
weight=t24;
gainA=1.0;
blurA=vec2(t29,t30);
blurB=vec2(t29,t30);
vec4 ca=(SA(uvA+blurA*-1.000)+SA(uvA+blurA*-0.750)+SA(uvA+blurA*-0.500)+SA(uvA+blurA*-0.250)+SA(uvA+blurA*0.000)+SA(uvA+blurA*0.250)+SA(uvA+blurA*0.500)+SA(uvA+blurA*0.750)+SA(uvA+blurA*1.000))/9.;
vec4 cb=(SB(uvB+blurB*-1.000)+SB(uvB+blurB*-0.750)+SB(uvB+blurB*-0.500)+SB(uvB+blurB*-0.250)+SB(uvB+blurB*0.000)+SB(uvB+blurB*0.250)+SB(uvB+blurB*0.500)+SB(uvB+blurB*0.750)+SB(uvB+blurB*1.000))/9.;
vec4 c=ca*gainA+cb*weight;
c=min(c,vec4(1.,1.,1.,1.));
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
