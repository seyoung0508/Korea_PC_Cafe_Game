# Alba PC - export the MPFB customers to Unity (rigged, T-pose rest, mixamo bone names -> Unity Humanoid)
# usage: blender -b <customers_xxx.blend> -P export_customers.py -- <unity project root>
# Writes Assets/AlbaPC/Characters/<id>.fbx, Textures/*, and appends to characters.json (materials per character).
import bpy, sys, os, json, math, shutil
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index('--') + 1:]
ROOT = argv[0]
OUT = os.path.join(ROOT, 'Assets', 'AlbaPC', 'Characters')
TEX = os.path.join(OUT, 'Textures')
os.makedirs(TEX, exist_ok=True)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'; scene.cycles.samples = 1; scene.cycles.device = 'GPU'
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'CUDA'; prefs.get_devices()
    for d in prefs.devices: d.use = True
except Exception: pass

DB = os.path.join(OUT, 'characters.json')
db = json.load(open(DB, encoding='utf-8')) if os.path.exists(DB) else {'characters': []}
db['characters'] = [c for c in db['characters'] if c['id'] not in {o.name for o in bpy.data.objects if o.type == 'ARMATURE'}]

def select_only(objs, active=None):
    bpy.ops.object.mode_set(mode='OBJECT') if bpy.context.object and bpy.context.object.mode != 'OBJECT' else None
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = active or objs[0]

def to_tpose(rig):
    """rotate the arms out to horizontal so the rest pose is a T-pose (best Humanoid retargeting)"""
    select_only([rig]); bpy.ops.object.mode_set(mode='POSE')
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0); pb.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    # MPFB characters face -Y: their left is +X
    for side, sx in (('Left', 1.0), ('Right', -1.0)):
        for bn in ('Arm', 'ForeArm', 'Hand'):
            pb = rig.pose.bones.get('mixamorig:%s%s' % (side, bn))
            if not pb: continue
            d = (pb.tail - pb.head).normalized()
            q = d.rotation_difference(Vector((sx, 0, 0)))
            M = pb.matrix.copy(); t = M.to_translation()
            pb.matrix = Matrix.Translation(t) @ q.to_matrix().to_4x4() @ M.to_3x3().to_4x4()
            bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode='OBJECT')

def apply_pose_as_rest(rig, meshes):
    for m in meshes:
        if m.data.shape_keys:
            select_only([m]); bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
        select_only([m])
        for md in list(m.modifiers):
            if md.type == 'ARMATURE': continue
            try: bpy.ops.object.modifier_apply(modifier=md.name)
            except Exception as e: print('mod', m.name, md.name, e); m.modifiers.remove(md)
        for md in [md for md in m.modifiers if md.type == 'ARMATURE']:
            bpy.ops.object.modifier_apply(modifier=md.name)
    select_only([rig]); bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='SELECT'); bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    for m in meshes:
        md = m.modifiers.new('Armature', 'ARMATURE'); md.object = rig

def find_img(m, key):
    for n in m.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image and key in os.path.basename(n.image.filepath).lower(): return n.image
    return None

def first_img(m):
    for n in m.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image and 'normal' not in n.image.name.lower() and 'spec' not in n.image.name.lower() \
                and '_ao' not in n.image.name.lower(): return n.image
    return None

def save_np(arr, path, alpha):
    h, w = arr.shape[:2]
    img = bpy.data.images.new('tmp_save', w, h, alpha=alpha)
    img.pixels = arr.astype(np.float32).ravel()
    img.filepath_raw = path; img.file_format = 'PNG' if alpha else 'JPEG'
    scene.render.image_settings.quality = 92
    img.save(); bpy.data.images.remove(img)

def bake_color(ob, m, size, tag, alpha_src=None):
    """bake the material's diffuse colour (takes care of MPFB node groups / hair tint) to a texture"""
    nt = m.node_tree
    img = bpy.data.images.new('bake_' + tag, size, size, alpha=False)
    n = nt.nodes.new('ShaderNodeTexImage'); n.image = img; nt.nodes.active = n
    others = [s.material for s in ob.material_slots if s.material and s.material != m]
    select_only([ob])
    bpy.ops.object.bake(type='DIFFUSE', pass_filter={'COLOR'}, margin=8)
    px = np.array(img.pixels[:]).reshape(size, size, 4)
    nt.nodes.remove(n); bpy.data.images.remove(img)
    alpha = False
    if alpha_src is not None:
        a = alpha_src
        if a.size[0] != size:
            a = a.copy(); a.scale(size, size)
        ap = np.array(a.pixels[:]).reshape(size, size, 4)[..., 3]
        px[..., 3] = ap; alpha = True
    else:
        px[..., 3] = 1.0
    fn = '%s.%s' % (tag, 'png' if alpha else 'jpg')
    save_np(px, os.path.join(TEX, fn), alpha)
    return fn

copied = {}
def copy_img(img):
    if img is None: return None
    src = bpy.path.abspath(img.filepath)
    if not os.path.exists(src) or os.path.getsize(src) > 3_000_000: return None
    fn = os.path.basename(src)
    if fn not in copied:
        shutil.copyfile(src, os.path.join(TEX, fn)); copied[fn] = 1
    return fn

for rig in [o for o in bpy.data.objects if o.type == 'ARMATURE']:
    cid = rig.name
    meshes = [c for c in rig.children if c.type == 'MESH']
    for t in [m for m in meshes if 'teeth' in m.name]:
        meshes.remove(t); bpy.data.objects.remove(t, do_unlink=True)
    rig.location = (0, 0, 0)
    bpy.context.view_layer.update()
    to_tpose(rig)
    apply_pose_as_rest(rig, meshes)
    mats = []
    for ob in meshes:
        for slot in ob.material_slots:
            m = slot.material
            if not m or not m.use_nodes: continue
            kind = 'body' if ob.name.endswith('.body') else ('hair' if any(k in ob.name.lower() for k in ('hair', 'bob', 'ponytail', 'short0', 'long0')) else
                   ('brow' if 'eyebrow' in ob.name or 'eyelash' in ob.name else ('eye' if 'high-poly' in ob.name else 'cloth')))
            e = dict(name=m.name, kind=kind, albedo=None, normal=None, alpha=kind in ('hair', 'brow'))
            if kind == 'body':
                e['albedo'] = bake_color(ob, m, 2048, '%s_skin' % cid)
                e['normal'] = copy_img(find_img(m, 'normal'))
            elif kind == 'hair':
                src = first_img(m)
                e['albedo'] = bake_color(ob, m, 1024, '%s_hair' % cid, alpha_src=src)
                e['normal'] = copy_img(find_img(m, 'normal'))
            else:
                img = first_img(m)
                if kind == 'cloth':
                    # procedural cloth materials -> bake once per garment (shared by every character wearing it)
                    tag = m.name.split('.', 1)[-1]
                    fn = tag + '.jpg'
                    e['albedo'] = fn if os.path.exists(os.path.join(TEX, fn)) else bake_color(ob, m, 1024, tag)
                else:
                    e['albedo'] = copy_img(img)
                e['normal'] = copy_img(find_img(m, 'normal'))
            mats.append(e)
            print('MAT', cid, m.name, kind, e['albedo'])
    select_only([rig] + meshes, rig)
    bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, cid + '.fbx'), use_selection=True, object_types={'ARMATURE', 'MESH'},
                             apply_unit_scale=True, apply_scale_options='FBX_SCALE_ALL', axis_forward='-Z', axis_up='Y',
                             use_mesh_modifiers=True, mesh_smooth_type='FACE', add_leaf_bones=False, bake_anim=False,
                             primary_bone_axis='Y', secondary_bone_axis='X', armature_nodetype='NULL', path_mode='STRIP')
    db['characters'].append(dict(id=cid, materials=mats))
    print('EXPORTED', cid)
json.dump(db, open(DB, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
print('DONE')
