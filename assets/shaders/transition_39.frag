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
float t1=(effectTime*p2.x);
float t2=(uv.x+t1);
float t3=(t0?uv.x:t2);
float t4=(effectTime*p2.y);
float t5=(uv.y+t4);
float t6=(t0?uv.y:t5);
bool t7=(effectTime>0.999999);
float t8=(t2-p2.x);
float t9=(t7?uv.x:t8);
float t10=(t5-p2.y);
float t11=(t7?uv.y:t10);
float t12=(t0?0.0:1.0);
float t13=(t7?1.0:t12);
float t14=max(t13,0.0);
float t15=min(t14,1.0);
float t16=(effectTime*3.14159265359);
float t17=sin(t16);
float t18=(p2.z*0.035);
float t19=(t17*t18);
float t20=(t19*p2.x);
float t21=(t19*p2.y);
uvA=vec2(t3,t6);
uvB=vec2(t9,t11);
weight=t15;
gainA=1.0;
blurA=vec2(t20,t21);
blurB=vec2(t20,t21);
vec4 ca=(SA(uvA+blurA*-1.000)+SA(uvA+blurA*-0.750)+SA(uvA+blurA*-0.500)+SA(uvA+blurA*-0.250)+SA(uvA+blurA*0.000)+SA(uvA+blurA*0.250)+SA(uvA+blurA*0.500)+SA(uvA+blurA*0.750)+SA(uvA+blurA*1.000))/9.;
vec4 cb=(SB(uvB+blurB*-1.000)+SB(uvB+blurB*-0.750)+SB(uvB+blurB*-0.500)+SB(uvB+blurB*-0.250)+SB(uvB+blurB*0.000)+SB(uvB+blurB*0.250)+SB(uvB+blurB*0.500)+SB(uvB+blurB*0.750)+SB(uvB+blurB*1.000))/9.;
vec4 c=ca*gainA+cb*weight;
c=min(c,vec4(1.,1.,1.,1.));
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
