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
float t8=(uv.x*p1.y);
float t9=floor(t8);
float t10=float((uint(int(t9))*uint(int(1973.0)))&65535u);
float t11=(uv.y*p1.y);
float t12=(t11/p2.w);
float t13=floor(t12);
float t14=float((uint(int(t13))*uint(int(9277.0)))&65535u);
float t15=float((uint(int(t10))^uint(int(t14)))&65535u);
float t16=float((uint(int(p1.z))*uint(int(26699.0)))&65535u);
float t17=float((uint(int(t15))^uint(int(t16)))&65535u);
float t18=(t17/128.0);
float t19=floor(t18);
float t20=float((uint(int(t17))^uint(int(t19)))&65535u);
float t21=float((uint(int(t20))*uint(int(40503.0)))&65535u);
float t22=(t21/512.0);
float t23=floor(t22);
float t24=float((uint(int(t21))^uint(int(t23)))&65535u);
float t25=float((uint(int(t24))*uint(int(57005.0)))&65535u);
float t26=(t25/65535.0);
float t27=(t26-0.5);
float t28=(t27+0.5);
float t29=(t28-0.015);
float t30=(t7-t29);
float t31=(t28+0.015);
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
