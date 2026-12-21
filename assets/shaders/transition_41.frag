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
float t4=(1.0-effectTime);
float t5=(t4*p2.x);
float t6=(uv.x-t5);
float t7=(t3?uv.x:t6);
float t8=(t4*p2.y);
float t9=(uv.y-t8);
float t10=(t3?uv.y:t9);
bool t11=(t6>0.0);
float t12=(t11?1.0:0.0);
bool t13=(1.0>t6);
float t14=(t13?1.0:0.0);
float t15=(t12*t14);
bool t16=(t9>0.0);
float t17=(t16?1.0:0.0);
float t18=(t15*t17);
bool t19=(1.0>t9);
float t20=(t19?1.0:0.0);
float t21=(t18*t20);
float t22=(t0?0.0:t21);
float t23=(t3?1.0:t22);
float t24=max(t23,0.0);
float t25=min(t24,1.0);
float t26=(0.5-effectTime);
float t27=(uv.x-0.5);
float t28=(t27*p2.x);
float t29=(uv.y-0.5);
float t30=(t29*p2.y);
float t31=(t28+t30);
float t32=(t26-t31);
float t33=(t32-0.0);
float t34=max(0.0001,0.04);
float t35=(t33/t34);
float t36=max(t35,0.0);
float t37=min(t36,1.0);
float t38=(t37*t37);
float t39=(2.0*t37);
float t40=(3.0-t39);
float t41=(t38*t40);
float t42=(1.0-t41);
float t43=(1.0-t21);
float t44=(t42*t43);
float t45=(t44*0.45);
float t46=(t45*p2.z);
float t47=(effectTime-0.0);
float t48=max(0.0001,0.06);
float t49=(t47/t48);
float t50=max(t49,0.0);
float t51=min(t50,1.0);
float t52=(t51*t51);
float t53=(2.0*t51);
float t54=(3.0-t53);
float t55=(t52*t54);
float t56=(t46*t55);
uvA=vec2(t1,t2);
uvB=vec2(t7,t10);
weight=t25;
tintAmount=t56;
vec4 ca=SA(uvA);
vec4 cb=SB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
float cover=max(SA(uv).a,SB(uv).a);
c=mix(c,vec4(flatColour*cover,cover),clamp(tintAmount,0.,1.));
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
