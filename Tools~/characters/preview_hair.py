# Alba PC - hairstyle contact sheet (head & shoulders), front + 3/4 back view
# usage: blender -b -P preview_hair.py -- <out.png> <m|f> style_color style_color ...
import bpy, sys, os, math
from mathutils import Vector
from bl_ext.user_default.mpfb.services.humanservice import HumanService

argv = sys.argv[sys.argv.index('--') + 1:]
OUT, SEX, HAIRS = argv[0], argv[1], argv[2:]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def human(hair, x, y, rotz):
    info = HumanService._create_default_human_info_dict()
    ph = info['phenotype']
    ph['gender'] = 1.0 if SEX == 'm' else 0.0; ph['age'] = 0.5 + 0.5 * (24 - 25) / 65 if False else 0.465
    ph['race'] = {'asian': 0.9, 'caucasian': 0.1, 'african': 0.0}
    ph['weight'] = 0.45; ph['muscle'] = 0.5; ph['height'] = 0.5; ph['cupsize'] = 0.45
    info['eyes'] = 'high-poly.mhclo'; info['eyes_material_type'] = 'MAKESKIN'
    info['eyebrows'] = 'eyebrow001.mhclo' if SEX == 'm' else 'eyebrow006.mhclo'
    info['eyelashes'] = 'eyelashes01.mhclo' if SEX == 'm' else 'eyelashes02.mhclo'
    info['hair'] = 'alba_hair_%s.mhclo' % hair
    info['clothes'] = ['alba_tee_white.mhclo']
    info['skin_mhmat'] = 'young_asian_%s.mhmat' % ('male' if SEX == 'm' else 'female')
    info['skin_material_type'] = 'ENHANCED_SSS'
    info['rig'] = ''
    st = HumanService.get_default_deserialization_settings(); st['subdiv_levels'] = 0
    before = set(bpy.data.objects)
    HumanService.deserialize_from_dict(info, st)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        if o.parent is None:
            o.location.x += x; o.location.y += y; o.rotation_euler.z = rotz

SP = 0.42
for i, h in enumerate(HAIRS):
    human(h, i * SP, 0, 0)
    human(h, i * SP, 1.6, math.radians(150))
    print('BUILT', h)

def look_rot(src, dst): return (Vector(dst) - Vector(src)).to_track_quat('-Z', 'Y').to_euler()
W = (len(HAIRS) - 1) * SP
mat = bpy.data.materials.new('bg'); mat.use_nodes = True
mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.35, 0.36, 0.38, 1)
bpy.ops.mesh.primitive_plane_add(size=60, location=(W / 2, 4, 0), rotation=(math.pi / 2, 0, 0)); bpy.context.object.data.materials.append(mat)
def area(loc, tgt, e, s):
    ld = bpy.data.lights.new('a', 'AREA'); ld.energy = e; ld.size = s
    ob = bpy.data.objects.new('a', ld); scene.collection.objects.link(ob); ob.location = loc; ob.rotation_euler = look_rot(loc, tgt)
area((W / 2 - 2, -4, 3), (W / 2, 0, 1.5), 900, 4); area((W / 2 + 3, -3, 2), (W / 2, 0, 1.5), 350, 4); area((W / 2, 3, 3.5), (W / 2, 0.8, 1.5), 700, 5)
world = bpy.data.worlds.new('W'); scene.world = world; world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.25
# two cameras rendered into one image via two passes
cd = bpy.data.cameras.new('c'); cd.type = 'ORTHO'; cd.ortho_scale = max(W + SP, 1.0) * 1.02
cam = bpy.data.objects.new('cam', cd); scene.collection.objects.link(cam); scene.camera = cam
scene.render.engine = 'CYCLES'; scene.cycles.device = 'GPU'; scene.cycles.samples = 64; scene.cycles.use_denoising = True
scene.cycles.transparent_max_bounces = 64
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'CUDA'; prefs.get_devices()
for d in prefs.devices: d.use = True
scene.render.resolution_x = int(260 * len(HAIRS)); scene.render.resolution_y = 300
scene.view_settings.view_transform = 'AgX'
cd.ortho_scale = W + SP
cam.location = (W / 2, -5, 1.47); cam.rotation_euler = (math.pi / 2, 0, 0)
cd.shift_y = 0.0
scene.render.resolution_y = int(scene.render.resolution_x * 0.36 / (W + SP))
scene.render.filepath = OUT.replace('.png', '_front.png'); bpy.ops.render.render(write_still=True)
cam.location = (W / 2, -5, 1.47)
for o in scene.objects:
    if o.type in ('MESH',) and o.location.y > 1.0: pass
# back view: move the back row in front of the camera
for o in list(scene.objects):
    if o.parent is None and o.type != 'LIGHT' and o.name not in ('cam',) and abs(o.location.y - 1.6) < 0.01:
        o.location.y = 0.0
    elif o.parent is None and o.type not in ('LIGHT', 'CAMERA') and abs(o.location.y) < 0.01 and o.rotation_euler.z == 0:
        o.location.y = -2.5
        for c in [o] + list(o.children_recursive): c.hide_render = True
scene.render.filepath = OUT.replace('.png', '_back.png'); bpy.ops.render.render(write_still=True)
print('DONE')
