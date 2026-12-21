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
float t16=(t10*t10);
float t17=(t8*t8);
float t18=(t16+t17);
float t19=(t18+1e-08);
float t20=sqrt(t19);
float t21=(t20*p1.y);
float t22=(t21*0.12);
float t23=(t15+t22);
float t24=floor(t23);
float t25=(t23-t24);
float t26=(t25-0.03);
float t27=(t7-t26);
float t28=(t25+0.03);
float t29=(t28-t26);
float t30=max(0.0001,t29);
float t31=(t27/t30);
float t32=max(t31,0.0);
float t33=min(t32,1.0);
float t34=(t33*t33);
float t35=(2.0*t33);
float t36=(3.0-t35);
float t37=(t34*t36);
float t38=(t0?0.0:t37);
float t39=(t3?1.0:t38);
float t40=max(t39,0.0);
float t41=min(t40,1.0);
float t42=max(t37,0.0);
float t43=min(t42,1.0);
float t44=(1.0-t43);
float t45=(t43*t44);
float t46=(t45*1.3);
float t47=(1.0-effectTime);
float t48=(t43*t47);
float t49=(t48*t47);
float t50=(t49*0.2);
float t51=(t46+t50);
float t52=(1.0*t51);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t41;
glowAmount=t52;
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
