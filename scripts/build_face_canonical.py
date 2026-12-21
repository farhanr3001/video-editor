"""Build assets/face_filters/canonical.npz from MediaPipe's canonical_face_model.obj (Apache-2.0).

It holds what turns one frame's 468 tracked points into the small "face map" the shaders read:
  uv       (468,2)  each landmark's place on the flat face chart, v pointing down
  index    (G*G,3)  for every map cell, the three landmarks of the chart triangle that covers it
  weight   (G*G,3)  their weights
  blend    (G*G,)   1 well inside the face (the map follows the skin), 0 outside it (the map follows the rigid head)
  fit      (3,468)  least-squares solver for the rigid head placement
Usage: python scripts/build_face_canonical.py <canonical_face_model.obj>"""
import sys
from pathlib import Path
import numpy as np

GRID = 64; MARGIN = .14          # the map covers the chart square plus this margin on every side


def main():
    vertices = []; uvs = []; faces = []; pairs = set()
    for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines():
        part = line.split()
        if not part: continue
        if part[0] == 'v': vertices.append([float(v) for v in part[1:4]])
        elif part[0] == 'vt': uvs.append([float(part[1]), 1 - float(part[2])])
        elif part[0] == 'f':
            corners = [p.split('/') for p in part[1:4]]; faces.append([int(c[0]) - 1 for c in corners]); pairs.update((int(c[0]) - 1, int(c[1]) - 1) for c in corners)
    assert len(pairs) == 468 and len({v for v, _ in pairs}) == 468               # one chart position per landmark
    chart = np.array(uvs, np.float64); uv = np.zeros((468, 2)); tri = np.array(faces); assert len(tri) == 898
    for vertex, texture in pairs: uv[vertex] = chart[texture]
    assert uv[33, 1] < uv[13, 1] and uv[33, 0] < uv[263, 0]                # eyes above the mouth; the picture-left eye on the left
    centres = -MARGIN + (np.arange(GRID) + .5) / GRID * (1 + 2 * MARGIN); gx, gy = np.meshgrid(centres, centres); cells = np.stack([gx.ravel(), gy.ravel()], 1)
    index = np.zeros((len(cells), 3), np.int16); weight = np.zeros((len(cells), 3), np.float32); inside = np.zeros(len(cells), bool)
    a, b, c = uv[tri[:, 0]], uv[tri[:, 1]], uv[tri[:, 2]]; det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    for n, p in enumerate(cells):
        w0 = ((b[:, 1] - c[:, 1]) * (p[0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (p[1] - c[:, 1])) / det
        w1 = ((c[:, 1] - a[:, 1]) * (p[0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (p[1] - c[:, 1])) / det; w2 = 1 - w0 - w1
        hit = np.where((w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9))[0]
        if len(hit): k = hit[0]; index[n] = tri[k]; weight[n] = [w0[k], w1[k], w2[k]]; inside[n] = True
    # Distance to the outline of the covered area, in chart units, fades the skin map into the rigid one.
    mask = inside.reshape(GRID, GRID); distance = np.zeros((GRID, GRID)); outside = np.argwhere(~mask)
    for y, x in np.argwhere(mask): distance[y, x] = np.sqrt(((outside - (y, x)) ** 2).sum(1).min())
    distance *= (1 + 2 * MARGIN) / GRID; t = np.clip(distance / .09, 0, 1); blend = (t * t * (3 - 2 * t)).ravel()
    # The sides of the chart wrap round the head and fold over when the head turns: keep them rigid so the map never folds.
    side = np.clip((np.abs(cells[:, 0] - .5) - .27) / .17, 0, 1); low = np.clip((cells[:, 1] - .9) / .1, 0, 1)
    blend = (blend * (1 - side * side * (3 - 2 * side)) * (1 - low * low * (3 - 2 * low))).astype(np.float32)
    design = np.concatenate([uv, np.ones((468, 1))], 1); fit = np.linalg.pinv(design).astype(np.float32)
    target = Path('assets/face_filters/canonical.npz')
    np.savez_compressed(target, xyz=np.asarray(vertices, np.float32), uv=uv.astype(np.float32), index=index, weight=weight, blend=blend, fit=fit, cells=cells.astype(np.float32), triangles=tri.astype(np.int16),
                        grid=np.int32(GRID), margin=np.float32(MARGIN))
    print(target, target.stat().st_size, 'cells inside', int(inside.sum()), 'of', len(cells))
    for name, n in (('left eye', 33), ('right eye', 263), ('nose', 4), ('mouth', 13), ('chin', 152), ('forehead', 10), ('left cheek', 205), ('right cheek', 425), ('left eye centre', 159), ('lower lid', 145),
                    ('mouth left', 61), ('mouth right', 291), ('upper lip', 0), ('lower lip', 17), ('left ear side', 234), ('right ear side', 454), ('left brow', 105), ('nose bridge', 168), ('nose left', 98), ('nose right', 327),
                    ('eye inner l', 133), ('eye inner r', 362), ('eye top r', 386), ('eye bottom r', 374)):
        print(f'{name}: {uv[n, 0]:.3f} {uv[n, 1]:.3f}')


if __name__ == '__main__':
    main()
