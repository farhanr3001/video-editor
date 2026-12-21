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
float t1=(uv.x-p2.x);
float t2=(t1*p2.w);
float t3=(effectTime*3.14159265359);
float t4=sin(t3);
float t5=(t4*p1.x);
float t6=(t5*0.1);
float t7=(1.0+t6);
float t8=(t2/t7);
float t9=(t2*t2);
float t10=(uv.y-p2.y);
float t11=(t10*t10);
float t12=(t9+t11);
float t13=(t12+1e-08);
float t14=sqrt(t13);
float t15=max(t14,0.0);
float t16=min(t15,1.0);
float t17=(1.0-t16);
float t18=(t5*t17);
float t19=(t18*3.14159265359);
float t20=(t19*0.65);
float t21=cos(t20);
float t22=(t8*t21);
float t23=(t10/t7);
float t24=sin(t20);
float t25=(t23*t24);
float t26=(t22-t25);
float t27=(t26/p2.w);
float t28=(p2.x+t27);
float t29=(t0?uv.x:t28);
float t30=(t8*t24);
float t31=(t23*t21);
float t32=(t30+t31);
float t33=(p2.y+t32);
float t34=(t0?uv.y:t33);
bool t35=(effectTime>0.999999);
float t36=(t20*-1.0);
float t37=cos(t36);
float t38=(t8*t37);
float t39=sin(t36);
float t40=(t23*t39);
float t41=(t38-t40);
float t42=(t41/p2.w);
float t43=(p2.x+t42);
float t44=(t35?uv.x:t43);
float t45=(t8*t39);
float t46=(t23*t37);
float t47=(t45+t46);
float t48=(p2.y+t47);
float t49=(t35?uv.y:t48);
float t50=(t0?0.0:effectTime);
float t51=(t35?1.0:t50);
float t52=max(t51,0.0);
float t53=min(t52,1.0);
uvA=vec2(t29,t34);
uvB=vec2(t44,t49);
weight=t53;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
