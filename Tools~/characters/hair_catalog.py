# Alba PC - contact sheet of the installed MakeHuman hair assets on a Korean head
# usage: blender -b -P hair_catalog.py -- <out.png> <m|f> hair1 hair2 ...
import bpy, sys, os, math
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:]
OUT, SEX, HAIRS = argv[0], argv[1], argv[2:]

from bl_ext.user_default.mpfb.services.humanservice import HumanService

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
COLS = 8
SP = 0.5

def hair_tint(objs):
    for ob in objs:
        for slot in ob.material_slots:
            m = slot.material
            if not m or not m.node_tree: continue
            nt = m.node_tree
            for n in list(nt.nodes):
                if n.type != 'TEX_IMAGE': continue
                links = [l for l in n.outputs['Color'].links if l.to_socket.name != 'Alpha']
                if not links: continue
                hs = nt.nodes.new('ShaderNodeHueSaturation')
                hs.inputs['Saturation'].default_value = 0.55; hs.inputs['Value'].default_value = 0.2
                nt.links.new(n.outputs['Color'], hs.inputs['Color'])
                for l in links: nt.links.new(hs.outputs['Color'], l.to_socket)

for i, hair in enumerate(HAIRS):
    info = HumanService._create_default_human_info_dict()
    ph = info['phenotype']
    ph['gender'] = 1.0 if SEX == 'm' else 0.0; ph['age'] = 0.5
    ph['race'] = {'asian': 0.9, 'caucasian': 0.1, 'african': 0.0}
    info['name'] = 'h%d' % i
    info['eyes'] = 'high-poly.mhclo'; info['eyes_material_type'] = 'MAKESKIN'
    info['eyebrows'] = 'eyebrow001.mhclo' if SEX == 'm' else 'eyebrow006.mhclo'
    info['eyelashes'] = 'eyelashes01.mhclo'
    info['hair'] = hair + '.mhclo'
    info['clothes'] = ['alba_tee_white.mhclo']
    info['skin_mhmat'] = 'young_asian_%s.mhmat' % ('male' if SEX == 'm' else 'female')
    info['skin_material_type'] = 'ENHANCED_SSS'
    st = HumanService.get_default_deserialization_settings(); st['subdiv_levels'] = 0
    before = set(bpy.data.objects)
    try:
        HumanService.deserialize_from_dict(info, st)
    except Exception as e:
        print('FAIL', hair, e); continue
    new = [o for o in bpy.data.objects if o not in before]
    hair_tint([o for o in new if hair.lower() in o.name.lower() or 'hair' in o.name.lower()])
    x = (i % COLS) * SP; y = (i // COLS) * 2.0
    for o in new:
        if o.parent is None: o.location.x += x + (i // COLS) * 100.0
    print('OK', hair)

rows = math.ceil(len(HAIRS) / COLS)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); scene.collection.objects.link(cam)
cam.data.type = 'ORTHO'
cam.data.ortho_scale = COLS * SP
cam.rotation_euler = (math.pi / 2, 0, 0)
scene.camera = cam
scene.render.resolution_x = COLS * 260; scene.render.resolution_y = int(0.55 / (COLS * SP) * COLS * 260)
lights = []
for nm, loc, e in (('key', (-2, -4, 3), 900), ('fill', (4, -4, 2), 400), ('rim', (1, 3, 3), 500)):
    L = bpy.data.lights.new(nm, 'AREA'); L.energy = e; L.size = 4
    o = bpy.data.objects.new(nm, L); scene.collection.objects.link(o); lights.append((o, Vector(loc)))
w = bpy.data.worlds.new('w'); scene.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs['Color'].default_value = (0.35, 0.36, 0.38, 1)
scene.render.engine = 'CYCLES'; scene.cycles.samples = 32; scene.cycles.use_denoising = True
scene.cycles.transparent_max_bounces = 64
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'CUDA'; prefs.get_devices()
    for d in prefs.devices: d.use = True
    scene.cycles.device = 'GPU'
except Exception: pass
scene.view_settings.view_transform = 'AgX'
import numpy as np
tiles = []
for r in range(rows):
    ox = r * 100.0
    cam.location = (ox + (COLS - 1) * SP / 2, -3, 1.55)
    for o, loc in lights:
        o.location = loc + Vector((ox, 0, 0))
        o.rotation_euler = (Vector((ox + (COLS - 1) * SP / 2, 0, 1.3)) - o.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = OUT + '_r%d.png' % r
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(scene.render.filepath)
    tiles.append(np.array(im.pixels[:]).reshape(im.size[1], im.size[0], 4))
full = np.concatenate(tiles[::-1], axis=0)
out = bpy.data.images.new('sheet', full.shape[1], full.shape[0], alpha=True)
out.pixels = full.ravel(); out.filepath_raw = OUT; out.file_format = 'PNG'; out.save()
print('DONE')
