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
float t1=(uv.x-0.5);
float t2=(effectTime*effectTime);
float t3=(p1.x-1.0);
float t4=(t2*t3);
float t5=(t4*1.6);
float t6=(1.0+t5);
float t7=(t1/t6);
float t8=(0.5+t7);
float t9=(t0?uv.x:t8);
float t10=(uv.y-0.5);
float t11=(t10/t6);
float t12=(0.5+t11);
float t13=(t0?uv.y:t12);
bool t14=(effectTime>0.999999);
float t15=(1.0-effectTime);
float t16=(t15*t15);
float t17=(t16*t3);
float t18=(t17*1.6);
float t19=(1.0+t18);
float t20=(t1/t19);
float t21=(0.5+t20);
float t22=(t14?uv.x:t21);
float t23=(t10/t19);
float t24=(0.5+t23);
float t25=(t14?uv.y:t24);
float t26=(effectTime-0.38);
float t27=max(0.0001,0.24);
float t28=(t26/t27);
float t29=max(t28,0.0);
float t30=min(t29,1.0);
float t31=(t30*t30);
float t32=(2.0*t30);
float t33=(3.0-t32);
float t34=(t31*t33);
float t35=(t0?0.0:t34);
float t36=(t14?1.0:t35);
float t37=max(t36,0.0);
float t38=min(t37,1.0);
float t39=(effectTime*3.14159265359);
float t40=sin(t39);
float t41=(t40*0.45);
float t42=(t41*p2.z);
uvA=vec2(t9,t13);
uvB=vec2(t22,t25);
weight=t38;
blurA=vec2(t42,0.0);
blurB=vec2(t42,0.0);
vec4 ca=(CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.0000))+CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.1250))+CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.2500))+CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.3750))+CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.5000))+CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.6250))+CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.7500))+CA(vec2(.5,.5)+(uvA-vec2(.5,.5))*(1.-blurA.x*0.8750)))/8.;
vec4 cb=(CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.0000))+CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.1250))+CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.2500))+CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.3750))+CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.5000))+CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.6250))+CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.7500))+CB(vec2(.5,.5)+(uvB-vec2(.5,.5))*(1.-blurB.x*0.8750)))/8.;
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
