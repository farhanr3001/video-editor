"""Rewrite two of the downloaded Face Swap models so that they run faster on the graphics card. Runs once, at set-up.

- hyperswap: its 16 InstanceNormalization steps are written out in plain arithmetic at full precision. As shipped they
  come out slightly wrong in half precision, and badly wrong with the graphics driver's shortcuts (metacommands).
- gfpgan: half precision, except the weight scaling before every convolution, whose sums pass half precision's 65504.
Weights are otherwise untouched. The files are ONNX (protobuf); only the few fields needed are read and written here, so
no extra package has to be downloaded.  Usage: python face_swap_models.py hyperswap|gfpgan source.onnx target.onnx
"""
import struct, sys
import numpy as np

FLOAT, INT64, HALF = 1, 7, 10


# ---- Protobuf: a message is a list of [field, wire type, value] ----
def varint(data, at):
    value = shift = 0
    while True:
        byte = data[at]; at += 1; value |= (byte & 127) << shift; shift += 7
        if byte < 128: return value, at


def parse(data):
    out = []; at = 0; data = memoryview(data)
    while at < len(data):
        key, at = varint(data, at); wire = key & 7
        if wire == 0: value, at = varint(data, at)
        elif wire == 2: size, at = varint(data, at); value = data[at:at + size]; at += size
        elif wire == 5: value = data[at:at + 4]; at += 4
        elif wire == 1: value = data[at:at + 8]; at += 8
        else: raise ValueError('Unexpected model format')
        out.append([key >> 3, wire, value])
    return out


def number(value):
    out = bytearray(); value &= (1 << 64) - 1
    while value > 127: out.append(value & 127 | 128); value >>= 7
    out.append(value); return bytes(out)


def build(fields):
    parts = []
    for field, wire, value in fields:
        parts.append(number(field << 3 | wire))
        if wire == 0: parts.append(number(value))
        else:
            if wire == 2: parts.append(number(len(value)))
            parts.append(value)
    return b''.join(parts)


def text(value): return bytes(value).decode('utf-8')


class Node:
    def __init__(self, fields):
        self.rest = [f for f in fields if f[0] not in (1, 2)]; self.inputs = [text(f[2]) for f in fields if f[0] == 1]; self.outputs = [text(f[2]) for f in fields if f[0] == 2]
        self.op = next(text(f[2]) for f in fields if f[0] == 4); self.attributes = {}
        for f in fields:
            if f[0] == 5: a = parse(f[2]); self.attributes[text(next(x[2] for x in a if x[0] == 1))] = a

    def value(self, name, field, default=None): return next((x[2] for x in self.attributes.get(name, ()) if x[0] == field), default)

    def data(self): return build([[1, 2, i.encode()] for i in self.inputs] + [[2, 2, o.encode()] for o in self.outputs] + self.rest)


def node(op, inputs, outputs, **attributes):
    fields = [[1, 2, i.encode()] for i in inputs] + [[2, 2, o.encode()] for o in outputs] + [[3, 2, ('kc_' + outputs[0]).encode()], [4, 2, op.encode()]]
    for name, value in attributes.items():
        entry = [[1, 2, name.encode()]] + ([[8, 0, v] for v in value] + [[20, 0, 7]] if isinstance(value, list) else [[3, 0, value], [20, 0, 2]]); fields.append([5, 2, build(entry)])
    return Node(fields)


def tensor(name, values):
    kind = {'float32': FLOAT, 'float16': HALF, 'int64': INT64}[values.dtype.name]
    return [[1, 0, d] for d in values.shape] + [[2, 0, kind], [8, 2, name.encode()], [9, 2, values.tobytes()]]


def tensor_kind(fields): return next(f[2] for f in fields if f[0] == 2)
def tensor_name(fields): return text(next((f[2] for f in fields if f[0] == 8), b''))


def dimensions(fields):
    out = []
    for f in fields:
        if f[0] == 1:
            if f[1] == 0: out.append(f[2]); continue
            at = 0
            while at < len(f[2]): value, at = varint(f[2], at); out.append(value)
    return out


def halved(fields, name):
    raw = next((f[2] for f in fields if f[0] == 9), None)
    values = np.frombuffer(raw, '<f4') if raw is not None else np.concatenate([np.frombuffer(f[2], '<f4') for f in fields if f[0] == 4] or [np.zeros(0, '<f4')])
    return tensor(name, values.astype(np.float16).reshape(dimensions(fields)))


class Model:
    def __init__(self, path):
        with open(path, 'rb') as handle: self.fields = parse(handle.read())
        graph = parse(next(f[2] for f in self.fields if f[0] == 7)); self.nodes = [Node(parse(f[2])) for f in graph if f[0] == 1]; self.tensors = [parse(f[2]) for f in graph if f[0] == 5]
        self.rest = [f for f in graph if f[0] not in (1, 5, 13)]          # 13: remembered shapes, which name the old types
        self.ends = [text(next(x[2] for x in parse(f[2]) if x[0] == 1)) for f in graph if f[0] == 12]; self.starts = [parse(f[2]) for f in graph if f[0] == 11]

    def save(self, path):
        graph = build([[1, 2, n.data()] for n in self.nodes] + [[5, 2, build(t)] for t in self.tensors] + self.rest)
        with open(path, 'wb') as handle: handle.write(build([f if f[0] != 7 else [7, 2, graph] for f in self.fields]))


def hyperswap(model):
    nodes = []; count = 0
    for old in model.nodes:
        if old.op != 'InstanceNormalization': nodes.append(old); continue
        x, scale, bias = old.inputs; p = f'kc_norm{count}_'; count += 1; raw = old.value('epsilon', 2); epsilon = struct.unpack('<f', raw)[0] if raw is not None else 1e-5
        model.tensors += [tensor(p + 'e', np.array(epsilon, np.float32)), tensor(p + 'shape', np.array([1, -1, 1, 1], np.int64))]
        nodes += [node('Cast', [x], [p + 'x'], to=FLOAT), node('Cast', [scale], [p + 's0'], to=FLOAT), node('Cast', [bias], [p + 'b0'], to=FLOAT), node('ReduceMean', [p + 'x'], [p + 'm'], axes=[2, 3], keepdims=1),
                  node('Sub', [p + 'x', p + 'm'], [p + 'd']), node('Mul', [p + 'd', p + 'd'], [p + 'q']), node('ReduceMean', [p + 'q'], [p + 'v'], axes=[2, 3], keepdims=1), node('Add', [p + 'v', p + 'e'], [p + 'w']),
                  node('Sqrt', [p + 'w'], [p + 'r']), node('Div', [p + 'd', p + 'r'], [p + 'n']), node('Reshape', [p + 's0', p + 'shape'], [p + 's']), node('Reshape', [p + 'b0', p + 'shape'], [p + 'b']),
                  node('Mul', [p + 'n', p + 's'], [p + 'k']), node('Add', [p + 'k', p + 'b'], [p + 'o']), node('Cast', [p + 'o'], old.outputs, to=HALF)]
    if count != 16: raise ValueError('Unexpected swap model')
    model.nodes = nodes


def gfpgan(model):
    made = {o: n for n in model.nodes for o in n.outputs}; users = {}; full = set()
    for n in model.nodes:
        for i in n.inputs: users.setdefault(i, []).append(n)
    for power in [n for n in model.nodes if n.op == 'Pow']:          # the weight scaling, from the style to the convolution
        stack = [power, made[power.inputs[0]]]
        while stack:
            n = stack.pop()
            if id(n) in full or n.op == 'Conv': continue
            full.add(id(n)); stack += [u for o in n.outputs for u in users.get(o, ())]
    kinds = {tensor_name(t): tensor_kind(t) for t in model.tensors}; stored = {tensor_name(t): t for t in model.tensors}
    for start in model.starts:
        name = text(next(x[2] for x in start if x[0] == 1)); kind = parse(next(x[2] for x in parse(next(x[2] for x in start if x[0] == 2)) if x[0] == 1)); kinds[name] = next(x[2] for x in kind if x[0] == 1)
    nodes = []; ready = {}

    def wanted(name, kind):
        """`name` in the other precision, made once and shared."""
        if kinds[name] not in (FLOAT, HALF) or kinds[name] == kind: return name
        if (name, kind) not in ready:
            other = ready[name, kind] = f'{name}_kc{kind}'
            if name in stored and kind == HALF: model.tensors.append(halved(stored[name], other))
            else: nodes.append(node('Cast', [name], [other], to=kind))
        return ready[name, kind]
    if len(full) < 100: raise ValueError('Unexpected sharpening model')
    for n in model.nodes:
        if n.op == 'Constant': kind = tensor_kind(parse(n.value('value', 5)))
        elif n.op == 'Shape': kind = INT64
        elif n.op == 'Cast':
            kind = n.value('to', 3)
        elif kinds[n.inputs[0]] not in (FLOAT, HALF): kind = kinds[n.inputs[0]]
        else:
            kind = FLOAT if id(n) in full or n.op.startswith('Random') else HALF
            n.inputs = [i if not i or n.op == 'Resize' and at else wanted(i, kind) for at, i in enumerate(n.inputs)]
        for o in n.outputs: kinds[o] = kind
        nodes.append(n)
    for end in model.ends:                                             # the picture leaves the model at full precision, as before
        if kinds[end] == HALF:
            for n in nodes: n.outputs = [end + '_kc' if o == end else o for o in n.outputs]; n.inputs = [end + '_kc' if i == end else i for i in n.inputs]
            nodes.append(node('Cast', [end + '_kc'], [end], to=FLOAT))
    used = {i for n in nodes for i in n.inputs}; model.nodes = nodes; model.tensors = [t for t in model.tensors if tensor_name(t) in used]


def main():
    kind, source, target = sys.argv[1:4]; model = Model(source); {'hyperswap': hyperswap, 'gfpgan': gfpgan}[kind](model); model.save(target)


if __name__ == '__main__': main()
