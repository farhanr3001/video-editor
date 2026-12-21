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
float t8=(uv.x-0.5);
float t9=(p2.z*3.14159265359);
float t10=(t9/180.0);
float t11=cos(t10);
float t12=(t8*t11);
float t13=(uv.y-0.5);
float t14=sin(t10);
float t15=(t13*t14);
float t16=(t12+t15);
float t17=(t16+0.5);
float t18=(t17*p1.y);
float t19=floor(t18);
float t20=float((uint(int(t19))*uint(int(1973.0)))&65535u);
float t21=float((uint(int(p1.z))*uint(int(9277.0)))&65535u);
float t22=float((uint(int(t20))^uint(int(t21)))&65535u);
float t23=float((uint(int(p1.z))*uint(int(26699.0)))&65535u);
float t24=float((uint(int(t22))^uint(int(t23)))&65535u);
float t25=(t24/128.0);
float t26=floor(t25);
float t27=float((uint(int(t24))^uint(int(t26)))&65535u);
float t28=float((uint(int(t27))*uint(int(40503.0)))&65535u);
float t29=(t28/512.0);
float t30=floor(t29);
float t31=float((uint(int(t28))^uint(int(t30)))&65535u);
float t32=float((uint(int(t31))*uint(int(57005.0)))&65535u);
float t33=(t32/65535.0);
float t34=(t33-0.5);
float t35=(t34+0.5);
float t36=(t35-0.01);
float t37=(t7-t36);
float t38=(t35+0.01);
float t39=(t38-t36);
float t40=max(0.0001,t39);
float t41=(t37/t40);
float t42=max(t41,0.0);
float t43=min(t42,1.0);
float t44=(t43*t43);
float t45=(2.0*t43);
float t46=(3.0-t45);
float t47=(t44*t46);
float t48=(t0?0.0:t47);
float t49=(t3?1.0:t48);
float t50=max(t49,0.0);
float t51=min(t50,1.0);
float t52=max(t47,0.0);
float t53=min(t52,1.0);
float t54=(1.0-t53);
float t55=(t53*t54);
float t56=(t55*1.3);
float t57=(1.0-effectTime);
float t58=(t53*t57);
float t59=(t58*t57);
float t60=(t59*0.2);
float t61=(t56+t60);
float t62=(1.0*t61);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t51;
glowAmount=t62;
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
