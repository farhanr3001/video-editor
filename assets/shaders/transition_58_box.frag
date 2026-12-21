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
float t6=(t5*1.5);
float t7=(1.0+t6);
float t8=(t2/t7);
float t9=(p1.x*3.14159265359);
float t10=(t9*effectTime);
float t11=cos(t10);
float t12=(t8*t11);
float t13=(uv.y-p2.y);
float t14=(t13/t7);
float t15=sin(t10);
float t16=(t14*t15);
float t17=(t12-t16);
float t18=(t17/p2.w);
float t19=(p2.x+t18);
float t20=(t0?uv.x:t19);
float t21=(t8*t15);
float t22=(t14*t11);
float t23=(t21+t22);
float t24=(p2.y+t23);
float t25=(t0?uv.y:t24);
bool t26=(effectTime>0.999999);
float t27=(t10-t9);
float t28=cos(t27);
float t29=(t8*t28);
float t30=sin(t27);
float t31=(t14*t30);
float t32=(t29-t31);
float t33=(t32/p2.w);
float t34=(p2.x+t33);
float t35=(t26?uv.x:t34);
float t36=(t8*t30);
float t37=(t14*t28);
float t38=(t36+t37);
float t39=(p2.y+t38);
float t40=(t26?uv.y:t39);
float t41=(effectTime-0.4);
float t42=max(0.0001,0.2);
float t43=(t41/t42);
float t44=max(t43,0.0);
float t45=min(t44,1.0);
float t46=(t45*t45);
float t47=(2.0*t45);
float t48=(3.0-t47);
float t49=(t46*t48);
float t50=(t0?0.0:t49);
float t51=(t26?1.0:t50);
float t52=max(t51,0.0);
float t53=min(t52,1.0);
uvA=vec2(t20,t25);
uvB=vec2(t35,t40);
weight=t53;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
