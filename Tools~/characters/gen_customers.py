# Alba PC - customer base characters (MPFB2 / MakeHuman, CC0 output)
# usage: blender -b -P gen_customers.py -- <outdir> <preview|final>
# Builds the 12 base customers (6 age groups x male/female), Korean look:
# asian phenotype, yellow-toned (asian) skin maps only; MakeHuman community hair (CC0 / CC-BY).
import bpy, sys, os, math, random
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:]
OUT = argv[0]
MODE = argv[1] if len(argv) > 1 else 'preview'
os.makedirs(OUT, exist_ok=True)
random.seed(11)

from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# MakeHuman age macro: 0 -> 1y, 0.1875 -> 11y, 0.5 -> 25y, 1.0 -> 90y
def age_macro(years):
    if years <= 11: return 0.1875 * (years - 1) / 10
    if years <= 25: return 0.1875 + 0.3125 * (years - 11) / 14
    return 0.5 + 0.5 * (years - 25) / 65

# skin maps per life stage: 'fair' uses the caucasian texture, 'yellow' the asian one
SKIN = {
    ('young', 'yellow', 'm'): 'young_asian_male.mhmat',    ('young', 'yellow', 'f'): 'young_asian_female.mhmat',
    ('young', 'fair', 'm'): 'young_caucasian_male.mhmat',  ('young', 'fair', 'f'): 'young_caucasian_female.mhmat',
    ('middle', 'yellow', 'm'): 'middleage_asian_male.mhmat', ('middle', 'yellow', 'f'): 'middleage_asian_female.mhmat',
    ('middle', 'fair', 'm'): 'middleage_caucasian_male.mhmat', ('middle', 'fair', 'f'): 'middleage_caucasian_female.mhmat',
    ('old', 'yellow', 'm'): 'old_asian_male.mhmat',        ('old', 'yellow', 'f'): 'old_asian_female.mhmat',
    ('old', 'fair', 'm'): 'old_caucasian_male.mhmat',      ('old', 'fair', 'f'): 'old_caucasian_female.mhmat',
}

# id, label, sex, years, stage, tone, height, weight, muscle, hair, clothes
def H(n): return 'alba_hair_%s.mhclo' % n
def C(*n): return ['alba_%s.mhclo' % x for x in n]
CUSTOMERS = [
    ('kid_m',     '초등 남',  'm', 10, 'young',  'yellow', 0.50, 0.50, 0.50, 'short02.mhclo', C('tee_lemon', 'shorts_red_kid', 'sneakers_kid_blue')),
    ('kid_f',     '초등 여',  'f', 10, 'young',  'yellow',   0.50, 0.45, 0.45, 'ponytail01.mhclo', C('hoodie_ivory', 'kid_pants_khaki', 'sneakers_kid_pink')),
    ('teen_m',    '중고 남',  'm', 16, 'young',  'yellow', 0.55, 0.45, 0.50, 'littleright_bobcut_hair.mhclo', C('shirt_school_white', 'blazer_school_navy', 'school_pants_grey', 'loafer_black')),
    ('teen_f',    '중고 여',  'f', 16, 'young',  'yellow',   0.50, 0.42, 0.45, 'toigo_blunt_bob_with_bangs.mhclo', C('shirt_school_white', 'blazer_school_navy_ribbon', 'skirt_school_check', 'loafer_black')),
    ('univ_m',    '대학 남',  'm', 22, 'young',  'yellow', 0.60, 0.45, 0.55, 'culturalibre_hair_05.mhclo', C('hoodie_grey', 'wide_beige', 'sneakers_white')),
    ('univ_f',    '대학 여',  'f', 22, 'young',  'yellow',   0.50, 0.40, 0.45, 'elvs_katherine_hair.mhclo', C('tee_black', 'wide_denim', 'sneakers_white')),
    ('adult30_m', '30대 남',  'm', 35, 'middle', 'yellow', 0.58, 0.55, 0.55, 'short03.mhclo', C('police_shirt', 'police_vest', 'police_pants', 'policeboots_black')),
    ('adult30_f', '30대 여',  'f', 35, 'middle', 'yellow',   0.50, 0.45, 0.45, 'toigo_blunt_bob.mhclo', C('shirt_office_blue', 'suit_grey', 'slacks_black', 'dress_brown')),
    ('adult45_m', '40~50대 남', 'm', 48, 'middle', 'yellow', 0.52, 0.65, 0.50, 'short01.mhclo', C('workshirt_grey', 'hivis_vest', 'workpants_navy', 'workboots_brown')),
    ('adult45_f', '40~50대 여', 'f', 48, 'middle', 'yellow', 0.45, 0.58, 0.45, 'bob01.mhclo', C('knit_brown', 'midi_beige', 'loafer_black')),
    ('senior_m',  '60대 남',  'm', 65, 'old',    'yellow', 0.45, 0.55, 0.40, 'short02.mhclo', C('knit_cream', 'workjacket_khaki', 'slacks_grey', 'dress_brown')),
    ('senior_f',  '60대 여',  'f', 65, 'old',    'yellow',   0.40, 0.55, 0.40, 'toigo_curled_under_bob.mhclo', C('padding_purple', 'slacks_black', 'sneakers_black')),
]
# body types (20s / 30s): chubby, muscular (men), very slender (women)
BODY_TYPES = [
    ('b20_m_fat',   '20대 남 통통', 'm', 23, 'young',  'yellow', 0.55, 1.00, 0.30, 'short02.mhclo', C('tee_navy', 'jeans_blue', 'sneakers_black')),
    ('b20_m_mus',   '20대 남 근육', 'm', 24, 'young',  'yellow', 0.62, 0.55, 1.00, 'culturalibre_hair_05.mhclo', C('tee_black', 'jogger_grey', 'sneakers_white')),
    ('b20_f_fat',   '20대 여 통통', 'f', 23, 'young',  'yellow', 0.48, 1.00, 0.30, 'o4saken_chinesebob01.mhclo', C('tee_white', 'jeans_blue', 'sneakers_white')),
    ('b20_f_slim',  '20대 여 슬림', 'f', 22, 'young',  'yellow',   0.58, 0.00, 0.25, 'elvs_katherine_hair.mhclo', C('tee_white', 'wide_denim', 'sneakers_white')),
    ('b30_m_fat',   '30대 남 비만', 'm', 36, 'middle', 'yellow', 0.52, 1.00, 0.25, 'short03.mhclo', C('shirt_office_blue', 'slacks_grey', 'dress_brown')),
    ('b30_m_mus',   '30대 남 근육', 'm', 34, 'middle', 'yellow',   0.62, 0.60, 1.00, 'culturalibre_hair_02.mhclo', C('tee_grey', 'cargo_olive', 'sneakers_black')),
    ('b30_f_fat',   '30대 여 통통', 'f', 35, 'middle', 'yellow', 0.46, 1.00, 0.30, 'toigo_curled_under_bob.mhclo', C('knit_cream', 'slacks_black', 'loafer_black')),
    ('b30_f_slim',  '30대 여 슬림', 'f', 33, 'middle', 'yellow',   0.56, 0.00, 0.25, 'long01.mhclo', C('knit_brown', 'midi_black', 'loafer_black')),
]
LINEUP = argv[2] if len(argv) > 2 else 'base'
if LINEUP == 'body': CUSTOMERS = BODY_TYPES

def hair_tint(objs, years):
    """Korean hair colour: near-black / dark brown, grey for seniors (works on any hair texture)."""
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
                hs.inputs['Saturation'].default_value = 0.55 if years < 60 else 0.0
                hs.inputs['Value'].default_value = 0.2 if years < 60 else 1.7
                nt.links.new(n.outputs['Color'], hs.inputs['Color'])
                for l in links:
                    nt.links.new(hs.outputs['Color'], l.to_socket)

def relax_pose(rig, sex):
    """Arms down from the A-pose for the lineup render (rest pose is untouched for Unity)."""
    if rig is None or rig.type != 'ARMATURE': return
    pb = rig.pose.bones
    for side, sgn in (('Left', 1), ('Right', -1)):
        for nm, rot in (('%sArm' % side, (0.0, 0.0, -sgn * 0.75)), ('%sForeArm' % side, (0.0, 0.0, 0.0))):
            b = pb.get('mixamorig:' + nm)
            if b:
                b.rotation_mode = 'XYZ'; b.rotation_euler = rot

def build(c, x, y):
    cid, label, sex, years, stage, tone, h, w, mu, hair, clothes = c
    info = HumanService._create_default_human_info_dict()
    ph = info['phenotype']
    ph['gender'] = 1.0 if sex == 'm' else 0.0
    ph['age'] = age_macro(years)
    ph['height'] = h; ph['weight'] = w; ph['muscle'] = mu
    ph['proportions'] = 0.5
    ph['cupsize'] = 0.45 if years >= 16 else 0.3
    ph['race'] = {'asian': 0.9, 'caucasian': 0.1, 'african': 0.0}
    info['name'] = cid
    info['rig'] = 'mixamo_unity'
    info['eyes'] = 'high-poly.mhclo'
    info['eyes_material_type'] = 'MAKESKIN'
    info['eyebrows'] = 'eyebrow001.mhclo' if sex == 'm' else 'eyebrow006.mhclo'
    info['eyelashes'] = 'eyelashes01.mhclo' if sex == 'm' else 'eyelashes02.mhclo'
    info['teeth'] = 'teeth_base.mhclo'
    info['hair'] = hair
    info['clothes'] = clothes
    info['skin_mhmat'] = SKIN[(stage, tone, sex)]
    info['skin_material_type'] = 'ENHANCED_SSS'
    info['alternative_materials'] = {}
    st = HumanService.get_default_deserialization_settings()
    st['subdiv_levels'] = 0
    st['override_rig'] = 'PRESET'
    before = set(bpy.data.objects)
    basemesh = HumanService.deserialize_from_dict(info, st)
    new = [o for o in bpy.data.objects if o not in before]
    hair_objs = [o for o in new if 'hair' in o.name.lower() or hair.split('.')[0] in o.name.lower()]
    if not hair.startswith('alba_'): hair_tint(hair_objs, years)
    relax_pose(next((o for o in new if o.type == 'ARMATURE'), None), sex)
    # move the whole character (root = rig if present)
    roots = [o for o in new if o.parent is None]
    for o in roots:
        o.location.x += x; o.location.y += y
    coll = bpy.data.collections.new(cid); scene.collection.children.link(coll)
    for o in new:
        for uc in list(o.users_collection): uc.objects.unlink(o)
        coll.objects.link(o)
    return basemesh, new

SPACING = 0.62
if LINEUP == 'body': SPACING = 0.8
for i, c in enumerate(CUSTOMERS):
    build(c, (i - (len(CUSTOMERS) - 1) / 2) * SPACING, 0.0)
    print('BUILT', c[0])

# ---------------------------------------------------------------- studio render
def look_rot(src, dst):
    return (Vector(dst) - Vector(src)).to_track_quat('-Z', 'Y').to_euler()
studio = bpy.data.materials.new('Studio'); studio.use_nodes = True
bs = studio.node_tree.nodes['Principled BSDF']; bs.inputs['Base Color'].default_value = (0.3, 0.3, 0.32, 1); bs.inputs['Roughness'].default_value = 0.7
bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0)); bpy.context.object.data.materials.append(studio)
bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 4, 0), rotation=(math.pi / 2, 0, 0)); bpy.context.object.data.materials.append(studio)
def area(name, loc, tgt, energy, size, color=(1, 1, 1)):
    ld = bpy.data.lights.new(name, 'AREA'); ld.energy = energy; ld.size = size; ld.color = color
    ob = bpy.data.objects.new(name, ld); scene.collection.objects.link(ob); ob.location = loc; ob.rotation_euler = look_rot(loc, tgt)
area('key', (-3, -6, 4), (0, 0, 1), 700, 5, (1, 0.96, 0.9))
area('fill', (5, -6, 2.5), (0, 0, 1), 280, 5, (0.9, 0.95, 1))
area('rim', (0, 3, 4), (0, 0, 1.2), 450, 6)
world = bpy.data.worlds.new('W'); scene.world = world
if world.node_tree is None: world.use_nodes = True
next(n for n in world.node_tree.nodes if n.type == 'BACKGROUND').inputs['Color'].default_value = (0.08, 0.08, 0.09, 1)

def text_label(body, loc):
    cu = bpy.data.curves.new('lbl', 'FONT'); cu.body = body; cu.size = 0.09; cu.align_x = 'CENTER'
    cu.font = bpy.data.fonts.load('C:/Windows/Fonts/malgunbd.ttf')
    ob = bpy.data.objects.new('lbl', cu); scene.collection.objects.link(ob); ob.location = loc; ob.rotation_euler = (math.pi / 2, 0, 0)
    m = bpy.data.materials.new('lblm'); m.use_nodes = True; m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.02, 0.02, 0.02, 1)
    ob.data.materials.append(m)
for i, c in enumerate(CUSTOMERS):
    if LINEUP == 'body':
        text_label(c[1], ((i - (len(CUSTOMERS) - 1) / 2) * SPACING, -0.55, 0.01))
    elif i % 2 == 0:
        text_label(c[1].replace(' 남', ''), ((i + 0.5 - 5.5) * SPACING, -0.55, 0.01))

cd = bpy.data.cameras.new('cam'); cd.lens = 42
cam = bpy.data.objects.new('cam', cd); scene.collection.objects.link(cam)
cam.location = (0, -10.0, 1.2); cam.rotation_euler = look_rot(cam.location, (0, 0.0, 0.82)); scene.camera = cam

scene.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
try:
    prefs.compute_device_type = 'CUDA'; prefs.get_devices()
    for d in prefs.devices: d.use = d.type == 'CUDA'
    scene.cycles.device = 'GPU'
except Exception as e: print('gpu', e)
prev = MODE == 'preview'
scene.cycles.samples = 32 if prev else 256; scene.cycles.use_denoising = True
scene.cycles.transparent_max_bounces = 64
scene.render.resolution_x, scene.render.resolution_y = (1600, 700) if prev else (3200, 1400)
try: scene.view_settings.view_transform = 'AgX'
except Exception: pass
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, 'customers_%s.blend' % LINEUP))
scene.render.filepath = os.path.join(OUT, 'customers_%s_%s.png' % (LINEUP, MODE))
bpy.ops.render.render(write_still=True)
print('DONE')
