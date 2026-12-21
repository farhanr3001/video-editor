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
float t8=(p2.z*3.14159265359);
float t9=(t8/180.0);
float t10=(t9+0.785398163397);
float t11=cos(t10);
float t12=(uv.x*t11);
float t13=sin(t10);
float t14=(uv.y*t13);
float t15=(t12+t14);
float t16=min(0.0,t11);
float t17=(t15-t16);
float t18=min(0.0,t13);
float t19=(t17-t18);
float t20=abs(t11);
float t21=abs(t13);
float t22=(t20+t21);
float t23=max(0.1,t22);
float t24=(t19/t23);
float t25=(0.025*p1.x);
float t26=(0.015+t25);
float t27=(t24-t26);
float t28=(t7-t27);
float t29=(t24+t26);
float t30=(t29-t27);
float t31=max(0.0001,t30);
float t32=(t28/t31);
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
float t43=max(t38,0.0);
float t44=min(t43,1.0);
float t45=(1.0-t44);
float t46=(t44*t45);
float t47=(t46*1.3);
float t48=(1.0-effectTime);
float t49=(t44*t48);
float t50=(t49*t48);
float t51=(t50*0.2);
float t52=(t47+t51);
float t53=(1.0*t52);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t42;
glowAmount=t53;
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
