"""Build assets/face_filters/face_tracker.onnx: the face-mesh model with its picture preparation in front of it.

One graph, so everything that touches pixels runs on the graphics card:
  y  (1,1,H,W) uint8 and uv (1,2,H/2,W/2) uint8  - an NV12 frame as the hardware decoder hands it over
  matrix (2,2) and offset (2,) float32            - the turned face region: where the model's 256x256 input looks in the frame
  -> NV12 to RGB (BT.709, video range), sample the turned face region, run MediaPipe Face Landmarker V2 (478 points).

Developer tool; needs the `onnx` package (not shipped). Source model: PINTO_model_zoo 410_FaceMeshV2
(face_landmarks_detector_1x3x256x256.onnx, converted from Google's Apache-2.0 MediaPipe model).
Usage: python scripts/build_face_tracker_model.py <source.onnx> [output.onnx]"""
import sys
from pathlib import Path
import numpy as np
import onnx
from onnx import TensorProto as T, helper as h, numpy_helper, version_converter, compose

OPSET = 18


def front():
    # BT.709 video range to RGB in 0..1; rows are R, G, B over (Y, U, V).
    # Plain per-channel arithmetic (a 1x1 convolution on a picture of unknown size is refused by DirectML).
    matrix = np.array([[1.164384, 0., 1.792741], [1.164384, -.213249, -.532909], [1.164384, 2.112402, 0.]], np.float32) / 255.
    bias = (matrix * 255.) @ np.array([-16., -128., -128.], np.float32) / 255.
    scalar = lambda name, value: numpy_helper.from_array(np.array(value, np.float32), name)
    steps = (np.arange(256, dtype=np.float32) + .5) / 256 - .5; u, v = np.meshgrid(steps, steps)
    constants = [scalar('zero', 0.), scalar('one', 1.), numpy_helper.from_array(np.array([1., 1., 2., 2.], np.float32), 'double'),
                 numpy_helper.from_array(np.stack([u, v], -1)[None].astype(np.float32), 'region')]
    nodes = [
        h.make_node('Cast', ['y'], ['yf'], to=T.FLOAT), h.make_node('Cast', ['uv'], ['uvf'], to=T.FLOAT),
        h.make_node('Resize', ['uvf', '', 'double'], ['uvfull'], mode='linear', coordinate_transformation_mode='half_pixel'),
        h.make_node('Split', ['uvfull'], ['uf', 'vf'], axis=1, num_outputs=2),
        h.make_node('MatMul', ['region', 'matrix'], ['turned']), h.make_node('Add', ['turned', 'offset'], ['grid']),
    ]
    for n, colour in enumerate('rgb'):
        terms = []
        for k, plane in enumerate(('yf', 'uf', 'vf')):
            if matrix[n, k]:
                constants.append(scalar(f'{colour}{k}', matrix[n, k])); nodes.append(h.make_node('Mul', [plane, f'{colour}{k}'], [f'{colour}_{k}'])); terms.append(f'{colour}_{k}')
        constants.append(scalar(f'{colour}b', bias[n])); nodes.append(h.make_node('Sum', terms + [f'{colour}b'], [colour]))
    nodes += [h.make_node('Concat', ['r', 'g', 'b'], ['rgb_wide'], axis=1), h.make_node('Clip', ['rgb_wide', 'zero', 'one'], ['rgb']),
              h.make_node('GridSample', ['rgb', 'grid'], ['face'], mode='bilinear', padding_mode='zeros', align_corners=0)]
    graph = h.make_graph(nodes, 'prepare', [h.make_tensor_value_info('y', T.UINT8, [1, 1, 'H', 'W']), h.make_tensor_value_info('uv', T.UINT8, [1, 2, 'h', 'w']),
                                            h.make_tensor_value_info('matrix', T.FLOAT, [2, 2]), h.make_tensor_value_info('offset', T.FLOAT, [2])],
                         [h.make_tensor_value_info('face', T.FLOAT, [1, 3, 256, 256])], constants)
    return h.make_model(graph, opset_imports=[h.make_opsetid('', OPSET)], ir_version=9)


def main():
    source = Path(sys.argv[1]); target = Path(sys.argv[2] if len(sys.argv) > 2 else 'assets/face_filters/face_tracker.onnx')
    mesh = onnx.load(str(source)); mesh = version_converter.convert_version(mesh, OPSET)
    del mesh.opset_import[:]; mesh.opset_import.extend([h.make_opsetid('', OPSET)])
    name = mesh.graph.input[0].name
    merged = compose.merge_models(front(), mesh, io_map=[('face', name)], prefix2='mesh_')
    rename = {'mesh_Identity': 'landmarks', 'mesh_Identity_1': 'presence', 'mesh_Identity_2': 'extra'}
    for node in merged.graph.node:
        for n, out in enumerate(node.output):
            if out in rename: node.output[n] = rename[out]
    for out in merged.graph.output: out.name = rename.get(out.name, out.name)
    merged.graph.output.extend([h.make_tensor_value_info('face', T.FLOAT, [1, 3, 256, 256])])      # the sampled region, for checks
    onnx.checker.check_model(merged); target.parent.mkdir(parents=True, exist_ok=True); onnx.save(merged, str(target))
    print(target, target.stat().st_size, [o.name for o in merged.graph.output])


if __name__ == '__main__':
    main()
