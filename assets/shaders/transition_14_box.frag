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
float t6=(p1.y/p2.w);
float t7=floor(t6);
float t8=max(2.0,t7);
float t9=(uv.y*t8);
float t10=floor(t9);
float t11=(t10/t8);
float t12=(t11*0.45);
float t13=(effectTime-t12);
float t14=(t13/0.55);
float t15=max(t14,0.0);
float t16=min(t15,1.0);
float t17=(t16*3.14159265359);
float t18=cos(t17);
float t19=abs(t18);
float t20=max(0.025,t19);
float t21=(t5/t20);
float t22=(t3+t21);
float t23=(t22/p1.y);
float t24=(t0?uv.x:t23);
float t25=(t0?uv.y:uv.y);
bool t26=(effectTime>0.999999);
float t27=(t26?uv.x:t23);
float t28=(t26?uv.y:uv.y);
bool t29=(t16>0.5);
float t30=(t20*0.5);
float t31=abs(t5);
bool t32=(t30>t31);
float t33=(t32?1.0:0.0);
float t34=(1.0-t33);
float t35=(t29?1.0:t34);
float t36=(t0?0.0:t35);
float t37=(t26?1.0:t36);
float t38=max(t37,0.0);
float t39=min(t38,1.0);
uvA=vec2(t24,t25);
uvB=vec2(t27,t28);
weight=t39;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
