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
float t6=(effectTime-0.3);
float t7=max(0.0001,0.4);
float t8=(t6/t7);
float t9=max(t8,0.0);
float t10=min(t9,1.0);
float t11=(t10*t10);
float t12=(2.0*t10);
float t13=(3.0-t12);
float t14=(t11*t13);
float t15=(t0?0.0:t14);
float t16=(t3?1.0:t15);
float t17=max(t16,0.0);
float t18=min(t17,1.0);
float t19=(effectTime*3.14159265359);
float t20=sin(t19);
float t21=(t20*p1.x);
float t22=(t21*p2.w);
uvA=vec2(t1,t2);
uvB=vec2(t4,t5);
weight=t18;
blurA=vec2(t21,t22);
blurB=vec2(t21,t22);
vec4 ca=(CA(uvA+blurA*vec2(0.14434,0.00000))+CA(uvA+blurA*vec2(-0.18434,0.16887))+CA(uvA+blurA*vec2(0.02822,-0.32151))+CA(uvA+blurA*vec2(0.23235,0.30306))+CA(uvA+blurA*vec2(-0.42639,-0.07542))+CA(uvA+blurA*vec2(0.40392,-0.25694))+CA(uvA+blurA*vec2(-0.13510,0.50257))+CA(uvA+blurA*vec2(-0.25765,-0.49610))+CA(uvA+blurA*vec2(0.55901,0.20415))+CA(uvA+blurA*vec2(-0.58155,0.24006))+CA(uvA+blurA*vec2(0.28035,-0.59909))+CA(uvA+blurA*vec2(0.20717,0.66049))+CA(uvA+blurA*vec2(-0.62441,-0.36186))+CA(uvA+blurA*vec2(0.73251,-0.16104))+CA(uvA+blurA*vec2(-0.44704,0.63586))+CA(uvA+blurA*vec2(-0.10328,-0.79697))+CA(uvA+blurA*vec2(0.63401,0.53435))+CA(uvA+blurA*vec2(-0.85318,0.03528))+CA(uvA+blurA*vec2(0.62233,-0.61930))+CA(uvA+blurA*vec2(-0.04164,0.90043))+CA(uvA+blurA*vec2(-0.59215,-0.70959))+CA(uvA+blurA*vec2(0.93803,0.12621))+CA(uvA+blurA*vec2(-0.79479,0.55300))+CA(uvA+blurA*vec2(0.21718,-0.96540)))/24.;
vec4 cb=(CB(uvB+blurB*vec2(0.14434,0.00000))+CB(uvB+blurB*vec2(-0.18434,0.16887))+CB(uvB+blurB*vec2(0.02822,-0.32151))+CB(uvB+blurB*vec2(0.23235,0.30306))+CB(uvB+blurB*vec2(-0.42639,-0.07542))+CB(uvB+blurB*vec2(0.40392,-0.25694))+CB(uvB+blurB*vec2(-0.13510,0.50257))+CB(uvB+blurB*vec2(-0.25765,-0.49610))+CB(uvB+blurB*vec2(0.55901,0.20415))+CB(uvB+blurB*vec2(-0.58155,0.24006))+CB(uvB+blurB*vec2(0.28035,-0.59909))+CB(uvB+blurB*vec2(0.20717,0.66049))+CB(uvB+blurB*vec2(-0.62441,-0.36186))+CB(uvB+blurB*vec2(0.73251,-0.16104))+CB(uvB+blurB*vec2(-0.44704,0.63586))+CB(uvB+blurB*vec2(-0.10328,-0.79697))+CB(uvB+blurB*vec2(0.63401,0.53435))+CB(uvB+blurB*vec2(-0.85318,0.03528))+CB(uvB+blurB*vec2(0.62233,-0.61930))+CB(uvB+blurB*vec2(-0.04164,0.90043))+CB(uvB+blurB*vec2(-0.59215,-0.70959))+CB(uvB+blurB*vec2(0.93803,0.12621))+CB(uvB+blurB*vec2(-0.79479,0.55300))+CB(uvB+blurB*vec2(0.21718,-0.96540)))/24.;
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
