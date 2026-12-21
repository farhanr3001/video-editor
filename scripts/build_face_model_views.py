"""Face filter 3D models: build a wearable model on the canonical head and render it from every head angle.

Run with Blender, headless (no window):
    blender -b --factory-startup -noaudio -P scripts/build_face_model_views.py -- <crown|aviators> <views folder> [cell pixels]
then pack the views into the sheet the shaders read:
    python scripts/pack_face_model_views.py <views folder> assets/face_filters/models/<name>.png
and list the model in kinetic_cut/face_filters.py MODELS (columns, rows, half-size and centre height of a view).
Blender axes here: X right, Z up, the face looks towards -Y. Units are centimetres of MediaPipe's canonical face model.
The head itself is drawn as a hole, so parts behind it (glasses arms, the back of a crown) are hidden in every view."""
import bpy, sys, math
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index('--') + 1:]; MODEL, OUT = args[0], args[1]; CELL = int(args[2]) if len(args) > 2 else 256; PREVIEW = len(args) > 3
YAWS = list(range(-70, 71, 5)); PITCHES = list(range(-25, 26, 5))
# The square each view shows: half its side and the height of its centre, per model, so no pixels are wasted on empty space.
HALF, CENTRE_Z = {'crown': (13.0, 13.5), 'aviators': (11.5, 2.5)}[MODEL]
bpy.ops.wm.read_factory_settings(use_empty=True); scene = bpy.context.scene
head = bpy.data.objects.new('Head', None); scene.collection.objects.link(head)


def material(name, colour, metallic=0., roughness=.5, emission=None, alpha=1., transmission=0.):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*colour, 1); b.inputs['Metallic'].default_value = metallic; b.inputs['Roughness'].default_value = roughness
    if emission: b.inputs['Emission Color'].default_value = (*emission[:3], 1); b.inputs['Emission Strength'].default_value = emission[3]
    if alpha < 1: b.inputs['Alpha'].default_value = alpha
    if transmission: b.inputs['Transmission Weight'].default_value = transmission
    return m


def add(obj, mat=None, smooth=True, holdout=False):
    obj.parent = head
    if mat is not None: obj.data.materials.append(mat)
    if smooth and obj.type == 'MESH':
        for p in obj.data.polygons: p.use_smooth = True
    obj.is_holdout = holdout; return obj


def mesh(name, verts, faces):
    data = bpy.data.meshes.new(name); data.from_pydata(verts, [], faces); data.update(); obj = bpy.data.objects.new(name, data); scene.collection.objects.link(obj); return obj


def sphere(name, centre, radii, segments=48):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=segments // 2, location=centre); o = bpy.context.object; o.name = name; o.scale = radii; return o


def tube(name, points, radius, mat, bevel=8):
    curve = bpy.data.curves.new(name, 'CURVE'); curve.dimensions = '3D'; curve.bevel_depth = radius; curve.bevel_resolution = bevel; curve.use_fill_caps = True
    spline = curve.splines.new('NURBS'); spline.points.add(len(points) - 1); spline.use_endpoint_u = True; spline.order_u = min(4, len(points))
    for p, co in zip(spline.points, points): p.co = (*co, 1)
    obj = bpy.data.objects.new(name, curve); scene.collection.objects.link(obj); obj.parent = head; obj.data.materials.append(mat); return obj


# The wearer's head, drawn as a hole: whatever is behind it is hidden, exactly as a real head hides it.
add(sphere('Skull', (0, 3.6, 2.2), (7.9, 9.3, 11.3)), holdout=True)
add(sphere('Jaw', (0, .4, -4.2), (6.6, 6.6, 6.2)), holdout=True)
add(sphere('Neck', (0, 4.5, -12), (5.2, 5.2, 8)), holdout=True)

if MODEL == 'crown':
    gold = material('Gold', (1.0, .72, .22), 1., .22); velvet = material('Velvet', (.42, .02, .06), 0., .85); ruby = material('Ruby', (.75, .02, .05), .1, .08, (.6, .0, .02, .6))
    sapphire = material('Sapphire', (.03, .12, .8), .1, .08, (.0, .05, .6, .6)); pearl = material('Pearl', (.95, .93, .88), .2, .25)
    cx, cy, cz, R, tilt = 0, 3.4, 10.5, 8.15, math.radians(-9); N = 96; points = 8; verts = []; faces = []
    for ring, (radius, z) in enumerate(((R, 0), (R * 1.02, 0), (R * 1.02, 0), (R, 0))): pass
    def rim(z0, z1, r0, r1, name, mat):
        vs = []; fs = []
        for k in range(N):
            a = 2 * math.pi * k / N; c, s = math.cos(a), math.sin(a)
            vs += [(r0 * c, r0 * s, z0), (r1 * c, r1 * s, z0), (r1 * c, r1 * s, z1), (r0 * c, r0 * s, z1)]
        for k in range(N):
            a, b = 4 * k, 4 * ((k + 1) % N); fs += [(a + 1, b + 1, b + 2, a + 2), (b, a, a + 3, b + 3), (a + 2, b + 2, b + 3, a + 3), (a, b, b + 1, a + 1)]
        return add(mesh(name, vs, fs), mat, smooth=False)
    parts = [rim(0, 1.5, R - .25, R + .45, 'Base', gold), rim(1.5, 2.0, R - .15, R + .25, 'Bead', gold)]
    # The wall with eight points: a strip whose top edge rises to a tip above each gem.
    vs = []; fs = []; M = points * 24
    for k in range(M):
        a = 2 * math.pi * k / M; t = (k % 24) / 24.; rise = 2.2 + 4.6 * (1 - abs(2 * t - 1)) ** 1.6; lean = 1 + .05 * rise / 6.8
        for r in (R, R + .32): vs += [(r * math.cos(a), r * math.sin(a), 1.9), (r * lean * math.cos(a), r * lean * math.sin(a), 1.9 + rise)]
    for k in range(M):
        a, b = 4 * k, 4 * ((k + 1) % M); fs += [(a + 2, b + 2, b + 3, a + 3), (b, a, a + 1, b + 1), (a + 1, a + 3, b + 3, b + 1)]
    parts.append(add(mesh('Wall', vs, fs), gold, smooth=False))
    parts.append(add(sphere('Cap', (0, 0, 1.6), (R - .3, R - .3, 5.2)), velvet))
    for k in range(points):
        a = 2 * math.pi * (k + .5) / points - math.pi / 2; c, s = math.cos(a), math.sin(a)
        parts.append(add(sphere(f'Tip{k}', ((R + .35) * 1.05 * c, (R + .35) * 1.05 * s, 1.9 + 6.95), (.62, .62, .62), 24), pearl))
        parts.append(add(sphere(f'Gem{k}', ((R + .42) * c, (R + .42) * s, .78), (.62, .5, .5), 24), ruby if k % 2 else sapphire))
        parts[-1].rotation_euler = (0, 0, a)
    for part in parts:                                   # onto the head: centred above the skull, tipped slightly back
        part.matrix_local = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(tilt, 4, 'X') @ part.matrix_local
elif MODEL == 'aviators':
    gold = material('Gold', (1.0, .78, .35), 1., .18); lens = material('Lens', (.006, .008, .012), .2, .1); pad = material('Pad', (.9, .9, .85), 0., .3, alpha=.6)
    for side in (-1, 1):
        ex, ez, ey = side * 3.35, 2.35, -5.75; outline = []; K = 56
        for k in range(K):                               # teardrop lens outline, wider at the top outer corner
            a = 2 * math.pi * k / K; c, s = math.cos(a), math.sin(a); rx = 2.75 + .25 * side * c; rz = 2.25 + (.45 if s < 0 else 0) * (1 - .35 * side * c)
            outline.append((ex + rx * c, rz * s + ez))
        wrap = lambda x, z: ey + .028 * (x * x) + .012 * (z - ez) ** 2          # the lens curves round the face
        vs = [(ex, wrap(ex, ez) - .25, ez)] + [(x, wrap(x, z), z) for x, z in outline]; fs = [(0, 1 + k, 1 + (k + 1) % K) for k in range(K)]
        add(mesh(f'Lens{side}', vs, fs), lens)
        tube(f'Rim{side}', [(x, wrap(x, z) - .02, z) for x, z in outline] + [(outline[0][0], wrap(*outline[0]) - .02, outline[0][1])] * 2, .13, gold).data.splines[0].use_cyclic_u = True
        hinge = (side * 6.35, wrap(side * 6.1, 3.2) + .1, 3.25)
        tube(f'Arm{side}', [hinge, (side * 7.75, -1.5, 3.2), (side * 8.05, 3.5, 3.0), (side * 7.9, 7.4, 2.3), (side * 7.6, 9.0, .2)], .12, gold)
        tube(f'Pad{side}', [(side * 1.0, -5.9, 1.7), (side * 1.25, -5.35, .9), (side * 1.45, -5.1, .2)], .16, pad)
    tube('Bridge', [(-.95, -6.05, 3.55), (0, -6.3, 3.95), (.95, -6.05, 3.55)], .13, gold)
    tube('Bar', [(-1.6, -6.0, 4.6), (0, -6.35, 4.85), (1.6, -6.0, 4.6)], .11, gold)
else:
    raise SystemExit('unknown model ' + MODEL)

# Studio light fixed to the camera: highlights slide over the model as the head turns.
world = bpy.data.worlds.new('World'); scene.world = world; world.use_nodes = True; nodes = world.node_tree.nodes; links = world.node_tree.links; background = next(n for n in nodes if n.type == 'BACKGROUND')
sky = nodes.new('ShaderNodeTexGradient'); mapping = nodes.new('ShaderNodeMapping'); coord = nodes.new('ShaderNodeTexCoord'); ramp = nodes.new('ShaderNodeValToRGB')
mapping.inputs['Rotation'].default_value = (0, math.radians(-90), 0); links.new(coord.outputs['Generated'], mapping.inputs['Vector']); links.new(mapping.outputs['Vector'], sky.inputs['Vector']); links.new(sky.outputs['Fac'], ramp.inputs['Fac'])
ramp.color_ramp.elements[0].color = (.10, .09, .08, 1); ramp.color_ramp.elements[1].color = (1.0, .98, .95, 1); ramp.color_ramp.elements[0].position = .35
links.new(ramp.outputs['Color'], background.inputs['Color']); background.inputs['Strength'].default_value = 1.15
for name, location, power, size, colour in (('Key', (-22, -38, 30), 26000, 22, (1, .97, .92)), ('Fill', (30, -30, 6), 9000, 30, (.85, .92, 1)), ('Rim', (0, 30, 34), 16000, 18, (1, 1, 1))):
    light = bpy.data.lights.new(name, 'AREA'); light.energy = power; light.size = size; light.color = colour; obj = bpy.data.objects.new(name, light); scene.collection.objects.link(obj); obj.location = location
    obj.rotation_euler = (Vector((0, 0, CENTRE_Z + 4)) - Vector(location)).to_track_quat('-Z', 'Y').to_euler()
camera = bpy.data.cameras.new('Camera'); camera.type = 'ORTHO'; camera.ortho_scale = 2 * HALF; camera.clip_end = 300; eye = bpy.data.objects.new('Camera', camera); scene.collection.objects.link(eye)
eye.location = (0, -90, CENTRE_Z); eye.rotation_euler = (math.radians(90), 0, 0); scene.camera = eye
for engine in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):
    try: scene.render.engine = engine; break
    except TypeError: pass
try: scene.eevee.use_raytracing = True; scene.eevee.taa_render_samples = 24
except AttributeError: pass
render = scene.render; render.resolution_x = render.resolution_y = CELL if not PREVIEW else 512; render.resolution_percentage = 100; render.film_transparent = True
render.image_settings.file_format = 'PNG'; render.image_settings.color_mode = 'RGBA'; scene.view_settings.view_transform = 'Standard'; scene.view_settings.look = 'None'
views = [(y, p) for p in PITCHES for y in YAWS] if not PREVIEW else [(0, 0), (-35, 0), (35, 10), (0, -20)]
for yaw, pitch in views:
    head.matrix_world = Matrix.Rotation(math.radians(pitch), 4, 'X') @ Matrix.Rotation(math.radians(yaw), 4, 'Z')
    render.filepath = f'{OUT}/v_{yaw:+03d}_{pitch:+03d}.png'; bpy.ops.render.render(write_still=True)
print('RENDERED', len(views), scene.render.engine)
