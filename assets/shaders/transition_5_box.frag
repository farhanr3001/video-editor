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
float t2=(effectTime*0.12);
float t3=(t2*p1.x);
float t4=(effectTime*3.14159265359);
float t5=sin(t4);
float t6=(t3*t5);
float t7=(uv.y-t6);
float t8=(t0?uv.y:t7);
bool t9=(effectTime>0.999999);
float t10=(t9?uv.x:uv.x);
float t11=(1.0-effectTime);
float t12=(t11*0.12);
float t13=(t12*p1.x);
float t14=(t13*t5);
float t15=(uv.y+t14);
float t16=(t9?uv.y:t15);
float t17=(effectTime*1.1);
float t18=(t17-0.05);
float t19=(0.14*p1.x);
float t20=(uv.x*p1.y);
float t21=(t20+p1.z);
float t22=sin(t21);
float t23=(t19*t22);
float t24=(t23*t5);
float t25=(uv.y+t24);
float t26=(t20*2.7);
float t27=sin(t26);
float t28=(0.05*t27);
float t29=(t25+t28);
float t30=(t29-0.04);
float t31=(t18-t30);
float t32=(t29+0.04);
float t33=(t32-t30);
float t34=max(0.0001,t33);
float t35=(t31/t34);
float t36=max(t35,0.0);
float t37=min(t36,1.0);
float t38=(t37*t37);
float t39=(2.0*t37);
float t40=(3.0-t39);
float t41=(t38*t40);
float t42=(t0?0.0:t41);
float t43=(t9?1.0:t42);
float t44=max(t43,0.0);
float t45=min(t44,1.0);
uvA=vec2(t1,t8);
uvB=vec2(t10,t16);
weight=t45;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
