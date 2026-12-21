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
float t1=max(2.0,p1.y);
float t2=(uv.y*t1);
float t3=floor(t2);
float t4=float((uint(int(t3))*uint(int(1973.0)))&65535u);
float t5=(effectTime*14.0);
float t6=floor(t5);
float t7=float((uint(int(t6))*uint(int(9277.0)))&65535u);
float t8=float((uint(int(t4))^uint(int(t7)))&65535u);
float t9=float((uint(int(p1.z))*uint(int(26699.0)))&65535u);
float t10=float((uint(int(t8))^uint(int(t9)))&65535u);
float t11=(t10/128.0);
float t12=floor(t11);
float t13=float((uint(int(t10))^uint(int(t12)))&65535u);
float t14=float((uint(int(t13))*uint(int(40503.0)))&65535u);
float t15=(t14/512.0);
float t16=floor(t15);
float t17=float((uint(int(t14))^uint(int(t16)))&65535u);
float t18=float((uint(int(t17))*uint(int(57005.0)))&65535u);
float t19=(t18/65535.0);
float t20=(t19-0.5);
float t21=(t20+0.5);
float t22=(t21-0.5);
float t23=(t22*p1.x);
float t24=(t23*0.22);
float t25=(effectTime*3.14159265359);
float t26=sin(t25);
float t27=(t24*t26);
float t28=(uv.x+t27);
float t29=floor(t28);
float t30=(t28-t29);
float t31=(t0?uv.x:t30);
float t32=(t0?uv.y:uv.y);
bool t33=(effectTime>0.999999);
float t34=(t33?uv.x:t30);
float t35=(t33?uv.y:uv.y);
float t36=(t1*p2.w);
float t37=(t36*0.6);
float t38=floor(t37);
float t39=max(2.0,t38);
float t40=(uv.x*t39);
float t41=floor(t40);
float t42=float((uint(int(t41))*uint(int(1973.0)))&65535u);
float t43=(t2*2.0);
float t44=floor(t43);
float t45=(t6*3.0);
float t46=(t44+t45);
float t47=float((uint(int(t46))*uint(int(9277.0)))&65535u);
float t48=float((uint(int(t42))^uint(int(t47)))&65535u);
float t49=float((uint(int(t48))^uint(int(t9)))&65535u);
float t50=(t49/128.0);
float t51=floor(t50);
float t52=float((uint(int(t49))^uint(int(t51)))&65535u);
float t53=float((uint(int(t52))*uint(int(40503.0)))&65535u);
float t54=(t53/512.0);
float t55=floor(t54);
float t56=float((uint(int(t53))^uint(int(t55)))&65535u);
float t57=float((uint(int(t56))*uint(int(57005.0)))&65535u);
float t58=(t57/65535.0);
float t59=(t58-0.5);
float t60=(t59+0.5);
float t61=(t60*0.5);
float t62=(t61+0.25);
float t63=(t62-0.03);
float t64=(effectTime-t63);
float t65=(t62+0.03);
float t66=(t65-t63);
float t67=max(0.0001,t66);
float t68=(t64/t67);
float t69=max(t68,0.0);
float t70=min(t69,1.0);
float t71=(t70*t70);
float t72=(2.0*t70);
float t73=(3.0-t72);
float t74=(t71*t73);
float t75=(t0?0.0:t74);
float t76=(t33?1.0:t75);
float t77=max(t76,0.0);
float t78=min(t77,1.0);
float t79=(t26*0.012);
float t80=(t79*p1.x);
uvA=vec2(t31,t32);
uvB=vec2(t34,t35);
weight=t78;
split=t80;
vec4 ca=splitTap(CA(uvA+vec2(split,0.)),CA(uvA),CA(uvA-vec2(split,0.)));
vec4 cb=splitTap(CB(uvB+vec2(split,0.)),CB(uvB),CB(uvB-vec2(split,0.)));
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
