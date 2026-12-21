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
float t8=(uv.x-p2.x);
float t9=(t8*p2.w);
float t10=(t9*t9);
float t11=(uv.y-p2.y);
float t12=(t11*t11);
float t13=(t10+t12);
float t14=(t13+1e-08);
float t15=sqrt(t14);
float t16=(1.0-p2.x);
float t17=max(p2.x,t16);
float t18=(t17*p2.w);
float t19=pow(t18,2.0);
float t20=(1.0-p2.y);
float t21=max(p2.y,t20);
float t22=pow(t21,2.0);
float t23=(t19+t22);
float t24=sqrt(t23);
float t25=max(0.1,t24);
float t26=(t15/t25);
float t27=(0.025*p1.x);
float t28=(0.015+t27);
float t29=(t26-t28);
float t30=(t7-t29);
float t31=(t26+t28);
float t32=(t31-t29);
float t33=max(0.0001,t32);
float t34=(t30/t33);
float t35=max(t34,0.0);
float t36=min(t35,1.0);
float t37=(t36*t36);
float t38=(2.0*t36);
float t39=(3.0-t38);
float t40=(t37*t39);
float t41=(t0?0.0:t40);
float t42=(t3?1.0:t41);
float t43=max(t42,0.0);
float t44=min(t43,1.0);
float t45=max(t40,0.0);
float t46=min(t45,1.0);
float t47=(1.0-t46);
float t48=(t46*t47);
float t49=(t48*1.3);
float t50=(1.0-effectTime);
float t51=(t46*t50);
float t52=(t51*t50);
float t53=(t52*0.2);
float t54=(t49+t53);
float t55=(1.0*t54);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t44;
glowAmount=t55;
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
