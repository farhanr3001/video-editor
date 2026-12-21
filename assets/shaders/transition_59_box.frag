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
float t1=(uv.x-p2.x);
float t2=(effectTime*effectTime);
float t3=(t2*p1.x);
float t4=(t3*4.0);
float t5=(1.0+t4);
float t6=(t1/t5);
float t7=(p2.x+t6);
float t8=(t0?uv.x:t7);
float t9=(uv.y-p2.y);
float t10=(t9/t5);
float t11=(p2.y+t10);
float t12=(t0?uv.y:t11);
bool t13=(effectTime>0.999999);
float t14=(1.0-effectTime);
float t15=(t14*t14);
float t16=(t15*p1.x);
float t17=(t16*4.0);
float t18=(1.0+t17);
float t19=(t1/t18);
float t20=(p2.x+t19);
float t21=(t13?uv.x:t20);
float t22=(t9/t18);
float t23=(p2.y+t22);
float t24=(t13?uv.y:t23);
float t25=(effectTime-0.47);
float t26=max(0.0001,0.06);
float t27=(t25/t26);
float t28=max(t27,0.0);
float t29=min(t28,1.0);
float t30=(t29*t29);
float t31=(2.0*t29);
float t32=(3.0-t31);
float t33=(t30*t32);
float t34=(t0?0.0:t33);
float t35=(t13?1.0:t34);
float t36=max(t35,0.0);
float t37=min(t36,1.0);
uvA=vec2(t8,t12);
uvB=vec2(t21,t24);
weight=t37;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
