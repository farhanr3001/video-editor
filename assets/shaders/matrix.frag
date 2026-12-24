#version 440
// Warm Tone, Cool Tone, Sepia and Channel Swap: three rows of a colour matrix (matrixPixel in native/gpu_export.cpp).
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 f0;
    vec4 f1;
    vec4 f2;
};
layout(binding=1) uniform sampler2D source;
void main() {
    vec4 c=texture(source,qt_TexCoord0);
    vec3 rgb=c.a>0.00001?c.rgb/c.a:vec3(0);
    rgb=clamp(vec3(dot(rgb,f0.rgb),dot(rgb,f1.rgb),dot(rgb,f2.rgb)),0.0,1.0);
    fragColor=vec4(rgb*c.a,c.a)*qt_Opacity;
}
