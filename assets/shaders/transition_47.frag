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
float t2=(effectTime*2.0);
float t3=(t2*p1.y);
float t4=floor(t3);
float t5=(t3-t4);
float t6=(uv.y-t5);
float t7=floor(t6);
float t8=(t6-t7);
float t9=(t0?uv.y:t8);
bool t10=(effectTime>0.999999);
float t11=(t10?uv.x:uv.x);
float t12=(t10?uv.y:t8);
bool t13=(effectTime>0.5);
float t14=(t13?1.0:0.0);
float t15=(t0?0.0:t14);
float t16=(t10?1.0:t15);
float t17=max(t16,0.0);
float t18=min(t17,1.0);
float t19=abs(t6);
float t20=(t19-0.012);
float t21=max(0.0001,0.008);
float t22=(t20/t21);
float t23=max(t22,0.0);
float t24=min(t23,1.0);
float t25=(t24*t24);
float t26=(2.0*t24);
float t27=(3.0-t26);
float t28=(t25*t27);
float t29=(1.0-t28);
float t30=(effectTime-0.0);
float t31=max(0.0001,0.03);
float t32=(t30/t31);
float t33=max(t32,0.0);
float t34=min(t33,1.0);
float t35=(t34*t34);
float t36=(2.0*t34);
float t37=(3.0-t36);
float t38=(t35*t37);
float t39=(t29*t38);
float t40=(1.0-effectTime);
float t41=(t40-0.0);
float t42=(t41/t31);
float t43=max(t42,0.0);
float t44=min(t43,1.0);
float t45=(t44*t44);
float t46=(2.0*t44);
float t47=(3.0-t46);
float t48=(t45*t47);
float t49=(t39*t48);
uvA=vec2(t1,t9);
uvB=vec2(t11,t12);
weight=t18;
tintAmount=t49;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
float cover=max(SA(uv).a,SB(uv).a);
c=mix(c,vec4(flatColour*cover,cover),clamp(tintAmount,0.,1.));
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
