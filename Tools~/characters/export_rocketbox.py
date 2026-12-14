# Alba PC - convert Microsoft Rocketbox avatars (MIT) into Alba PC customers.
#   * bones renamed to the names BodyRig expects (Hips, Spine, LeftArm, ...), legs re-parented to the hips,
#     clavicles to the chest, rest pose turned into a T-pose
#   * skin tinted to an East-Asian tone (per character), blond hair darkened, textures written as jpg/png
# usage: blender -b -P export_rocketbox.py -- <unity project root> <rocketbox Avatars dir> [id ...]
# Writes Assets/AlbaPC/Characters/<id>.fbx, Textures/*, characters.json
import bpy, sys, os, re, json, glob, colorsys
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index('--') + 1:]
ROOT, SRC = argv[0], argv[1]
ONLY = set(argv[2:])
OUT = os.path.join(ROOT, 'Assets', 'AlbaPC', 'Characters')
TEX = os.path.join(OUT, 'Textures')
os.makedirs(TEX, exist_ok=True)

# id -> (rocketbox avatar, skin target sRGB 0..255, darken hair)
CAST = {   # only avatars that are East-Asian in the original Rocketbox set - textures used as they are
    'm_adult09': ('Adults/Male_Adult_09', None, False),
    'm_adult10': ('Adults/Male_Adult_10', None, False),
    'm_office02': ('Professions/Business_Male_02', None, False),
    'f_adult03': ('Adults/Female_Adult_03', None, False),
    'f_sports02': ('Professions/Sports_Female_02', None, False),
}

RENAME = {'Pelvis': 'Hips', 'Spine': 'Spine', 'Spine1': 'Spine1', 'Spine2': 'Spine2', 'Neck': 'Neck', 'Head': 'Head'}
for s, S in (('L', 'Left'), ('R', 'Right')):
    RENAME.update({f'{s} Clavicle': f'{S}Shoulder', f'{s} UpperArm': f'{S}Arm', f'{s} Forearm': f'{S}ForeArm',
                   f'{s} Hand': f'{S}Hand', f'{s} Thigh': f'{S}UpLeg', f'{s} Calf': f'{S}Leg', f'{s} Foot': f'{S}Foot',
                   f'{s} Toe0': f'{S}ToeBase'})
    for fi, fn in enumerate(('Thumb', 'Index', 'Middle', 'Ring', 'Pinky')):
        RENAME[f'{s} Finger{fi}'] = f'{S}Hand{fn}1'
        RENAME[f'{s} Finger{fi}1'] = f'{S}Hand{fn}2'
        RENAME[f'{s} Finger{fi}2'] = f'{S}Hand{fn}3'



def select_only(objs, active=None):
    if bpy.context.object and bpy.context.object.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = active or objs[0]

# ---------------------------------------------------------------- textures
def load_px(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    bpy.data.images.remove(img)
    return px

def save_px(px, path, alpha, size=None):
    h, w = px.shape[:2]
    img = bpy.data.images.new('tmp_save', w, h, alpha=alpha)
    img.pixels = px.astype(np.float32).ravel()
    if size and size != w: img.scale(size, int(size * h / w))
    img.filepath_raw = path; img.file_format = 'PNG' if alpha else 'JPEG'
    bpy.context.scene.render.image_settings.quality = 90
    img.save(); bpy.data.images.remove(img)

def rgb_to_hsv(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = rgb.max(-1); mn = rgb.min(-1); d = mx - mn + 1e-6
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) / 6.0
    s = np.where(mx > 0, (mx - mn) / (mx + 1e-6), 0)
    return h, s, mx

def chroma(rgb):
    s = rgb.sum(-1, keepdims=True) + 1e-4
    return rgb[..., :2] / s

def skin_reference(head):
    h, s, v = rgb_to_hsv(head[..., :3])
    cand = (h < 0.13) & (s > 0.12) & (s < 0.7) & (v > 0.3) & (v < 0.98)
    pix = head[..., :3][cand]
    return np.median(pix, axis=0)

def blur(m, r):
    """box blur (separable, via cumulative sums)"""
    out = m
    for ax in (0, 1):
        c = np.cumsum(np.pad(out, [(r + 1, r) if i == ax else (0, 0) for i in range(2)], mode='edge'), axis=ax)
        if ax == 0: out = (c[2 * r + 1:] - c[:-2 * r - 1]) / (2 * r + 1)
        else: out = (c[:, 2 * r + 1:] - c[:, :-2 * r - 1]) / (2 * r + 1)
    return out

def lum(rgb): return rgb[..., 0] * 0.3 + rgb[..., 1] * 0.59 + rgb[..., 2] * 0.11

def skin_mask(px, ref, loose):
    """skin = close to the reference skin chroma and not much darker than it"""
    c = chroma(px[..., :3]); cr = chroma(ref[None, None, :])
    d = np.linalg.norm(c - cr, axis=-1)
    l = lum(px[..., :3]) / lum(ref)
    full, zero = (0.035, 0.07) if loose else (0.025, 0.05)
    m = np.clip((zero - d) / (zero - full), 0, 1)
    lo = 0.4 if loose else 0.6
    m *= np.clip((l - lo) / 0.2, 0, 1)             # dark brown hair / brown clothes are not skin
    return m

def tint_skin(px, ref, target, mask):
    l = np.clip(lum(px[..., :3]) / lum(ref), 0, 3) ** 0.75
    flat = target[None, None, :] * l[..., None]                 # target chroma, original shading
    keep = px[..., :3] * (target / np.maximum(ref, 1e-3))       # original detail (lips, blush)
    new = np.clip(0.65 * flat + 0.35 * keep, 0, 1)
    out = px.copy()
    out[..., :3] = px[..., :3] * (1 - mask[..., None]) + new * mask[..., None]
    return out

HAIR = np.array([0.075, 0.058, 0.048])
BLOND = {'kid_f01'}     # hair with skin-like colour: darken the whole scalp

def hair_mask(px, skin_m, face, blond=False):
    """large, non-skin, warm-coloured regions of the head texture (painted hair, ponytails)"""
    h, s, v = rgb_to_hsv(px[..., :3])
    warm = ((h > 0.035) & (h < 0.2) & (v > 0.06) & (s > 0.08)).astype(np.float32)   # lips (red) excluded
    # strands: hair has much more fine detail than skin (blond hair has the same chroma as skin)
    L = lum(px[..., :3]); mu = blur(L, 3)
    sd = blur(np.sqrt(np.clip(blur(L * L, 3) - mu * mu, 0, None)), 20)
    strands = np.clip((sd - 0.014) / 0.008, 0, 1)
    face, scalp, eye = face
    side = np.clip(1 - face - scalp - eye, 0, 1)                       # temples, ears, back of the head
    m_scalp = scalp * (v > 0.12) * (1.0 if blond else np.maximum(1 - skin_m, strands))
    m_side = side * warm * (1 - skin_m) * strands                      # hair strands, not ears / shaded skin
    m = np.maximum(m_scalp, m_side) * (1 - face) * (1 - eye)
    return np.clip(blur(m, 2) * 1.3, 0, 1)

def brown_eyes(px, face):
    """blue / green / grey irises -> dark brown (eyeball texture lives in the head texture, outside the face area)"""
    h, s, v = rgb_to_hsv(px[..., :3])
    m = ((h > 0.07) & (h < 0.8) & (v < 0.62)).astype(np.float32) * face[2]   # iris (not sclera, not red rim)
    m = blur(m, 1)
    new = np.array([0.30, 0.19, 0.12])[None, None, :] * (0.4 + 1.2 * lum(px[..., :3])[..., None])
    out = px.copy(); out[..., :3] = px[..., :3] * (1 - m[..., None]) + np.clip(new, 0, 1) * m[..., None]
    return out

def darken(px, m):
    l = lum(px[..., :3])
    new = np.clip(HAIR[None, None, :] * (0.6 + 2.2 * l[..., None]), 0, 1)
    out = px.copy()
    out[..., :3] = px[..., :3] * (1 - m[..., None]) + new * m[..., None]
    return out

def process_textures(cid, tdir, target, hair, face):
    f = {k: (glob.glob(os.path.join(tdir, f'*_{k}*.tga')) or [None])[0]
         for k in ('body_color', 'body_normal', 'head_color', 'head_normal', 'opacity_color')}
    if target is None:      # original look: only convert the textures
        res = {}
        for part in ('head', 'body'):
            px = load_px(f[part + '_color']); px[..., 3] = 1.0
            fn = f'{cid}_{part}.jpg'; save_px(px, os.path.join(TEX, fn), False); res[part] = fn
            if f[f'{part}_normal']:
                n = load_px(f[f'{part}_normal']); n[..., 3] = 1.0
                nfn = f'{cid}_{part}_normal.jpg'; save_px(n, os.path.join(TEX, nfn), False, size=1024); res[part + '_n'] = nfn
        if f['opacity_color']:
            fn = f'{cid}_hair.png'; save_px(load_px(f['opacity_color']), os.path.join(TEX, fn), True); res['opacity'] = fn
        return res
    tgt = np.array(target, dtype=np.float32) / 255.0
    g = tgt.mean(); tgt = np.clip((g + (tgt - g) * 1.2) * 0.95, 0, 1)    # a little warmer / less pale under the hall lights
    head = load_px(f['head_color'])
    ref = skin_reference(head)
    print('SKIN', cid, (ref * 255).round(), '->', target)
    res = {}
    for part in ('head', 'body'):
        px = head if part == 'head' else load_px(f['body_color'])
        m = skin_mask(px, ref, part == 'head')
        if part == 'head' and hair:
            px = brown_eyes(px, face)
            hm = hair_mask(px, m, face, cid in BLOND)
            px = darken(px, hm); m = m * (1 - hm)
        px = tint_skin(px, ref, tgt, m)
        px[..., 3] = 1.0
        fn = f'{cid}_{part}.jpg'; save_px(px, os.path.join(TEX, fn), False); res[part] = fn
        if f[f'{part}_normal']:
            n = load_px(f[f'{part}_normal']); n[..., 3] = 1.0
            nfn = f'{cid}_{part}_normal.jpg'; save_px(n, os.path.join(TEX, nfn), False, size=1024); res[part + '_n'] = nfn
    if f['opacity_color']:
        px = load_px(f['opacity_color'])
        if hair:
            px[..., :3] = np.clip(HAIR[None, None, :] * (0.6 + 2.2 * lum(px[..., :3])[..., None]), 0, 1)
        fn = f'{cid}_hair.png'; save_px(px, os.path.join(TEX, fn), True); res['opacity'] = fn
    return res

def face_mask(rig, meshes, size=2048):
    """UV mask (head texture) of the front of the face: eyes, brows, nose, mouth, forehead, chin - never treated as hair"""
    bl = rig.data.bones
    eyes = [rig.matrix_world @ b.head_local for b in bl if b.name.endswith('LEye') or b.name.endswith('REye')]
    ey = sum(e.y for e in eyes) / len(eyes); ez = sum(e.z for e in eyes) / len(eyes)
    mask = np.zeros((size, size), np.float32); scalp = np.zeros((size, size), np.float32); eye = np.zeros((size, size), np.float32)
    for ob in meshes:
        me = ob.data; me.calc_loop_triangles()
        uv = me.uv_layers.active.data
        heads = {i for i, sl in enumerate(ob.material_slots) if sl.material and sl.material.name.endswith('_head')}
        # eyeballs = small separate mesh islands right at the eye bones
        par = list(range(len(me.vertices)))
        def root(i):
            while par[i] != i: par[i] = par[par[i]]; i = par[i]
            return i
        for e in me.edges:
            a, b = root(e.vertices[0]), root(e.vertices[1])
            if a != b: par[a] = b
        isl = {}
        for v in me.vertices: isl.setdefault(root(v.index), []).append(v.index)
        eye_v = set()
        for vs in isl.values():
            if len(vs) > 600: continue
            if all(min(((ob.matrix_world @ me.vertices[i].co) - e).length for e in eyes) < 0.03 for i in vs): eye_v.update(vs)
        for tri in me.loop_triangles:
            if tri.material_index not in heads: continue
            co = [ob.matrix_world @ me.vertices[v].co for v in tri.vertices]
            c = sum(co, Vector()) / 3
            is_eye = tri.vertices[0] in eye_v
            is_face = not is_eye and c.y < ey + 0.03 and ez - 0.17 < c.z < ez + 0.05 and abs(c.x) < 0.075
            is_scalp = not is_face and not is_eye and c.z > ez + 0.05
            is_neck = not is_face and not is_eye and c.z < ez - 0.11
            if not (is_face or is_scalp or is_eye or is_neck): continue
            tgt = mask if is_face or is_neck else scalp if is_scalp else eye
            P = np.array([[uv[l].uv[0] * size, uv[l].uv[1] * size] for l in tri.loops])
            x0, y0 = np.floor(P.min(0)).astype(int); x1, y1 = np.ceil(P.max(0)).astype(int)
            x0, y0 = max(x0, 0), max(y0, 0); x1, y1 = min(x1, size - 1), min(y1, size - 1)
            if x1 < x0 or y1 < y0: continue
            X, Y = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            (ax, ay), (bx, by), (cx, cy) = P
            den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(den) < 1e-9: continue
            w0 = ((by - cy) * (X - cx) + (cx - bx) * (Y - cy)) / den
            w1 = ((cy - ay) * (X - cx) + (ax - cx) * (Y - cy)) / den
            inside = (w0 >= -0.02) & (w1 >= -0.02) & (1 - w0 - w1 >= -0.02)
            tgt[y0:y1 + 1, x0:x1 + 1] = np.maximum(tgt[y0:y1 + 1, x0:x1 + 1], inside)
    print('MASKS face %.4f scalp %.4f eye %.4f eyes %d' % (mask.mean(), scalp.mean(), eye.mean(), len(eyes)))
    if os.environ.get('RB_DEBUG'):
        for nm, mm in (('face', mask), ('scalp', scalp), ('eye', eye)):
            q = np.ones((size, size, 4), np.float32); q[..., 0] = q[..., 1] = q[..., 2] = mm
            save_px(q, os.path.join(TEX, '_dbg_%s_%s.jpg' % (rig.name, nm)), False, size=512)
    return blur(mask, 6) * (1 - eye), scalp, eye

# ---------------------------------------------------------------- rig
def convert(cid, avatar, target, hair):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    adir = os.path.join(SRC, avatar)
    name = os.path.basename(avatar)
    bpy.ops.import_scene.fbx(filepath=os.path.join(adir, 'Export', name + '.fbx'))
    for o in [o for o in bpy.data.objects if o.type == 'EMPTY']: bpy.data.objects.remove(o, do_unlink=True)
    rig = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]
    meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    for o in [rig] + meshes: o.animation_data_clear()
    select_only([rig] + meshes, rig)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    rig.name = cid; rig.data.name = cid
    for i, m in enumerate(meshes): m.name = f'{cid}_mesh{i}'
    # rename + re-parent
    select_only([rig]); bpy.ops.object.mode_set(mode='EDIT')
    eb = rig.data.edit_bones
    for b in list(eb):
        k = re.sub(r'^Bip\d+ ', '', b.name)
        if k in RENAME: b.name = RENAME[k]
    for s in ('Left', 'Right'):
        eb[s + 'UpLeg'].use_connect = False; eb[s + 'UpLeg'].parent = eb['Hips']
        eb[s + 'Shoulder'].use_connect = False; eb[s + 'Shoulder'].parent = eb['Spine2']
    bpy.ops.object.mode_set(mode='OBJECT')
    # T-pose: arm / forearm / hand horizontal (character faces -Y, its left is +X)
    bpy.ops.object.mode_set(mode='POSE')
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'; pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0); pb.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    for side, sx in (('Left', 1.0), ('Right', -1.0)):
        for bn, child in (('Arm', 'ForeArm'), ('ForeArm', 'Hand'), ('Hand', 'HandMiddle1')):
            pb = rig.pose.bones[side + bn]; cb = rig.pose.bones[side + child]
            d = (cb.head - pb.head).normalized()
            q = d.rotation_difference(Vector((sx, 0, 0)))
            M = pb.matrix.copy(); t = M.to_translation()
            pb.matrix = Matrix.Translation(t) @ q.to_matrix().to_4x4() @ M.to_3x3().to_4x4()
            bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode='OBJECT')
    for m in meshes:
        select_only([m])
        for md in [md for md in m.modifiers if md.type == 'ARMATURE']:
            bpy.ops.object.modifier_apply(modifier=md.name)
    select_only([rig]); bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='SELECT'); bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    for m in meshes:
        md = m.modifiers.new('Armature', 'ARMATURE'); md.object = rig
        if m.parent != rig:
            m.parent = rig
    # textures + materials
    tex = process_textures(cid, os.path.join(adir, 'Textures'), target, hair, face_mask(rig, meshes) if target else None)
    mats = []
    for m in meshes:
        for slot in m.material_slots:
            mat = slot.material
            if not mat: continue
            part = 'head' if mat.name.endswith('_head') else 'opacity' if 'opacity' in mat.name else 'body'
            mat.name = f'{cid}_{part}'
            if part == 'opacity':
                mats.append(dict(name=mat.name, kind='hair', albedo=tex.get('opacity'), normal=None, alpha=True))
            else:
                mats.append(dict(name=mat.name, kind='body' if part == 'head' else 'cloth', albedo=tex.get(part),
                                 normal=tex.get(part + '_n'), alpha=False))
    select_only([rig] + meshes, rig)
    bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, cid + '.fbx'), use_selection=True, object_types={'ARMATURE', 'MESH'},
                             apply_unit_scale=True, apply_scale_options='FBX_SCALE_ALL', axis_forward='-Z', axis_up='Y',
                             use_mesh_modifiers=False, mesh_smooth_type='FACE', add_leaf_bones=False, bake_anim=False,
                             primary_bone_axis='Y', secondary_bone_axis='X', armature_nodetype='NULL', path_mode='STRIP',
                             embed_textures=False)
    h = max((rig.matrix_world @ v.co).z for m in meshes for v in m.data.vertices)
    print('EXPORTED', cid, 'height %.2f' % h)
    return dict(id=cid, materials=mats)

DB = os.path.join(OUT, 'characters.json')
db = json.load(open(DB, encoding='utf-8')) if ONLY and os.path.exists(DB) else {'characters': []}
for cid, (avatar, target, hair) in CAST.items():
    if ONLY and cid not in ONLY: continue
    db['characters'] = [c for c in db['characters'] if c['id'] != cid]
    db['characters'].append(convert(cid, avatar, target, hair))
json.dump(db, open(DB, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
print('DONE')
