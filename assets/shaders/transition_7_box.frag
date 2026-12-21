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
float t3=(t2*t2);
float t4=(uv.y-p2.y);
float t5=(t4*t4);
float t6=(t3+t5);
float t7=(t6+1e-08);
float t8=sqrt(t7);
float t9=max(0.01,t8);
float t10=(t2/t9);
float t11=(t10/p2.w);
float t12=(t8*p1.y);
float t13=(t12*5.0);
float t14=(effectTime*12.0);
float t15=(t13-t14);
float t16=sin(t15);
float t17=(effectTime*3.14159265359);
float t18=sin(t17);
float t19=(t16*t18);
float t20=(t19*p1.x);
float t21=(t20*0.035);
float t22=(effectTime*1.4);
float t23=(t22-0.1);
float t24=(t8-t23);
float t25=abs(t24);
float t26=(t25-0.02);
float t27=max(0.0001,0.18);
float t28=(t26/t27);
float t29=max(t28,0.0);
float t30=min(t29,1.0);
float t31=(t30*t30);
float t32=(2.0*t30);
float t33=(3.0-t32);
float t34=(t31*t33);
float t35=(1.0-t34);
float t36=(t21*t35);
float t37=(t11*t36);
float t38=(uv.x+t37);
float t39=(t0?uv.x:t38);
float t40=(t4/t9);
float t41=(t40*t36);
float t42=(uv.y+t41);
float t43=(t0?uv.y:t42);
bool t44=(effectTime>0.999999);
float t45=(uv.x-t37);
float t46=(t44?uv.x:t45);
float t47=(uv.y-t41);
float t48=(t44?uv.y:t47);
float t49=(effectTime*1.1);
float t50=(t49-0.05);
float t51=(t8/1.2);
float t52=(t51-0.025);
float t53=(t50-t52);
float t54=(t51+0.025);
float t55=(t54-t52);
float t56=max(0.0001,t55);
float t57=(t53/t56);
float t58=max(t57,0.0);
float t59=min(t58,1.0);
float t60=(t59*t59);
float t61=(2.0*t59);
float t62=(3.0-t61);
float t63=(t60*t62);
float t64=(t0?0.0:t63);
float t65=(t44?1.0:t64);
float t66=max(t65,0.0);
float t67=min(t66,1.0);
uvA=vec2(t39,t43);
uvB=vec2(t46,t48);
weight=t67;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
