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
float t6=(effectTime*1.1);
float t7=(t6-0.05);
float t8=(uv.y-p2.y);
float t9=(uv.x-p2.x);
float t10=(t9*p2.w);
float t11=atan(t8,t10);
float t12=(p2.z*3.14159265359);
float t13=(t12/180.0);
float t14=(t11+t13);
float t15=(t14/6.28318530718);
float t16=(p1.y*0.5);
float t17=floor(t16);
float t18=max(2.0,t17);
float t19=(t15*t18);
float t20=floor(t19);
float t21=(t19-t20);
float t22=(0.025*p1.x);
float t23=(0.015+t22);
float t24=(t21-t23);
float t25=(t7-t24);
float t26=(t21+t23);
float t27=(t26-t24);
float t28=max(0.0001,t27);
float t29=(t25/t28);
float t30=max(t29,0.0);
float t31=min(t30,1.0);
float t32=(t31*t31);
float t33=(2.0*t31);
float t34=(3.0-t33);
float t35=(t32*t34);
float t36=(t0?0.0:t35);
float t37=(t3?1.0:t36);
float t38=max(t37,0.0);
float t39=min(t38,1.0);
float t40=max(t35,0.0);
float t41=min(t40,1.0);
float t42=(1.0-t41);
float t43=(t41*t42);
float t44=(t43*1.3);
float t45=(1.0-effectTime);
float t46=(t41*t45);
float t47=(t46*t45);
float t48=(t47*0.2);
float t49=(t44+t48);
float t50=(1.0*t49);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t39;
glowAmount=t50;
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
