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
float t1=(uv.x*p1.y);
float t2=floor(t1);
float t3=(t2+0.5);
float t4=(t1-t2);
float t5=(t4-0.5);
float t6=float((uint(int(t2))*uint(int(1973.0)))&65535u);
float t7=(p1.y/p2.w);
float t8=floor(t7);
float t9=max(2.0,t8);
float t10=(uv.y*t9);
float t11=floor(t10);
float t12=float((uint(int(t11))*uint(int(9277.0)))&65535u);
float t13=float((uint(int(t6))^uint(int(t12)))&65535u);
float t14=float((uint(int(p1.z))*uint(int(26699.0)))&65535u);
float t15=float((uint(int(t13))^uint(int(t14)))&65535u);
float t16=(t15/128.0);
float t17=floor(t16);
float t18=float((uint(int(t15))^uint(int(t17)))&65535u);
float t19=float((uint(int(t18))*uint(int(40503.0)))&65535u);
float t20=(t19/512.0);
float t21=floor(t20);
float t22=float((uint(int(t19))^uint(int(t21)))&65535u);
float t23=float((uint(int(t22))*uint(int(57005.0)))&65535u);
float t24=(t23/65535.0);
float t25=(t24-0.5);
float t26=(t25+0.5);
float t27=(t26*0.45);
float t28=(effectTime-t27);
float t29=(t28/0.55);
float t30=max(t29,0.0);
float t31=min(t30,1.0);
float t32=(t31*3.14159265359);
float t33=cos(t32);
float t34=abs(t33);
float t35=max(0.025,t34);
float t36=(t5/t35);
float t37=(t3+t36);
float t38=(t37/p1.y);
float t39=(t0?uv.x:t38);
float t40=(t0?uv.y:uv.y);
bool t41=(effectTime>0.999999);
float t42=(t41?uv.x:t38);
float t43=(t41?uv.y:uv.y);
bool t44=(t31>0.5);
float t45=(t35*0.5);
float t46=abs(t5);
bool t47=(t45>t46);
float t48=(t47?1.0:0.0);
float t49=(1.0-t48);
float t50=(t44?1.0:t49);
float t51=(t0?0.0:t50);
float t52=(t41?1.0:t51);
float t53=max(t52,0.0);
float t54=min(t53,1.0);
uvA=vec2(t39,t40);
uvB=vec2(t42,t43);
weight=t54;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
