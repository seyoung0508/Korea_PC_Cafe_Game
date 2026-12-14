# Alba PC - export the Blender PC-bang map to Unity with its look intact
# usage: blender -b Tools~/blender/out/albapc_layout.blend -P Tools~/blender/export_unity.py -- <unity project root>
# Writes to Assets/AlbaPC/Map/:
#   albapc_room.fbx         the building itself (walls, floor, ceiling, counter, fixed furniture)
#   Assets/<asset>.fbx      every placed asset (seat set, chair, ...) once, one mesh per asset, one submesh per material
#   albapc_placements.json  where each asset is placed (Unity coordinates)  -> Unity instantiates prefabs
#   Textures/*.png          procedural materials (floor tiles, marble wall panels, flag pads) baked with Cycles
#   albapc_materials.json   PBR values of every material (colour, roughness, metallic, transmission, emission)
#   albapc_lights.json      every light incl. the ones inside assets: type, position, direction, size, cone, colour, power
import bpy, sys, os, json, math
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index('--') + 1:]
ROOT = argv[0]
OUT = os.path.join(ROOT, 'Assets', 'AlbaPC', 'Map')
TEX = os.path.join(OUT, 'Textures'); ADIR = os.path.join(OUT, 'Assets')
os.makedirs(TEX, exist_ok=True); os.makedirs(ADIR, exist_ok=True)
scene = bpy.context.scene
dg = bpy.context.evaluated_depsgraph_get()

C = Matrix(((-1, 0, 0), (0, 0, 1), (0, -1, 0)))           # Blender -> Unity axes (matches the FBX settings below)
def b2u(v): return list(C @ Vector(v))

# ------------------------------------------------------------------ lights (instanced ones included, via the depsgraph)
lights = []
for di in dg.object_instances:
    o = di.object
    if o.type != 'LIGHT': continue
    M = di.matrix_world; R = M.to_3x3().normalized(); L = o.data
    d = dict(name=o.name, type=L.type, pos=b2u(M.translation), fwd=b2u(R @ Vector((0, 0, -1))), up=b2u(R @ Vector((0, 1, 0))),
             color=list(L.color), energy=L.energy)
    if L.type == 'SPOT': d['spot_size'] = math.degrees(L.spot_size); d['spot_blend'] = L.spot_blend
    if L.type == 'AREA': d['shape'] = L.shape; d['size'] = [L.size, L.size_y if L.shape in ('RECTANGLE', 'ELLIPSE') else L.size]
    lights.append(d)
json.dump({'lights': lights}, open(os.path.join(OUT, 'albapc_lights.json'), 'w', encoding='utf-8'))
print('LIGHTS', len(lights))

# ------------------------------------------------------------------ remove what is not part of the game map
pl = bpy.data.collections.get('PlanLabels')
if pl:
    for o in list(pl.all_objects): bpy.data.objects.remove(o, do_unlink=True)
for o in [o for o in bpy.data.objects if o.type in ('CAMERA', 'LIGHT')]: bpy.data.objects.remove(o, do_unlink=True)

# ------------------------------------------------------------------ placements of the asset instances
placed = [o for o in scene.objects if o.instance_type == 'COLLECTION' and o.instance_collection and o.visible_get()]
# movable props inside assets (the headset hanging on each seat) become their own placements
MOVABLE = {'SeatSet': ['Headset']}
sub_place = []       # (asset name, matrix in the parent asset's space, name prefix)
for host, movs in MOVABLE.items():
    hc = bpy.data.collections.get(host)
    if not hc: continue
    for ob in list(hc.objects):
        if ob.instance_type == 'COLLECTION' and ob.instance_collection and ob.instance_collection.name in movs:
            mc = ob.instance_collection
            sub_place.append((host, mc.name, ob.matrix_world @ Matrix.Translation(-mc.instance_offset)))
            hc.objects.unlink(ob)
used_assets = sorted({o.instance_collection.name for o in placed} | {a for _, a, _ in sub_place})
pl_out = []
def add_place(name, asset, M):
    R = M.to_3x3(); s = R.to_scale(); Rn = R.normalized()
    pl_out.append(dict(name=name, asset=asset, pos=b2u(M.translation),
                       fwd=list(C @ (Rn @ Vector((0, -1, 0)))), up=list(C @ (Rn @ Vector((0, 0, 1)))), scale=s.x))
for o in placed:
    M = o.matrix_world @ Matrix.Translation(-o.instance_collection.instance_offset)
    for host, asset, Ml in sub_place:
        if o.instance_collection.name == host: add_place('%s_%s' % (asset.lower(), o.name), asset, M @ Ml)
    R = M.to_3x3(); s = R.to_scale()
    Rn = R.normalized()
    pl_out.append(dict(name=o.name, asset=o.instance_collection.name, pos=b2u(M.translation),
                       fwd=list(C @ (Rn @ Vector((0, -1, 0)))), up=list(C @ (Rn @ Vector((0, 0, 1)))), scale=s.x))
json.dump({'placements': pl_out}, open(os.path.join(OUT, 'albapc_placements.json'), 'w', encoding='utf-8'))
print('PLACEMENTS', len(pl_out), 'of', used_assets)

# ------------------------------------------------------------------ helpers
scene.render.engine = 'CYCLES'; scene.cycles.samples = 4; scene.cycles.device = 'GPU'
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'CUDA'; prefs.get_devices()
    for dv in prefs.devices: dv.use = True
except Exception: pass

def select_only(objs, active=None):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    if objs: bpy.context.view_layer.objects.active = active or objs[0]

def concretize(objs):
    """make nested collection instances real, convert text/curves to meshes; returns the resulting visible objects"""
    objs = list(objs)
    for _ in range(4):
        ins = [o for o in objs if o.instance_type == 'COLLECTION' and o.instance_collection]
        if not ins: break
        before = set(scene.objects)
        select_only(ins)
        bpy.ops.object.duplicates_make_real(use_base_parent=True, use_hierarchy=True)
        objs += [o for o in scene.objects if o not in before]
        for o in ins: o.instance_type = 'NONE'
    for o in [o for o in objs if o.type == 'LIGHT']:
        objs.remove(o); bpy.data.objects.remove(o, do_unlink=True)
    conv = [o for o in objs if o.type in ('FONT', 'CURVE')]
    if conv:
        select_only(conv); bpy.ops.object.convert(target='MESH')
    return objs

BAKE_MATS = {'FloorTile', 'WallPanelXZ', 'WallPanelYZ', 'FlagPad'}
baked = {}
def bake_object(o):
    names = [s.material.name for s in o.material_slots if s.material]
    hit = [n for n in names if n in BAKE_MATS]
    if not hit: return
    src = bpy.data.materials[hit[0]]
    tag = '%s_%s' % (src.name, o.name.replace('.', '_'))
    area = sum(p.area for p in o.data.polygons if o.material_slots[p.material_index].material is src) * max(o.scale) ** 2
    px = int(min(4096, max(256, 2 ** round(math.log2(math.sqrt(max(area, 1e-4)) * 220)))))
    select_only([o])
    uv = o.data.uv_layers.new(name='BakeUV'); o.data.uv_layers.active = uv
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    # every material on the object needs the target image node for the bake
    tmps = {}
    for s in o.material_slots:
        if s.material and s.material not in tmps.values():
            t = s.material.copy(); tmps[s.material.name] = t; s.material = t
    img_nodes = []
    for t in tmps.values():
        if not t.use_nodes: t.use_nodes = True
        n = t.node_tree.nodes.new('ShaderNodeTexImage'); u = t.node_tree.nodes.new('ShaderNodeUVMap'); u.uv_map = 'BakeUV'
        t.node_tree.links.new(u.outputs[0], n.inputs[0]); t.node_tree.nodes.active = n; img_nodes.append(n)
    res = {}
    for kind in ('albedo', 'rough'):
        img = bpy.data.images.new('%s_%s' % (tag, kind), px, px, alpha=False)
        if kind == 'rough': img.colorspace_settings.name = 'Non-Color'
        for n in img_nodes: n.image = img
        if kind == 'albedo': bpy.ops.object.bake(type='DIFFUSE', pass_filter={'COLOR'}, margin=8, uv_layer='BakeUV')
        else: bpy.ops.object.bake(type='ROUGHNESS', margin=8, uv_layer='BakeUV')
        img.filepath_raw = os.path.join(TEX, '%s_%s.png' % (tag, kind)); img.file_format = 'PNG'; img.save()
        res[kind] = '%s_%s.png' % (tag, kind)
    r = np.array(bpy.data.images['%s_rough' % tag].pixels[:]).reshape(px, px, 4)[..., 0]
    ms = np.zeros((px, px, 4), np.float32); ms[..., 3] = 1.0 - r
    msi = bpy.data.images.new('%s_ms' % tag, px, px, alpha=True); msi.colorspace_settings.name = 'Non-Color'
    msi.pixels = ms.ravel(); msi.filepath_raw = os.path.join(TEX, '%s_ms.png' % tag); msi.file_format = 'PNG'; msi.save()
    res['ms'] = '%s_ms.png' % tag
    fm = bpy.data.materials.new('Bake_' + tag)
    # restore the original materials, baked one gets the image material
    for s in o.material_slots:
        if s.material:
            orig = next(k for k, v in tmps.items() if v is s.material)
            s.material = fm if orig == src.name else bpy.data.materials[orig]
    for t in tmps.values(): bpy.data.materials.remove(t)
    # baked UV becomes the first channel (Unity UV0); keep it as 'UVMap'
    for l in [l for l in o.data.uv_layers if l.name != 'BakeUV']: o.data.uv_layers.remove(l)
    o.data.uv_layers['BakeUV'].name = 'UVMap'
    baked[fm.name] = res
    print('BAKED', tag, px)

def screen_uv(o):
    """monitor screens get a clean 0..1 UV on their front face (viewer looks along +X) so Unity can show a game image"""
    idx = [i for i, sl in enumerate(o.material_slots) if sl.material and sl.material.name == 'Screen']
    if not idx: return
    if not o.data.uv_layers: o.data.uv_layers.new(name='UVMap')
    me = o.data; mw = o.matrix_world; uvl = me.uv_layers[0]
    faces = [p for p in me.polygons if p.material_index in idx]
    pts = [mw @ me.vertices[v].co for p in faces for v in p.vertices]
    ys = [p.y for p in pts]; zs = [p.z for p in pts]
    y0, y1, z0, z1 = min(ys), max(ys), min(zs), max(zs)
    nm = mw.to_3x3().inverted().transposed()
    for p in faces:
        front = (nm @ p.normal).normalized().x < -0.5
        for li in p.loop_indices:
            w = mw @ me.vertices[me.loops[li].vertex_index].co
            uvl.data[li].uv = ((y1 - w.y) / max(y1 - y0, 1e-6), (w.z - z0) / max(z1 - z0, 1e-6)) if front else (0.02, 0.02)

def export_fbx(objs, path):
    select_only([o for o in objs if o.type in ('MESH', 'EMPTY')])
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={'MESH', 'EMPTY'},
                             apply_unit_scale=True, apply_scale_options='FBX_SCALE_ALL', axis_forward='-Z', axis_up='Y',
                             bake_space_transform=True, use_mesh_modifiers=True, mesh_smooth_type='FACE',
                             path_mode='STRIP', embed_textures=False, add_leaf_bones=False)

used_mats = set()

# ------------------------------------------------------------------ assets: each exported once at the origin, joined to one mesh
tmpcol = bpy.data.collections.new('EXPORT_TMP'); scene.collection.children.link(tmpcol)
for name in used_assets:
    col = bpy.data.collections[name]
    e = bpy.data.objects.new('tmp_' + name, None); tmpcol.objects.link(e)
    e.instance_type = 'COLLECTION'; e.instance_collection = col
    e.location = col.instance_offset            # cancels the offset -> asset origin at world origin
    objs = concretize([e])
    parts = [o for o in objs if o.type == 'MESH']
    for o in parts:
        if o.data.users > 1: o.data = o.data.copy()
    # apply modifiers (arrays, solidify, bevels...) - join would drop them otherwise
    select_only(parts); bpy.ops.object.convert(target='MESH')
    for o in parts: bake_object(o)
    for o in parts: screen_uv(o)
    for o in parts:
        if o.data.uv_layers and o.data.uv_layers[0].name != 'UVMap': o.data.uv_layers[0].name = 'UVMap'
    if len(parts) > 1:
        with bpy.context.temp_override(active_object=parts[0], selected_editable_objects=parts, selected_objects=parts):
            bpy.ops.object.join()
    mesh = parts[0]
    # bake parent transforms into the mesh so it sits exactly at the asset origin
    mesh.parent = None
    mesh.matrix_world = Matrix.Translation(-col.instance_offset) @ mesh.matrix_world
    select_only([mesh]); bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    mesh.name = name; mesh.data.name = name
    used_mats |= {s.material for s in mesh.material_slots if s.material}
    export_fbx([mesh], os.path.join(ADIR, name + '.fbx'))
    print('ASSET', name, len(mesh.data.polygons), 'faces')
    for o in [o for o in tmpcol.all_objects]: bpy.data.objects.remove(o, do_unlink=True)

# ------------------------------------------------------------------ the room (everything that is not a placed asset)
for o in placed: bpy.data.objects.remove(o, do_unlink=True)
room = [o for o in scene.objects if o.visible_get() and o.type in ('MESH', 'FONT', 'CURVE', 'EMPTY')]
room = concretize(room)
room = [o for o in room if o.name in scene.objects and o.visible_get()]
for o in [o for o in room if o.type == 'MESH']:
    if o.data.users > 1: o.data = o.data.copy()
    bake_object(o)
    if o.data.uv_layers and o.data.uv_layers[0].name != 'UVMap': o.data.uv_layers[0].name = 'UVMap'
    used_mats |= {s.material for s in o.material_slots if s.material}
export_fbx(room, os.path.join(OUT, 'albapc_room.fbx'))
print('ROOM', sum(1 for o in room if o.type == 'MESH'), 'meshes')

# ------------------------------------------------------------------ material table
PAL = [(0.55, 0.08, 1.0), (0.05, 0.65, 1.0), (1.0, 0.08, 0.55), (1.0, 1.0, 1.0), (1.0, 0.55, 0.08), (0.1, 1.0, 0.45)]
def mat_entry(m):
    e = dict(name=m.name, color=[0.5, 0.5, 0.5], rough=0.5, metal=0.0, trans=0.0, emit=[0, 0, 0], estr=0.0, alpha=1.0)
    if m.name == 'Screen':
        e.update(color=[0.004, 0.004, 0.005], rough=0.06, screen=True); return [e]
    b = m.node_tree.nodes.get('Principled BSDF') if m.use_nodes else None
    if b is None: return [e]
    g = lambda k: b.inputs[k].default_value
    e.update(color=list(g('Base Color'))[:3], rough=g('Roughness'), metal=g('Metallic'), trans=g('Transmission Weight'),
             alpha=g('Alpha'), emit=list(g('Emission Color'))[:3], estr=g('Emission Strength'))
    if m.name in baked: e['tex'] = baked[m.name]
    out = [e]
    if m.name in ('RGB', 'RGBSoft'):         # per-seat colour variants (Object Info random in Blender)
        for k, c in enumerate(PAL):
            v = dict(e); v['name'] = '%s_%d' % (m.name, k); v['emit'] = list(c); out.append(v)
        e['emit'] = list(PAL[0])
    return out
json.dump({'materials': [x for m in used_mats for x in mat_entry(m)]},
          open(os.path.join(OUT, 'albapc_materials.json'), 'w', encoding='utf-8'), indent=1)
print('DONE', len(lights), 'lights', len(used_mats), 'materials', len(baked), 'baked')
