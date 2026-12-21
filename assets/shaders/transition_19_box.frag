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
float t16=atan(t11,t9);
float t17=(p2.z*3.14159265359);
float t18=(t17/180.0);
float t19=(t16+t18);
float t20=(effectTime*0.25);
float t21=(t19+t20);
float t22=floor(p1.y);
float t23=max(3.0,t22);
float t24=(t21*t23);
float t25=cos(t24);
float t26=(0.22*t25);
float t27=(0.75+t26);
float t28=(t15/t27);
float t29=max(1.0,p2.w);
float t30=(t28/t29);
float t31=(0.02*p1.x);
float t32=(0.02+t31);
float t33=(t30-t32);
float t34=(t7-t33);
float t35=(t30+t32);
float t36=(t35-t33);
float t37=max(0.0001,t36);
float t38=(t34/t37);
float t39=max(t38,0.0);
float t40=min(t39,1.0);
float t41=(t40*t40);
float t42=(2.0*t40);
float t43=(3.0-t42);
float t44=(t41*t43);
float t45=(t0?0.0:t44);
float t46=(t3?1.0:t45);
float t47=max(t46,0.0);
float t48=min(t47,1.0);
float t49=max(t44,0.0);
float t50=min(t49,1.0);
float t51=(1.0-t50);
float t52=(t50*t51);
float t53=(t52*1.3);
float t54=(1.0-effectTime);
float t55=(t50*t54);
float t56=(t55*t54);
float t57=(t56*0.2);
float t58=(t53+t57);
float t59=(1.0*t58);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t48;
glowAmount=t59;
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
