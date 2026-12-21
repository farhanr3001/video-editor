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
float t3=(t2/p2.w);
float t4=(effectTime*3.14159265359);
float t5=sin(t4);
float t6=(t5*p1.x);
float t7=(t6*2.0);
float t8=(1.0+t7);
float t9=(t3/t8);
float t10=(p2.x+t9);
float t11=(t0?uv.x:t10);
float t12=(uv.y-p2.y);
float t13=(t12/t8);
float t14=(p2.y+t13);
float t15=(t0?uv.y:t14);
bool t16=(effectTime>0.999999);
float t17=(t2/t8);
float t18=(t6*0.15);
float t19=cos(t18);
float t20=(t17*t19);
float t21=sin(t18);
float t22=(t13*t21);
float t23=(t20-t22);
float t24=(t23/p2.w);
float t25=(p2.x+t24);
float t26=(t16?uv.x:t25);
float t27=(t17*t21);
float t28=(t13*t19);
float t29=(t27+t28);
float t30=(p2.y+t29);
float t31=(t16?uv.y:t30);
float t32=(t0?0.0:effectTime);
float t33=(t16?1.0:t32);
float t34=max(t33,0.0);
float t35=min(t34,1.0);
uvA=vec2(t11,t15);
uvB=vec2(t26,t31);
weight=t35;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
