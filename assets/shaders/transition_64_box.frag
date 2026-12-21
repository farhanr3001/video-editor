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
float t6=(effectTime*2.0);
float t7=max(2.0,p1.y);
float t8=(uv.x*t7);
float t9=floor(t8);
float t10=(t7/p2.w);
float t11=floor(t10);
float t12=max(2.0,t11);
float t13=(uv.y*t12);
float t14=floor(t13);
float t15=(t9+t14);
float t16=(t15*0.5);
float t17=floor(t16);
float t18=(t16-t17);
bool t19=(t18>0.25);
float t20=(t19?1.0:0.0);
float t21=(t6-t20);
float t22=max(t21,0.0);
float t23=min(t22,1.0);
float t24=(t23*0.5);
float t25=(0.0001*t23);
float t26=(t24+t25);
float t27=(t8-t9);
float t28=(t27-0.5);
float t29=abs(t28);
float t30=(t13-t14);
float t31=(t30-0.5);
float t32=abs(t31);
float t33=max(t29,t32);
bool t34=(t26>t33);
float t35=(t34?1.0:0.0);
float t36=(t0?0.0:t35);
float t37=(t3?1.0:t36);
float t38=max(t37,0.0);
float t39=min(t38,1.0);
float t40=max(t35,0.0);
float t41=min(t40,1.0);
float t42=(1.0-t41);
float t43=(t41*t42);
float t44=(t43*1.3);
float t45=(1.0-effectTime);
float t46=(t41*t45);
float t47=(t46*t45);
float t48=(t47*0.2);
float t49=(t44+t48);
float t50=(1.0*t49);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t39;
glowAmount=t50;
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
