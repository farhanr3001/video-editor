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
float t1=(p2.z*0.018);
float t2=(effectTime*3.14159265359);
float t3=sin(t2);
float t4=(t1*t3);
float t5=(effectTime*61.0);
float t6=sin(t5);
float t7=(t4*t6);
float t8=(uv.x+t7);
float t9=(t0?uv.x:t8);
float t10=(t7*0.4);
float t11=(effectTime*47.0);
float t12=cos(t11);
float t13=(t10*t12);
float t14=(uv.y+t13);
float t15=(t0?uv.y:t14);
bool t16=(effectTime>0.999999);
float t17=(t16?uv.x:t8);
float t18=(t16?uv.y:t14);
float t19=(effectTime-0.42);
float t20=max(0.0001,0.16);
float t21=(t19/t20);
float t22=max(t21,0.0);
float t23=min(t22,1.0);
float t24=(t23*t23);
float t25=(2.0*t23);
float t26=(3.0-t25);
float t27=(t24*t26);
float t28=(t0?0.0:t27);
float t29=(t16?1.0:t28);
float t30=max(t29,0.0);
float t31=min(t30,1.0);
float t32=(t3*p1.x);
uvA=vec2(t9,t15);
uvB=vec2(t17,t18);
weight=t31;
split=t32;
vec4 ca=splitTap(CA(uvA+vec2(split,0.)),CA(uvA),CA(uvA-vec2(split,0.)));
vec4 cb=splitTap(CB(uvB+vec2(split,0.)),CB(uvB),CB(uvB-vec2(split,0.)));
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
