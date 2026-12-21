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
float t1=(p1.x*0.08);
float t2=(effectTime*3.14159265359);
float t3=(t2*2.0);
float t4=sin(t3);
float t5=(t1*t4);
float t6=(1.0-effectTime);
float t7=(t5*t6);
float t8=(effectTime+t7);
float t9=(p2.z*3.14159265359);
float t10=(t9/180.0);
float t11=cos(t10);
float t12=(t8*t11);
float t13=(uv.x+t12);
float t14=(t0?uv.x:t13);
float t15=sin(t10);
float t16=(t8*t15);
float t17=(uv.y+t16);
float t18=(t0?uv.y:t17);
bool t19=(effectTime>0.999999);
float t20=(t13-t11);
float t21=(t19?uv.x:t20);
float t22=(t17-t15);
float t23=(t19?uv.y:t22);
bool t24=(t13>0.0);
float t25=(t24?1.0:0.0);
bool t26=(1.0>t13);
float t27=(t26?1.0:0.0);
float t28=(t25*t27);
bool t29=(t17>0.0);
float t30=(t29?1.0:0.0);
float t31=(t28*t30);
bool t32=(1.0>t17);
float t33=(t32?1.0:0.0);
float t34=(t31*t33);
float t35=(1.0-t34);
float t36=(t0?0.0:t35);
float t37=(t19?1.0:t36);
float t38=max(t37,0.0);
float t39=min(t38,1.0);
uvA=vec2(t14,t18);
uvB=vec2(t21,t23);
weight=t39;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
