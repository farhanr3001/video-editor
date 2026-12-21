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
bool t1=(0.5>effectTime);
float t2=(uv.x-0.5);
float t3=(effectTime*3.14159265359);
float t4=cos(t3);
float t5=abs(t4);
float t6=max(0.02,t5);
float t7=(t2/t6);
float t8=(0.5+t7);
float t9=(t1?t8:uv.x);
float t10=(t0?uv.x:t9);
float t11=(t0?uv.y:uv.y);
bool t12=(effectTime>0.999999);
float t13=(t1?uv.x:t8);
float t14=(t12?uv.x:t13);
float t15=(t12?uv.y:uv.y);
bool t16=(t8>0.0);
float t17=(t16?1.0:0.0);
bool t18=(1.0>t8);
float t19=(t18?1.0:0.0);
float t20=(t17*t19);
bool t21=(uv.y>0.0);
float t22=(t21?1.0:0.0);
float t23=(t20*t22);
bool t24=(1.0>uv.y);
float t25=(t24?1.0:0.0);
float t26=(t23*t25);
float t27=(1.0-t26);
float t28=(t1?t27:t26);
float t29=(t0?0.0:t28);
float t30=(t12?1.0:t29);
float t31=max(t30,0.0);
float t32=min(t31,1.0);
uvA=vec2(t10,t11);
uvB=vec2(t14,t15);
weight=t32;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
