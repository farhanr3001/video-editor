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
float t2=(effectTime*effectTime);
float t3=(t2*p1.x);
float t4=(t3*5.0);
float t5=(1.0+t4);
float t6=(t1/t5);
float t7=(t6+p2.x);
float t8=(t7*p1.y);
float t9=floor(t8);
float t10=(t9+0.5);
float t11=(t10/p1.y);
float t12=(t11-p2.x);
float t13=(t12*t5);
float t14=(p2.x+t13);
float t15=(uv.x-t14);
float t16=(t15*p1.y);
float t17=float((uint(int(t9))*uint(int(1973.0)))&65535u);
float t18=(uv.y-p2.y);
float t19=(t18/t5);
float t20=(t19+p2.y);
float t21=(p1.y/p2.w);
float t22=floor(t21);
float t23=max(2.0,t22);
float t24=(t20*t23);
float t25=floor(t24);
float t26=float((uint(int(t25))*uint(int(9277.0)))&65535u);
float t27=float((uint(int(t17))^uint(int(t26)))&65535u);
float t28=float((uint(int(p1.z))*uint(int(26699.0)))&65535u);
float t29=float((uint(int(t27))^uint(int(t28)))&65535u);
float t30=(t29/128.0);
float t31=floor(t30);
float t32=float((uint(int(t29))^uint(int(t31)))&65535u);
float t33=float((uint(int(t32))*uint(int(40503.0)))&65535u);
float t34=(t33/512.0);
float t35=floor(t34);
float t36=float((uint(int(t33))^uint(int(t35)))&65535u);
float t37=float((uint(int(t36))*uint(int(57005.0)))&65535u);
float t38=(t37/65535.0);
float t39=(t38-0.5);
float t40=(t39+0.5);
float t41=(t40-0.5);
float t42=(t41*effectTime);
float t43=(t42*p1.x);
float t44=(t43*6.0);
float t45=(p2.z*3.14159265359);
float t46=(t45/180.0);
float t47=(t46*effectTime);
float t48=(t44+t47);
float t49=cos(t48);
float t50=(t16*t49);
float t51=(t25+0.5);
float t52=(t51/t23);
float t53=(t52-p2.y);
float t54=(t53*t5);
float t55=(p2.y+t54);
float t56=(uv.y-t55);
float t57=(t56*t23);
float t58=sin(t48);
float t59=(t57*t58);
float t60=(t50-t59);
float t61=(effectTime*0.9);
float t62=(1.0-t61);
float t63=max(0.02,t62);
float t64=(t60/t63);
float t65=(t64/p1.y);
float t66=(t11+t65);
float t67=(t0?uv.x:t66);
float t68=(t16*t58);
float t69=(t57*t49);
float t70=(t68+t69);
float t71=(t70/t63);
float t72=(t71/t23);
float t73=(t52+t72);
float t74=(t0?uv.y:t73);
bool t75=(effectTime>0.999999);
float t76=(t75?uv.x:uv.x);
float t77=(t75?uv.y:uv.y);
float t78=abs(t64);
bool t79=(0.5>t78);
float t80=(t79?1.0:0.0);
float t81=abs(t71);
bool t82=(0.5>t81);
float t83=(t82?1.0:0.0);
float t84=(t80*t83);
float t85=(effectTime-0.65);
float t86=max(0.0001,0.35);
float t87=(t85/t86);
float t88=max(t87,0.0);
float t89=min(t88,1.0);
float t90=(t89*t89);
float t91=(2.0*t89);
float t92=(3.0-t91);
float t93=(t90*t92);
float t94=(1.0-t93);
float t95=(t84*t94);
float t96=(1.0-t95);
float t97=(t0?0.0:t96);
float t98=(t75?1.0:t97);
float t99=max(t98,0.0);
float t100=min(t99,1.0);
uvA=vec2(t67,t74);
uvB=vec2(t76,t77);
weight=t100;
vec4 ca=CA(uvA);
vec4 cb=CB(uvB);
vec4 c=ca*(1.-weight)+cb*weight;
 c*=tint.a;
 if(more.x>.5){float radius=length((uv-.5)*2.);c*=1.-smoothstep(1.-fwidth(radius),1.,radius);}
 fragColor=c*qt_Opacity;
}
