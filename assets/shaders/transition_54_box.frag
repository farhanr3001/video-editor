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
float t2=(p2.z*3.14159265359);
float t3=(t2/180.0);
float t4=cos(t3);
float t5=(t1*t4);
float t6=(uv.y-0.5);
float t7=sin(t3);
float t8=(t6*t7);
float t9=(t5+t8);
bool t10=(t9>0.0);
float t11=(t10?1.0:-1.0);
float t12=(t11*effectTime);
float t13=(t12*0.5);
float t14=(t13*t4);
float t15=(uv.x-t14);
float t16=(t0?uv.x:t15);
float t17=(t13*t7);
float t18=(uv.y-t17);
float t19=(t0?uv.y:t18);
bool t20=(effectTime>0.999999);
float t21=(t20?uv.x:uv.x);
float t22=(t20?uv.y:uv.y);
float t23=(t15-0.5);
float t24=(t23*t4);
float t25=(t18-0.5);
float t26=(t25*t7);
float t27=(t24+t26);
float t28=(t9*t27);
bool t29=(t28>0.0);
float t30=(t29?1.0:0.0);
bool t31=(t15>0.0);
float t32=(t31?1.0:0.0);
bool t33=(1.0>t15);
float t34=(t33?1.0:0.0);
float t35=(t32*t34);
bool t36=(t18>0.0);
float t37=(t36?1.0:0.0);
float t38=(t35*t37);
bool t39=(1.0>t18);
float t40=(t39?1.0:0.0);
float t41=(t38*t40);
float t42=(t30*t41);
float t43=(1.0-t42);
float t44=(t0?0.0:t43);
float t45=(t20?1.0:t44);
float t46=max(t45,0.0);
float t47=min(t46,1.0);
uvA=vec2(t16,t19);
uvB=vec2(t21,t22);
weight=t47;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
