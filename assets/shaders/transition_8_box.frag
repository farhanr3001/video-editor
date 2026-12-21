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
float t1=(effectTime*3.14159265359);
float t2=sin(t1);
float t3=(p1.x*t2);
float t4=(t3*0.025);
float t5=(uv.y*p1.y);
float t6=(t5*2.0);
float t7=(effectTime*17.0);
float t8=(t6+t7);
float t9=sin(t8);
float t10=(t5*3.0);
float t11=(effectTime*11.0);
float t12=(t10-t11);
float t13=sin(t12);
float t14=(t9+t13);
float t15=(t4*t14);
float t16=(uv.x+t15);
float t17=(t0?uv.x:t16);
float t18=(0.01*p1.x);
float t19=(t18*t2);
float t20=(uv.x*p1.y);
float t21=(effectTime*8.0);
float t22=(t20+t21);
float t23=sin(t22);
float t24=(t19*t23);
float t25=(uv.y+t24);
float t26=(t0?uv.y:t25);
bool t27=(effectTime>0.999999);
float t28=(uv.x-t15);
float t29=(t27?uv.x:t28);
float t30=(uv.y-t24);
float t31=(t27?uv.y:t30);
float t32=(t0?0.0:effectTime);
float t33=(t27?1.0:t32);
float t34=max(t33,0.0);
float t35=min(t34,1.0);
uvA=vec2(t17,t26);
uvB=vec2(t29,t31);
weight=t35;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
