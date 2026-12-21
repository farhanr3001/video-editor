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
float t1=(uv.x-0.5);
float t2=(p2.z*3.14159265359);
float t3=(t2/180.0);
float t4=cos(t3);
float t5=(t1*t4);
float t6=(uv.y-0.5);
float t7=sin(t3);
float t8=(t6*t7);
float t9=(t5+t8);
float t10=abs(t4);
float t11=abs(t7);
float t12=(t10+t11);
float t13=(0.5*t12);
float t14=(effectTime*2.0);
float t15=(t14*t13);
float t16=(t13-t15);
bool t17=(t9>t16);
float t18=(t9-t16);
float t19=(2.0*t18);
float t20=(t19*t4);
float t21=(uv.x-t20);
float t22=(t17?t21:uv.x);
float t23=(t0?uv.x:t22);
float t24=(t19*t7);
float t25=(uv.y-t24);
float t26=(t17?t25:uv.y);
float t27=(t0?uv.y:t26);
bool t28=(effectTime>0.999999);
float t29=(t28?uv.x:uv.x);
float t30=(t28?uv.y:uv.y);
bool t31=(t21>0.0);
float t32=(t31?1.0:0.0);
bool t33=(1.0>t21);
float t34=(t33?1.0:0.0);
float t35=(t32*t34);
bool t36=(t25>0.0);
float t37=(t36?1.0:0.0);
float t38=(t35*t37);
bool t39=(1.0>t25);
float t40=(t39?1.0:0.0);
float t41=(t38*t40);
float t42=(0.1*p1.x);
float t43=(0.22+t42);
bool t44=(t43>t18);
float t45=(t44?1.0:0.0);
float t46=(t41*t45);
float t47=(1.0-t46);
float t48=(t17?t47:0.0);
float t49=(t0?0.0:t48);
float t50=(t28?1.0:t49);
float t51=max(t50,0.0);
float t52=min(t51,1.0);
uvA=vec2(t23,t27);
uvB=vec2(t29,t30);
weight=t52;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
