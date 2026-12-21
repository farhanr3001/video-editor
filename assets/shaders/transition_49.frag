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
float t3=(t2*t2);
float t4=max(0.01,t3);
float t5=(p1.y/t4);
float t6=min(4000.0,t5);
float t7=(uv.x*t6);
float t8=floor(t7);
float t9=(t8+0.5);
float t10=(t9/t6);
float t11=(t0?uv.x:t10);
float t12=(t6/p2.w);
float t13=max(1.0,t12);
float t14=(uv.y*t13);
float t15=floor(t14);
float t16=(t15+0.5);
float t17=(t16/t13);
float t18=(t0?uv.y:t17);
bool t19=(effectTime>0.999999);
float t20=(t19?uv.x:t10);
float t21=(t19?uv.y:t17);
float t22=(effectTime-0.4);
float t23=max(0.0001,0.2);
float t24=(t22/t23);
float t25=max(t24,0.0);
float t26=min(t25,1.0);
float t27=(t26*t26);
float t28=(2.0*t26);
float t29=(3.0-t28);
float t30=(t27*t29);
float t31=(t0?0.0:t30);
float t32=(t19?1.0:t31);
float t33=max(t32,0.0);
float t34=min(t33,1.0);
uvA=vec2(t11,t18);
uvB=vec2(t20,t21);
weight=t34;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
