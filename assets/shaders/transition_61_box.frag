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
float t1=(uv.y*p1.y);
float t2=(t1*3.0);
float t3=floor(t2);
float t4=float((uint(int(t3))*uint(int(1973.0)))&65535u);
float t5=(effectTime*14.0);
float t6=floor(t5);
float t7=(t6+p1.z);
float t8=float((uint(int(t7))*uint(int(9277.0)))&65535u);
float t9=float((uint(int(t4))^uint(int(t8)))&65535u);
float t10=float((uint(int(p1.z))*uint(int(26699.0)))&65535u);
float t11=float((uint(int(t9))^uint(int(t10)))&65535u);
float t12=(t11/128.0);
float t13=floor(t12);
float t14=float((uint(int(t11))^uint(int(t13)))&65535u);
float t15=float((uint(int(t14))*uint(int(40503.0)))&65535u);
float t16=(t15/512.0);
float t17=floor(t16);
float t18=float((uint(int(t15))^uint(int(t17)))&65535u);
float t19=float((uint(int(t18))*uint(int(57005.0)))&65535u);
float t20=(t19/65535.0);
float t21=(t20-0.5);
float t22=(t21+0.5);
float t23=(t22-0.5);
float t24=(t23*p1.x);
float t25=(t24*0.5);
float t26=(effectTime*3.14159265359);
float t27=sin(t26);
float t28=(t25*t27);
float t29=(uv.x+t28);
float t30=(t0?uv.x:t29);
float t31=(t0?uv.y:uv.y);
bool t32=(effectTime>0.999999);
float t33=(t32?uv.x:t29);
float t34=(t32?uv.y:uv.y);
float t35=(p1.z+7.0);
float t36=float((uint(int(t35))*uint(int(9277.0)))&65535u);
float t37=float((uint(int(t4))^uint(int(t36)))&65535u);
float t38=float((uint(int(t37))^uint(int(t10)))&65535u);
float t39=(t38/128.0);
float t40=floor(t39);
float t41=float((uint(int(t38))^uint(int(t40)))&65535u);
float t42=float((uint(int(t41))*uint(int(40503.0)))&65535u);
float t43=(t42/512.0);
float t44=floor(t43);
float t45=float((uint(int(t42))^uint(int(t44)))&65535u);
float t46=float((uint(int(t45))*uint(int(57005.0)))&65535u);
float t47=(t46/65535.0);
float t48=(t47-0.5);
float t49=(t48+0.5);
float t50=(t49*0.6);
float t51=(t50+0.2);
float t52=(t51-0.02);
float t53=(effectTime-t52);
float t54=(t51+0.02);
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
float t65=(t32?1.0:t64);
float t66=max(t65,0.0);
float t67=min(t66,1.0);
uvA=vec2(t30,t31);
uvB=vec2(t33,t34);
weight=t67;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
