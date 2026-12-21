// Tracked face filter arithmetic, shared by the viewer (GLSL) and the exporter (HLSL, converted by
// scripts/build_face_shader.py). kinetic_cut/face_filters.py holds the same arithmetic in numpy as the reference.
// The host shader provides: vec4 faceTexel(int x, int y) - one texel of the face map, 0..1 per channel.
#define FACE_GRID 64.0
#define FACE_MARGIN 0.14
float faceWord(vec2 hl) { return (floor(hl.x * 255.0 + 0.5) * 256.0 + floor(hl.y * 255.0 + 0.5)) / 65535.0; }
vec2 faceCell(int x, int y) { vec4 t = faceTexel(x, y); return vec2(faceWord(t.rg), faceWord(t.ba)) * 4.0 - 1.5; }
vec2 faceFit(int x) { vec4 t = faceTexel(x, 64); return vec2(faceWord(t.rg), faceWord(t.ba)) * 16.0 - 8.0; }
// Chart position -> picture position, with both partial derivatives.
void faceForward(vec2 q, vec2 a0, vec2 a1, vec2 at, out vec2 p, out vec2 du, out vec2 dv) {
    vec2 f = (q + FACE_MARGIN) / (1.0 + 2.0 * FACE_MARGIN) * FACE_GRID - 0.5;
    if (f.x < 0.0 || f.y < 0.0 || f.x > FACE_GRID - 1.0 || f.y > FACE_GRID - 1.0) {
        p = vec2(dot(a0, q), dot(a1, q)) + at; du = vec2(a0.x, a1.x); dv = vec2(a0.y, a1.y); return;
    }
    int ix = int(clamp(floor(f.x), 0.0, FACE_GRID - 2.0)); int iy = int(clamp(floor(f.y), 0.0, FACE_GRID - 2.0));
    vec2 w = clamp(f - vec2(float(ix), float(iy)), 0.0, 1.0);
    vec2 s00 = faceCell(ix, iy); vec2 s10 = faceCell(ix + 1, iy); vec2 s01 = faceCell(ix, iy + 1); vec2 s11 = faceCell(ix + 1, iy + 1);
    float k = FACE_GRID / (1.0 + 2.0 * FACE_MARGIN);
    p = mix(mix(s00, s10, w.x), mix(s01, s11, w.x), w.y);
    du = mix(s10 - s00, s11 - s01, w.y) * k; dv = mix(s01 - s00, s11 - s10, w.x) * k;
}
// Picture position -> chart position: the rigid guess, then Newton steps on the map.
vec2 faceInverse(vec2 p, vec2 a0, vec2 a1, vec2 at) {
    float det = a0.x * a1.y - a0.y * a1.x; vec2 r = p - at;
    vec2 q = vec2(a1.y * r.x - a0.y * r.y, -a1.x * r.x + a0.x * r.y) / det;
    if (q.x <= -FACE_MARGIN || q.y <= -FACE_MARGIN || q.x >= 1.0 + FACE_MARGIN || q.y >= 1.0 + FACE_MARGIN) return q;
    for (int i = 0; i < 6; i++) {
        vec2 s; vec2 du; vec2 dv; faceForward(q, a0, a1, at, s, du, dv);
        vec2 e = p - s; float d = du.x * dv.y - dv.x * du.y; if (abs(d) < 0.000000001) d = 0.000000001;
        q += clamp(vec2(dv.y * e.x - dv.x * e.y, -du.y * e.x + du.x * e.y) / d, -0.25, 0.25);
    }
    return q;
}
float faceFall(vec2 q, vec2 c, vec2 r) { vec2 t = (q - c) / r; float d = dot(t, t); return d < 1.0 ? (1.0 - d) * (1.0 - d) : 0.0; }
float faceGain(float a) { return a > 0.0 ? a / (1.0 + a) * 0.9 : a * 0.7; }
// Reshape sliders -> where on the chart this pixel takes its colour from, minus q.
// w0 = face width, jaw width, chin, forehead; w1 = eye spacing, left eye, right eye, nose; w2 = mouth width, mouth height, twist, head size
vec2 faceShift(vec2 q, vec4 w0, vec4 w1, vec4 w2) {
    vec2 eyeL = vec2(0.343, 0.378); vec2 eyeR = vec2(0.657, 0.378); vec2 nose = vec2(0.5, 0.53); vec2 mouth = vec2(0.5, 0.695);
    vec2 d = vec2(0.0, 0.0);
    d -= (q - eyeL) * faceGain(w1.y) * faceFall(q, eyeL, vec2(0.13, 0.105)); d -= (q - eyeR) * faceGain(w1.z) * faceFall(q, eyeR, vec2(0.13, 0.105));
    d -= (q - nose) * faceGain(w1.w) * faceFall(q, nose, vec2(0.15, 0.17));
    float fall = faceFall(q, mouth, vec2(0.21, 0.125)); d.x -= (q.x - mouth.x) * faceGain(w2.x) * fall; d.y -= (q.y - mouth.y) * faceGain(w2.y) * fall;
    d.x -= (q.x - 0.5) * w0.x * 0.35 * faceFall(q, vec2(0.5, 0.52), vec2(0.85, 0.9));
    d.x -= (q.x - 0.5) * w0.y * 0.45 * faceFall(q, vec2(0.5, 0.88), vec2(0.75, 0.38));
    d.y -= w0.z * 0.08 * faceFall(q, vec2(0.5, 0.97), vec2(0.5, 0.34)); d.y += w0.w * 0.07 * faceFall(q, vec2(0.5, 0.08), vec2(0.6, 0.32));
    d.x += w1.x * 0.05 * (faceFall(q, eyeL, vec2(0.17, 0.13)) - faceFall(q, eyeR, vec2(0.17, 0.13)));
    d -= (q - vec2(0.5, 0.5)) * faceGain(w2.w) * 0.8 * faceFall(q, vec2(0.5, 0.5), vec2(1.25, 1.35));
    float angle = w2.z * 1.3 * faceFall(q, nose, vec2(0.6, 0.66)); float c = cos(angle); float s = sin(angle); vec2 r = q - nose;
    d += vec2(c * r.x - s * r.y, s * r.x + c * r.y) - r;
    return d;
}
// For one picture position: the chart position (xy), how sure the search is (z) and whether a face was found (w).
vec4 faceLocate(vec2 p, out vec2 a0, out vec2 a1, out vec2 at, out vec2 s0) {
    a0 = vec2(0.0, 0.0); a1 = vec2(0.0, 0.0); at = vec2(0.0, 0.0); s0 = p;
    if (faceTexel(3, 64).r < 0.5) return vec4(0.0, 0.0, 0.0, 0.0);
    a0 = faceFit(0); a1 = faceFit(1); at = faceFit(2);
    vec2 q = faceInverse(p, a0, a1, at); vec2 du; vec2 dv; faceForward(q, a0, a1, at, s0, du, dv);
    float size = sqrt(abs(a0.x * a1.y - a0.y * a1.x)) + 0.000001;
    return vec4(q, clamp(2.0 - length(p - s0) / (size * 0.03), 0.0, 1.0), 1.0);
}
// One of the four rendered views of a 3D model nearest to the head's yaw and pitch: (sheet position, weight, 0).
// lay = columns (yaw), rows (pitch), half-size and centre height of a view in pose units. corner = 0 or 1 per axis.
#define FACE_VIEW_STEP 0.0872664626
vec4 faceView(vec2 p, vec4 lay, vec2 corner) {
    vec2 m0 = faceFit(4); vec2 m1 = faceFit(5); vec2 anchor = faceFit(6); vec2 turn = faceFit(7);
    float det = m0.x * m1.y - m0.y * m1.x;
    if (abs(det) < 0.00000001) return vec4(0.0, 0.0, 0.0, 0.0);
    vec2 d = p - anchor; vec2 v = vec2(m1.y * d.x - m0.y * d.y, m0.x * d.y - m1.x * d.x) / det;          // view position: right, up
    vec2 uv = vec2(v.x / (2.0 * lay.z) + 0.5, 0.5 - (v.y - lay.w) / (2.0 * lay.z));
    if (uv.x <= 0.0 || uv.y <= 0.0 || uv.x >= 1.0 || uv.y >= 1.0) return vec4(0.0, 0.0, 0.0, 0.0);
    vec2 last = lay.xy - 1.0; vec2 f = clamp(turn / FACE_VIEW_STEP + last * 0.5, vec2(0.0, 0.0), last);
    vec2 cell = min(floor(f) + corner, last); vec2 w = smoothstep(0.38, 0.62, f - floor(f));   // one crisp view most of the time, a short dissolve between
    vec2 weight = mix(1.0 - w, w, corner);
    return vec4((cell + clamp(uv, 0.004, 0.996)) / lay.xy, weight.x * weight.y, 0.0);
}
// Where the reshaped picture takes its colour from (a picture position).
vec2 faceSource(vec2 p, vec4 where, vec2 a0, vec2 a1, vec2 at, vec2 s0, vec4 w0, vec4 w1, vec4 w2, float amount) {
    if (where.w < 0.5) return p;
    vec2 d = faceShift(where.xy, w0, w1, w2) * amount * where.z;
    if (dot(d, d) <= 0.0) return p;
    vec2 s1; vec2 du; vec2 dv; faceForward(where.xy + d, a0, a1, at, s1, du, dv);
    return clamp(p + (s1 - s0), 0.0, 1.0);
}
