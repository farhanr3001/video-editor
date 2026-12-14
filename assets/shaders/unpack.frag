#version 440
// Picture over black in the top half, how solid each pixel is in the bottom half.
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
};
layout(binding=1) uniform sampler2D source;
void main() {
    float a=clamp((texture(source,vec2(qt_TexCoord0.x,0.5+qt_TexCoord0.y*0.5)).g-0.01)*1.0204,0.0,1.0);
    fragColor=vec4(min(texture(source,vec2(qt_TexCoord0.x,qt_TexCoord0.y*0.5)).rgb,vec3(a)),a)*qt_Opacity;
}
