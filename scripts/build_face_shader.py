"""Generate both graphics-card versions of the tracked face filter from assets/shaders/face_body.glsl.

Writes assets/shaders/face.frag (+ .qsb) for the viewer and the block between the FACE FILTER markers in
native/gpu_export.cpp for the exporter (then run scripts/build_gpu_export.ps1). Needs qsb (PySide6 ships pyside6-qsb)."""
import re, shutil, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]; body = (root / 'assets/shaders/face_body.glsl').read_text(encoding='utf-8')

GLSL = '''#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 f0;        // reshape sliders, see faceShift
    vec4 f1;
    vec4 f2;
    vec4 f3;        // the chart rectangle the artwork covers
    vec4 f4;        // reshape amount, artwork on/off, artwork opacity, blend (0 normal, 1 multiply, 2 add)
};
layout(binding=1) uniform sampler2D source;
layout(binding=2) uniform sampler2D faceMap;
layout(binding=3) uniform sampler2D faceArt;
vec4 faceTexel(int x, int y) { return texelFetch(faceMap, ivec2(x, y), 0); }
%s
void main() {
    vec2 a0; vec2 a1; vec2 at; vec2 s0; vec4 where = faceLocate(qt_TexCoord0, a0, a1, at, s0);
    vec4 c = texture(source, faceSource(qt_TexCoord0, where, a0, a1, at, s0, f0, f1, f2, f4.x));
    if (where.w > 0.5 && f4.y > 0.5 && f4.w > 2.5) {             // a 3D model: blend the four nearest rendered views
        vec4 o = vec4(0.0);
        for (int n = 0; n < 4; n++) { vec4 view = faceView(qt_TexCoord0, f3, vec2(float(n & 1), float(n >> 1))); if (view.z > 0.0) o += textureLod(faceArt, view.xy, 0.0) * view.z; }   // level 0: the sheet has many views, and the jump at a view's edge must not pick a blurred level (it drew an outline)
        o *= f4.z; c.rgb = c.rgb * (1.0 - o.a) + o.rgb * c.a;
    } else if (where.w > 0.5 && f4.y > 0.5) {
        vec2 a = (where.xy - f3.xy) / (f3.zw - f3.xy);
        if (a.x >= 0.0 && a.y >= 0.0 && a.x <= 1.0 && a.y <= 1.0) {
            vec4 o = texture(faceArt, a) * where.z * f4.z;          // premultiplied, like the clip
            if (f4.w < 0.5) c.rgb = c.rgb * (1.0 - o.a) + o.rgb * c.a;
            else if (f4.w < 1.5) c.rgb = c.rgb * (1.0 - o.a) + c.rgb * o.rgb;
            else c.rgb = min(c.rgb + o.rgb * c.a, vec3(c.a));
        }
    }
    fragColor = c * qt_Opacity;
}
'''
HLSL = '''Texture2D faceMap:register(t2);
float4 faceTexel(int x, int y) { return faceMap.Load(int3(x, y, 0)); }
%s
// row0-row2 = reshape sliders, grade = artwork rectangle, direction = amount / artwork on / opacity / blend, extra.zw = clip flipped
float4 facePixel(V v):SV_Target{
    float2 p = v.uv; if (extra.z > .5) p.x = 1 - p.x; if (extra.w > .5) p.y = 1 - p.y;
    float2 a0; float2 a1; float2 at; float2 s0; float4 where = faceLocate(p, a0, a1, at, s0);
    float2 from = faceSource(p, where, a0, a1, at, s0, row0, row1, row2, direction.x);
    if (extra.z > .5) from.x = 1 - from.x; if (extra.w > .5) from.y = 1 - from.y;
    float4 c = samplePixel(from);
    if (where.w > 0.5 && direction.y > 0.5 && direction.w > 2.5) {
        float4 o = float4(0, 0, 0, 0);                              // straight alpha views, gathered premultiplied
        for (int n = 0; n < 4; n++) { float4 view = faceView(p, grade, float2(float(n & 1), float(n >> 1))); if (view.z > 0.0) { float4 s = original.SampleLevel(sampleImage, view.xy, 0); o += float4(s.rgb * s.a, s.a) * view.z; } }
        o *= direction.z; c.rgb = c.rgb * (1.0 - o.a) + o.rgb;
    } else if (where.w > 0.5 && direction.y > 0.5) {
        float2 a = (where.xy - grade.xy) / (grade.zw - grade.xy);
        if (a.x >= 0.0 && a.y >= 0.0 && a.x <= 1.0 && a.y <= 1.0) {
            float4 o = original.SampleLevel(sampleImage, a, 0); o.a *= where.z * direction.z;      // straight alpha here
            if (direction.w < 0.5) c.rgb = lerp(c.rgb, o.rgb, o.a);
            else if (direction.w < 1.5) c.rgb = lerp(c.rgb, c.rgb * o.rgb, o.a);
            else c.rgb = saturate(c.rgb + o.rgb * o.a);
        }
    }
    return c;
}
'''


def hlsl(text):
    for old, new in (('vec2', 'float2'), ('vec3', 'float3'), ('vec4', 'float4'), ('mix', 'lerp'), ('fract', 'frac')):
        text = re.sub(r'\b%s\b' % old, new, text)
    return text


frag = root / 'assets/shaders/face.frag'; frag.write_text(GLSL % body, encoding='utf-8')
tool = shutil.which('qsb') or shutil.which('pyside6-qsb') or str(Path(sys.executable).with_name('pyside6-qsb.exe'))
subprocess.run([tool, '--glsl', '150,300 es', '--hlsl', '50', '--msl', '12', '-o', str(frag) + '.qsb', str(frag)], check=True)
native = root / 'native/gpu_export.cpp'; source = native.read_text(encoding='utf-8'); begin = '// BEGIN GENERATED FACE FILTER'; end = '// END GENERATED FACE FILTER'
block = begin + '\n' + HLSL % hlsl(body) + end + '\n'; anchor = 'float4 placePixel(V v):SV_Target{return placeLayer(v,false);}'
if begin in source: source = source[:source.index(begin)] + block + source[source.index(end) + len(end) + 1:]
else: assert source.count(anchor) == 1; source = source.replace(anchor, block + anchor)
native.write_text(source, encoding='utf-8'); print('Generated the viewer and exporter face filter shaders')
