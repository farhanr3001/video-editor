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
float t1=(t0?uv.x:uv.x);
float t2=(t0?uv.y:uv.y);
bool t3=(effectTime>0.999999);
float t4=(effectTime*3.14159265359);
float t5=sin(t4);
float t6=max(0.02,t5);
float t7=(t6*2.0);
float t8=(p1.y/t7);
float t9=max(2.0,t8);
float t10=(uv.x*t9);
float t11=floor(t10);
float t12=(t11+0.5);
float t13=(t12/t9);
float t14=(t13-uv.x);
float t15=(t5*p1.x);
float t16=(t15*0.5);
float t17=(t14*t16);
float t18=(uv.x+t17);
float t19=(t3?uv.x:t18);
float t20=(uv.y*t9);
float t21=(t20/p2.w);
float t22=floor(t21);
float t23=(t22+0.5);
float t24=(t9/p2.w);
float t25=(t23/t24);
float t26=(t25-uv.y);
float t27=(t26*t16);
float t28=(uv.y+t27);
float t29=(t3?uv.y:t28);
float t30=(effectTime-0.15);
float t31=max(0.0001,0.7);
float t32=(t30/t31);
float t33=max(t32,0.0);
float t34=min(t33,1.0);
float t35=(t34*t34);
float t36=(2.0*t34);
float t37=(3.0-t36);
float t38=(t35*t37);
float t39=(t0?0.0:t38);
float t40=(t3?1.0:t39);
float t41=max(t40,0.0);
float t42=min(t41,1.0);
uvA=vec2(t1,t2);
uvB=vec2(t19,t29);
weight=t42;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
