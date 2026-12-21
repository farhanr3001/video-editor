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
float t4=(t3?uv.x:uv.x);
float t5=(t3?uv.y:uv.y);
float t6=(p1.y+0.002);
float t7=(2.0*t6);
float t8=(1.0+t7);
float t9=(effectTime*t8);
float t10=(t9-t6);
float t11=(uv.x-0.5);
float t12=(t11*p2.w);
float t13=(uv.y-0.5);
float t14=(0.0-t13);
float t15=atan(t12,t14);
float t16=(t15/6.28318530718);
bool t17=(0.0>t16);
float t18=(t17?1.0:0.0);
float t19=(t16+t18);
float t20=(t19-t6);
float t21=(t10-t20);
float t22=(t19+t6);
float t23=(t22-t20);
float t24=max(0.0001,t23);
float t25=(t21/t24);
float t26=max(t25,0.0);
float t27=min(t26,1.0);
float t28=(t27*t27);
float t29=(2.0*t27);
float t30=(3.0-t29);
float t31=(t28*t30);
float t32=(t0?0.0:t31);
float t33=(t3?1.0:t32);
float t34=max(t33,0.0);
float t35=min(t34,1.0);
float t36=max(t31,0.0);
float t37=min(t36,1.0);
float t38=(1.0-t37);
float t39=(t37*t38);
float t40=(t39*1.3);
float t41=(1.0-effectTime);
float t42=(t37*t41);
float t43=(t42*t41);
float t44=(t43*0.2);
float t45=(t40+t44);
float t46=(p1.x*t45);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t35;
glowAmount=t46;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
float cover=max(SA(uv).a,SB(uv).a);
c.rgb=min(c.rgb+flatColour*glowAmount*cover,vec3(cover,cover,cover));
c.a=max(c.a,cover*min(1.,glowAmount));
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
