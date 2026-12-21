"""Pack the rendered views into one sheet: columns = yaw -70..70, rows = pitch -25..25. usage: pack_face_model_views.py <views folder> <out.png>"""
import sys, glob, os
from PIL import Image
files = sorted(glob.glob(os.path.join(sys.argv[1], 'v_*.png'))); views = {}
for f in files:
    _, yaw, pitch = os.path.basename(f)[:-4].split('_'); views[int(yaw), int(pitch)] = f
yaws = sorted({k[0] for k in views}); pitches = sorted({k[1] for k in views}); cell = Image.open(files[0]).width
sheet = Image.new('RGBA', (cell * len(yaws), cell * len(pitches)), (0, 0, 0, 0))
for (yaw, pitch), f in views.items(): sheet.paste(Image.open(f).convert('RGBA'), (yaws.index(yaw) * cell, pitches.index(pitch) * cell))
sheet.save(sys.argv[2], optimize=True); print(sheet.size, len(yaws), len(pitches), os.path.getsize(sys.argv[2]))
