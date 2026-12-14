# Alba PC - strand hair (Blender hair curves + Essentials hair nodes), styles after the user's reference photos
# usage: blender -b -P hair_lab.py -- <out_prefix> <preview|final> style[:color] style[:color] ...
# For each style: a 22-year-old head (male or female per style), the scalp is cut out and split into islands
# at the parting / bang line, a few hundred guide curves are grown procedurally over the head, and
# Interpolate / Clump / Noise / Curl / Profile nodes make tens of thousands of strands (Principled Hair BSDF).
import bpy, bmesh, math, sys, os, random
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from bl_ext.user_default.mpfb.services.humanservice import HumanService

argv = sys.argv[sys.argv.index('--') + 1:]
OUT, MODE, REQ = argv[0], argv[1], argv[2:]
PREV = MODE == 'preview'
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
ASSETS = r'C:/Program Files/Blender Foundation/Blender 5.3/5.3/datafiles/assets/nodes/procedural_hair_node_assets.blend'
NG = ['Trim Hair Curves', 'Attach Hair Curves to Surface', 'Interpolate Hair Curves', 'Clump Hair Curves', 'Curl Hair Curves',
      'Hair Curves Noise', 'Frizz Hair Curves', 'Set Hair Curve Profile', 'Smooth Hair Curves']
with bpy.data.libraries.load(ASSETS, link=False) as (src, dst):
    dst.node_groups = list(NG)

UP = Vector((0, 0, 1)); DOWN = Vector((0, 0, -1)); R = Vector((1, 0, 0))

def smooth01(x): x = max(0.0, min(1.0, x)); return x * x * (3 - 2 * x)
def interp(x, pts):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1: return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]
def tangent(v, n):
    t = v - n * v.dot(n)
    return t.normalized() if t.length > 1e-7 else v.normalized()

# ------------------------------------------------------------------ human
def make_human(sex, years, x):
    info = HumanService._create_default_human_info_dict()
    ph = info['phenotype']
    ph['gender'] = 1.0 if sex == 'm' else 0.0
    ph['age'] = 0.1875 + 0.3125 * (years - 11) / 14 if years <= 25 else 0.5 + 0.5 * (years - 25) / 65
    ph['race'] = {'asian': 0.9, 'caucasian': 0.1, 'african': 0.0}
    ph['weight'] = 0.42; ph['muscle'] = 0.5; ph['height'] = 0.5; ph['cupsize'] = 0.45; ph['proportions'] = 0.6
    info['eyes'] = 'high-poly.mhclo'; info['eyes_material_type'] = 'MAKESKIN'
    info['eyebrows'] = 'eyebrow001.mhclo' if sex == 'm' else 'eyebrow006.mhclo'
    info['eyelashes'] = 'eyelashes01.mhclo' if sex == 'm' else 'eyelashes02.mhclo'
    info['clothes'] = ['alba_tee_white.mhclo'] if sex == 'm' else ['alba_tee_black.mhclo']
    info['skin_mhmat'] = 'young_asian_%s.mhmat' % ('male' if sex == 'm' else 'female')
    info['skin_material_type'] = 'ENHANCED_SSS'
    info['rig'] = ''
    st = HumanService.get_default_deserialization_settings(); st['subdiv_levels'] = 0
    before = set(bpy.data.objects)
    bm = HumanService.deserialize_from_dict(info, st)
    for o in bpy.data.objects:
        if o not in before and o.parent is None: o.location.x += x
    bpy.context.view_layer.update()
    return bm

class Head:
    """landmarks + collision for one human head (world space)"""
    def __init__(self, base):
        masks = [m for m in base.modifiers if m.type == 'MASK']
        for m in masks: m.show_viewport = False
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(base.evaluated_get(dg))
        for m in masks: m.show_viewport = True
        me.transform(base.matrix_world)
        self.me = me
        self.CO = np.array([v.co[:] for v in me.vertices]); self.NO = np.array([v.normal[:] for v in me.vertices])
        NV = len(self.CO)
        def gv(name):
            gi = base.vertex_groups[name].index
            return np.array([v.index for v in base.data.vertices if any(g.group == gi for g in v.groups)])
        self.gv = gv
        body = np.zeros(NV, bool); body[gv('body')] = True; self.body = body
        self.bvh = BVHTree.FromPolygons([tuple(c) for c in self.CO], [tuple(f.vertices) for f in me.polygons if all(body[v] for v in f.vertices)])
        jc = lambda n: self.CO[gv('joint-' + n)].mean(axis=0)
        self.NZ = jc('neck')[2]; self.SHZ = jc('l-shoulder')[2]
        el = self.CO[gv('helper-l-eye')].mean(axis=0); er = self.CO[gv('helper-r-eye')].mean(axis=0)
        self.ZE = (el[2] + er[2]) / 2; self.XC = (el[0] + er[0]) / 2
        hv = np.array([i for i in np.nonzero(body)[0] if self.CO[i][2] > self.ZE - 0.01])
        P = self.CO[hv]
        self.ZTOP = P[:, 2].max()
        ymin, ymax = P[:, 1].min(), P[:, 1].max()
        self.FS = 1.0 if (el[1] + er[1]) / 2 > (ymin + ymax) / 2 else -1.0
        self.F = Vector((0, self.FS, 0))
        self.HC = Vector((self.XC, (ymin + ymax) / 2, self.ZE + 0.012))
        self.HW = (P[:, 0].max() - P[:, 0].min()) / 2       # skull half width
        self.HD = (ymax - ymin) / 2
        fr = self.CO[[i for i in np.nonzero(body)[0] if abs(self.CO[i][0] - self.XC) < 0.012 and (self.CO[i][1] - self.HC.y) * self.FS > 0.03 and self.NZ < self.CO[i][2] < self.ZE]]
        self.ZCHIN = fr[:, 2].min()
        self.S = (self.ZTOP - self.ZCHIN) / 0.215                 # head scale vs. adult reference
        self.CROWN = self.HC + (-self.F) * 0.045 * self.S + UP * 0.085 * self.S
        # smooth collider for the upper head: convex hull (ears filled in, face below the brows left out)
        self.ZH = self.ZE - 0.065 * self.S
        sel = [i for i in np.nonzero(body)[0] if self.CO[i][2] > self.ZH - 0.01
               and not ((self.CO[i][1] - self.HC.y) * self.FS > 0.045 * self.S and self.CO[i][2] < self.ZE + 0.012 * self.S)]
        hb = bmesh.new()
        for i in sel: hb.verts.new(self.CO[i])
        res = bmesh.ops.convex_hull(hb, input=hb.verts)
        bmesh.ops.delete(hb, geom=[g for g in res['geom_interior'] if isinstance(g, bmesh.types.BMVert)], context='VERTS')
        hb.verts.ensure_lookup_table()
        self.hull = BVHTree.FromBMesh(hb); hb.free()
    def az(self, p):
        d = Vector(p) - self.HC
        return math.atan2(d.x, d.dot(self.F))
    def hairline(self, a, front_drop=0.0):
        ZE, NZ, S = self.ZE, self.NZ, self.S
        return interp(abs(a), [(0, ZE + 0.06 * S - front_drop), (0.55, ZE + 0.055 * S - front_drop), (0.95, ZE + 0.035 * S),
                               (1.3, ZE + 0.028 * S), (1.7, ZE + 0.025 * S), (2.05, ZE - 0.035 * S),
                               (2.5, NZ + 0.05 * S), (math.pi, NZ + 0.035 * S)])
    def nearest(self, q):
        if q.z > self.ZH:
            r = self.hull.find_nearest(q)
            if r[0] is not None: return r
        return self.bvh.find_nearest(q)
    def ray(self, p, d, dist):
        r = self.hull.ray_cast(p, d, dist) if p.z > self.ZH else (None,) * 4
        return r if r[0] is not None else self.bvh.ray_cast(p, d, dist)

# ------------------------------------------------------------------ styles (after the reference photos)
# tip(h, az) -> target tip height of hair rooted at azimuth az (None = use length L)
# L(h, az, z) -> max length; bangs: None|full|seethrough|curtain|swept; flow: crown|part
def T(*pts):
    return lambda h, az: interp(abs(az), [(a, v(h)) for a, v in pts])
def E(dz):                     # height relative to the eyes, scaled by head size
    return lambda h: h.ZE + dz * h.S
# reference heights (adult): ear top +0.01, ear lobe -0.045, nape hairline -0.085, chin -0.11, neck base -0.14, shoulders -0.23
STYLES = {
    # ref 5: mash / mushroom - heavy brow-length fringe, ears half covered, short rounded nape
    'mash': dict(sex='m', flow='crown', bangs='full', bang_tip=E(0.016),
                 tip=T((0, E(0.0)), (1.2, E(-0.02)), (2.1, E(-0.045)), (math.pi, E(-0.08))),
                 vol=0.007, curl_in=0.8, clump=0.3, hug_z=E(-0.3), tip_rand=0.014, color='black'),
    # ref 4: wolf mash - eye-length see-through fringe, ears covered, nape just past the hairline
    'wolf_mash': dict(sex='m', flow='crown', bangs='seethrough', bang_tip=E(0.01), bang_density=0.38, bang_split=0.025,
                      tip=T((0, E(0.0)), (1.2, E(-0.035)), (2.0, E(-0.05)), (2.6, E(-0.1)), (math.pi, E(-0.125))),
                      vol=0.008, curl_in=0.3, clump=0.4, hug_z=E(-0.06), tip_rand=0.02, color='black'),
    # ref 1: soft mullet / shaggy - fringe to the eyes, sides to the jaw, nape on the collar
    'soft_mullet': dict(sex='m', flow='crown', bangs='seethrough', bang_tip=E(0.02), bang_round=0.02, bang_density=0.32, bang_split=0.02,
                        tip=T((0, E(0.01)), (1.2, E(-0.025)), (1.9, E(-0.05)), (2.5, E(-0.13)), (math.pi, E(-0.17))),
                        vol=0.01, curl_in=0.3, clump=0.35, gwave=(0.003, 0.07), hug_z=E(-0.05), tip_rand=0.025, color='darkbrown'),
    # ref 3: volume garma (side-part) perm - fringe swept to one side opening the forehead
    'garma': dict(sex='m', flow='part', part=0.03, bangs='swept', bang_tip=E(0.022),
                  tip=T((0, E(0.02)), (1.2, E(-0.01)), (2.1, E(-0.035)), (math.pi, E(-0.075))),
                  vol=0.013, curl_in=0.9, clump=0.3, gwave=(0.004, 0.06), hug_z=E(-0.3), tip_rand=0.012, color='black'),
    # ref 9: short textured crop - short fringe, tight sides and back
    'crop': dict(sex='m', flow='crown', bangs='full', bang_tip=E(0.055), bang_round=0.0,
                 L=lambda h, az, z: interp(abs(az), [(0, 0.04), (1.2, 0.016), (math.pi, 0.012)]) * h.S,
                 vol=0.006, curl_in=0.0, clump=0.04, grav=0.6, hug_z=E(-0.3), noise=0.3, color='black'),
    # ref 2: long wavy layers, wispy see-through bangs to the cheekbones
    'long_wave': dict(sex='f', flow='part', part=0.0, bangs='seethrough', bang_tip=E(0.012), bang_density=0.35,
                      tip=T((0, E(-0.12)), (0.9, E(-0.25)), (math.pi, E(-0.42))),
                      vol=0.012, curl_in=0.2, clump=0.3, gwave=(0.007, 0.085), color='choco'),
    # ref 6: C-curl bob - see-through bangs, ends turned under at the jaw
    'ccurl_bob': dict(sex='f', flow='part', part=0.0, bangs='seethrough', bang_tip=E(0.012), bang_density=0.35,
                      tip=T((0, E(-0.11)), (1.2, E(-0.13)), (math.pi, E(-0.15))),
                      vol=0.014, curl_in=1.6, clump=0.3, color='black'),
    # ref 7: short cut with heavy full bangs
    'pixie_bangs': dict(sex='f', flow='crown', bangs='full', bang_tip=E(0.016),
                        tip=T((0, E(0.0)), (1.2, E(-0.045)), (2.1, E(-0.06)), (math.pi, E(-0.09))),
                        vol=0.012, curl_in=0.7, clump=0.3, hug_z=E(-0.3), tip_rand=0.014, color='black'),
    # ref 8: hime cut - long straight, blunt full bangs, chin-length side locks
    'hime': dict(sex='f', flow='part', part=0.0, bangs='full', bang_tip=E(0.012),
                 tip=T((0, E(-0.11)), (0.95, E(-0.125)), (1.25, E(-0.34)), (math.pi, E(-0.4))),
                 vol=0.01, curl_in=0.1, clump=0.25, color='lightbrown'),
    # ref 10: wolf cut / hush - curtain bangs, layered flicked ends at the shoulders
    'wolf_cut': dict(sex='f', flow='crown', bangs='curtain', bang_tip=E(-0.03),
                     tip=T((0, E(-0.11)), (1.0, E(-0.16)), (2.0, E(-0.24)), (math.pi, E(-0.27))),
                     vol=0.016, curl_in=0.3, clump=0.45, color='black'),
}
COLORS = {'black': (0.97, 0.15), 'darkbrown': (0.9, 0.25), 'choco': (0.78, 0.4), 'lightbrown': (0.55, 0.5),
          'ash': (0.7, 0.1), 'grey': (0.35, 0.0)}      # melanin, redness

# ------------------------------------------------------------------ scalp with parting islands
def classify(h, st, p):
    rel = p - h.HC
    a = h.az(p)
    top_front = (p - h.CROWN).dot(h.F) > 0 and abs(p.x - h.XC) < 0.055 * h.S and p.z > h.ZE + 0.04 * h.S
    if st.get('bangs') and ((abs(a) < 0.95 and rel.dot(h.F) > -0.004 * h.S) or top_front):
        if st['bangs'] == 'curtain': return 'bangL' if p.x < h.XC else 'bangR'
        return 'bang'
    if rel.dot(h.F) > (-0.05 if st['flow'] == 'part' else 0.01) * h.S:
        return 'L' if p.x < h.XC + st.get('part', 0) * h.S else 'R'
    return 'main'

def make_scalp(h, st, name):
    CO = h.CO
    hl = np.array([h.body[i] and CO[i][2] > h.NZ and CO[i][2] > h.hairline(h.az(CO[i])) for i in range(len(CO))])
    faces = [f for f in h.me.polygons if all(hl[v] for v in f.vertices)]
    used = sorted({v for f in faces for v in f.vertices}); remap = {v: i for i, v in enumerate(used)}
    bm = bmesh.new()
    bv = [bm.verts.new(CO[v]) for v in used]
    uvl = bm.loops.layers.uv.new('UVMap'); src_uv = h.me.uv_layers.active.data
    cls = bm.faces.layers.int.new('cls')
    names = {}
    for f in faces:
        nf = bm.faces.new([bv[remap[v]] for v in f.vertices])
        for l, li in zip(nf.loops, f.loop_indices): l[uvl].uv = src_uv[li].uv
        c = classify(h, st, Vector(f.center))
        nf[cls] = names.setdefault(c, len(names))
    # split along island borders so 'Part by Mesh Islands' keeps partings clean
    bm.edges.ensure_lookup_table()
    border = [e for e in bm.edges if len(e.link_faces) == 2 and e.link_faces[0][cls] != e.link_faces[1][cls]]
    bmesh.ops.split_edges(bm, edges=border)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); scene.collection.objects.link(ob)
    scalp_mat = bpy.data.materials.new('scalp_' + name); scalp_mat.use_nodes = True
    bsdf = scalp_mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (0.05, 0.035, 0.03, 1); bsdf.inputs['Roughness'].default_value = 0.8
    me.materials.append(scalp_mat)
    for v in me.vertices: v.co += v.normal * 0.0006
    # per-face island label -> per-vertex attribute (density mask for see-through bangs)
    dm = me.attributes.new('dmask', 'FLOAT', 'POINT')
    lab = {v: k for k, v in names.items()}
    vals = np.ones(len(me.vertices))
    for f in me.polygons:
        c = lab[me.attributes['cls'].data[f.index].value]
        if c.startswith('bang') and st['bangs'] == 'seethrough':
            for v in f.vertices: vals[v] = st.get('bang_density', 0.3)
    dm.data.foreach_set('value', vals)
    return ob, lab

# ------------------------------------------------------------------ guide growth
def root_dir(h, st, p, n, island):
    S = h.S
    if island.startswith('bang'):
        b = st['bangs']
        if b in ('full', 'seethrough'):
            return tangent(h.F * 1.0 + DOWN * 0.9 + R * (p.x - h.XC) * 4.0, n)
        if b == 'curtain':
            sx = -1 if island == 'bangL' else 1
            return tangent(h.F * 0.5 + DOWN * 0.5 + R * sx * 1.6, n)
        if b == 'swept':
            heavy = -1 if st.get('part', 0) > 0 else 1
            return tangent(R * heavy * 1.0 + h.F * 0.55 + DOWN * 0.25, n)
    if island in ('L', 'R'):
        sx = -1 if island == 'L' else 1
        return tangent(R * sx * 0.55 + DOWN * 1.0 + (-h.F) * (0.3 if st['flow'] == 'part' else 0.2), n)
    d = p - h.CROWN
    if d.dot(h.F) > 0 and st.get('bangs') is None:
        d = R * (1 if p.x >= h.XC else -1) + DOWN * 0.4
    return tangent(d, n)

def face_half(h, z):
    """half width of the region in front of the face that hair (other than bangs) must stay out of"""
    top = h.hairline(0.0); zc = (top + h.ZCHIN) / 2; hz = (top - h.ZCHIN) / 2 + 0.015 * h.S
    u = (z - zc) / hz
    if u >= 1: return 0.0
    if u > 0: return 0.08 * h.S * math.sqrt(1 - u * u)
    return 0.08 * h.S - 0.012 * h.S * min(1.0, -u)

def grow_guide(h, st, p0, n, island, rng):
    S = h.S
    is_bang = island.startswith('bang')
    a0 = h.az(p0)
    vol = st['vol'] * S * rng.uniform(0.9, 1.1)
    if island in ('L', 'R') or abs(a0) > 0.9: vol *= 0.55          # sides and back lie close to the head
    step = 0.006 * S
    grav = st.get('grav', 1.0)
    if is_bang:
        xs = (p0.x - h.XC) / (0.07 * S)
        tip = st['bang_tip'](h) + rng.uniform(-0.0025, 0.0025) * S - st.get('bang_round', 0.008) * S * xs * xs
        if st['bangs'] == 'seethrough': tip += min(st.get('bang_split', 0.008), 0.01) * S * math.exp(-(xs / 0.3) ** 2)     # slight M split in the middle
        L = (p0.z - tip) * 1.7 + 0.02 * S; vol = 0.004 * S
    elif st.get('tip'):
        tip = st['tip'](h, a0) + rng.uniform(-1, 1) * min(st.get('tip_rand', 0.01), 0.008) * S; L = 0.6
    else:
        tip = None; L = st['L'](h, a0, p0.z) * rng.uniform(0.9, 1.1)
    d = root_dir(h, st, p0, n, island)
    p = p0.copy(); pts = [p.copy()]; length = 0.0
    while length < L and len(pts) < 160:
        if tip is not None and p.z < tip: break
        g = grav * smooth01(length / (0.03 * S))
        d = (d + DOWN * g * 0.25).normalized()
        # ends: C-curl (inward) or flick (outward), never towards the face
        remaining = (L - length) if tip is None else (p.z - tip)
        if st.get('curl_in') and remaining < 0.05 * S and abs(h.az(p)) > 1.0:
            rad = Vector((p.x - h.HC.x, p.y - h.HC.y, 0))
            if rad.length > 1e-6: d = (d - rad.normalized() * st['curl_in'] * 0.12).normalized()
        q = p + d * step
        want = vol * smooth01(length / (0.02 * S) + 0.15)
        if p.z < h.NZ + 0.01 * S: want += 0.012 * S * smooth01((h.NZ + 0.01 * S - p.z) / (0.03 * S))   # clear the clothes
        rl, rn, _, _ = h.ray(p, d, step + want)
        if rl is not None:
            q = rl + rn * want
        hit, nrm, _, _ = h.nearest(q)
        if hit is not None:
            s = (q - hit).dot(nrm)
            hug = (q.z > min(st['hug_z'](h) if st.get('hug_z') else 9, h.ZE - 0.05 * S) or is_bang or tip is None)
            slack = (0.0015 + 0.005 * smooth01((length - 0.03 * S) / (0.06 * S))) * S
            if s < want or (hug and s > want + slack):
                q = hit + nrm * (want if s < want else want + slack)
        rel = q - h.HC
        if is_bang and st['bangs'] == 'curtain' and rel.dot(h.F) > 0.0 and q.z < h.ZE + 0.03 * S:
            half = 0.062 * S
            if abs(q.x - h.XC) < half:
                q = Vector((h.XC + (1 if island == 'bangR' else -1) * half, q.y, q.z))
        if not is_bang and q.z < h.NZ + 0.02 * S:
            W = 0.105 * S
            if abs(q.x - h.XC) > W:
                side = 1 if rel.dot(h.F) > 0.0 else -1
                q = Vector((h.XC + math.copysign(W, q.x - h.XC), q.y + side * 0.25 * (abs(q.x - h.XC) - W), q.z))
        if not is_bang and rel.dot(h.F) > 0.0:
            half = face_half(h, q.z)
            if abs(q.x - h.XC) < half:
                sx = 1.0 if (q.x - h.XC if abs(q.x - h.XC) > 1e-4 else p0.x - h.XC) >= 0 else -1.0
                q = Vector((h.XC + sx * half, q.y, q.z))
        if (q - p).length < 1e-5: break
        d = (q - p).normalized()
        length += (q - p).length
        pts.append(q.copy()); p = q
    return pts

def resample(pts, k=18):
    if len(pts) < 2: return None
    seg = [0.0]
    for i in range(1, len(pts)): seg.append(seg[-1] + (pts[i] - pts[i - 1]).length)
    tot = seg[-1]
    if tot < 0.004: return None
    out = []
    j = 0
    for i in range(k):
        t = tot * i / (k - 1)
        while j < len(seg) - 2 and seg[j + 1] < t: j += 1
        f = (t - seg[j]) / max(seg[j + 1] - seg[j], 1e-9)
        out.append(pts[j].lerp(pts[j + 1], min(1.0, f)))
    return out

def wave_guide(h, st, pts, rng):
    A, lam = st['gwave']
    A *= h.S; lam *= h.S
    ph = rng.uniform(0, 2 * math.pi)
    out = [pts[0]]; s_ = 0.0
    for i in range(1, len(pts)):
        s_ += (pts[i] - pts[i - 1]).length
        d = (pts[i] - pts[i - 1]).normalized()
        hit, nrm, _, _ = h.nearest(pts[i])
        out_dir = (pts[i] - hit).normalized() if hit is not None and (pts[i] - hit).length > 1e-6 else nrm
        side = d.cross(out_dir)
        side = side.normalized() if side.length > 1e-6 else Vector((1, 0, 0))
        amp = A * smooth01((s_ - 0.03 * h.S) / (0.04 * h.S))
        out.append(pts[i] + side * amp * math.sin(2 * math.pi * s_ / lam + ph))
    return out

def make_guides(h, st, scalp, lab, name, seed):
    rng = np.random.default_rng(seed)
    me = scalp.data
    me.calc_loop_triangles()
    tris = list(me.loop_triangles)
    areas = np.array([t.area for t in tris]); cum = np.cumsum(areas) / areas.sum()
    cls = me.attributes['cls'].data
    target = int(areas.sum() / (0.0085 * h.S) ** 2)            # ~ one guide per 8.5 mm square
    roots = []
    for _ in range(target * 3):
        if len(roots) >= target: break
        t = tris[int(np.searchsorted(cum, rng.random()))]
        a, b = rng.random(), rng.random()
        if a + b > 1: a, b = 1 - a, 1 - b
        vs = [me.vertices[v].co for v in t.vertices]
        p = vs[0] + (vs[1] - vs[0]) * a + (vs[2] - vs[0]) * b
        if any((p - r[0]).length < 0.0055 * h.S for r in roots): continue
        roots.append((p, Vector(t.normal), lab[cls[t.polygon_index].value]))
    curves = []
    for p, n, isl in roots:
        raw = grow_guide(h, st, p, n, isl, rng)
        if st.get('gwave') and len(raw) > 4: raw = wave_guide(h, st, raw, rng)
        pts = resample(raw)
        if pts: curves.append(pts)
    cd = bpy.data.hair_curves.new(name)
    K = len(curves[0])
    cd.add_curves([K] * len(curves))
    flat = [c for pts in curves for v in pts for c in v]
    cd.position_data.foreach_set('vector', flat)
    ob = bpy.data.objects.new(name, cd); scene.collection.objects.link(ob)
    cd.surface = scalp; cd.surface_uv_map = 'UVMap'
    print(name, 'guides', len(curves))
    return ob

# ------------------------------------------------------------------ strand generation node tree
def hair_tree(name, scalp, st, h, mat):
    t = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    t.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    t.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    N = t.nodes; Lk = t.links
    gi = N.new('NodeGroupInput'); go = N.new('NodeGroupOutput')
    def grp(nm):
        n = N.new('GeometryNodeGroup'); n.node_tree = bpy.data.node_groups[nm]; return n
    uv = N.new('GeometryNodeInputNamedAttribute'); uv.data_type = 'FLOAT_VECTOR'; uv.inputs['Name'].default_value = 'UVMap'
    att = grp('Attach Hair Curves to Surface')
    att.inputs['Surface Object'].default_value = scalp
    Lk.new(gi.outputs[0], att.inputs['Geometry']); Lk.new(uv.outputs['Attribute'], att.inputs['Surface UV Map'])
    itp = grp('Interpolate Hair Curves')
    itp.inputs['Resting Surface'].default_value = False
    itp.inputs['Part by Mesh Islands'].default_value = True
    itp.inputs['Interpolation Guides'].default_value = 4
    itp.inputs['Distribution Method'].default_value = 'Poisson Disk'
    dens = 2.0e6 if not PREV else 1.0e6
    itp.inputs['Density'].default_value = dens / (h.S * h.S)
    dm = N.new('GeometryNodeInputNamedAttribute'); dm.data_type = 'FLOAT'; dm.inputs['Name'].default_value = 'dmask'
    Lk.new(dm.outputs['Attribute'], itp.inputs['Density Mask'])
    Lk.new(att.outputs['Geometry'], itp.inputs['Geometry'])
    last = itp.outputs['Geometry']
    cl = grp('Clump Hair Curves')
    cl.inputs['Factor'].default_value = st.get('clump', 0.6); cl.inputs['Shape'].default_value = 0.4
    cl.inputs['Tip Spread'].default_value = 0.0008; cl.inputs['Existing Guide Map'].default_value = False
    cl.inputs['Guide Distance'].default_value = 0.012 * h.S; cl.inputs['Preserve Length'].default_value = True
    Lk.new(last, cl.inputs['Geometry']); last = cl.outputs['Geometry']
    if False:
        cu = grp('Curl Hair Curves')
        cu.inputs['Radius'].default_value = st['wave'] * h.S; cu.inputs['Frequency'].default_value = st.get('wave_freq', 2.5)
        cu.inputs['Curl Start'].default_value = 0.3; cu.inputs['Subdivision'].default_value = 2
        cu.inputs['Existing Guide Map'].default_value = False; cu.inputs['Guide Distance'].default_value = 0.02 * h.S
        Lk.new(last, cu.inputs['Geometry']); last = cu.outputs['Geometry']
    nz = grp('Hair Curves Noise')
    nz.inputs['Factor'].default_value = 1.0; nz.inputs['Distance'].default_value = 0.00025 * h.S * st.get('noise', 1.0)
    nz.inputs['Scale'].default_value = 12.0; nz.inputs['Preserve Length'].default_value = True
    Lk.new(last, nz.inputs['Geometry']); last = nz.outputs['Geometry']
    fz = grp('Frizz Hair Curves')
    fz.inputs['Factor'].default_value = 0.006 * st.get('noise', 1.0); fz.inputs['Distance'].default_value = 0.0015 * h.S
    Lk.new(last, fz.inputs['Geometry']); last = fz.outputs['Geometry']
    pr = grp('Set Hair Curve Profile')
    pr.inputs['Radius'].default_value = 0.00009 if not PREV else 0.00013
    pr.inputs['Shape'].default_value = -0.35
    Lk.new(last, pr.inputs['Geometry']); last = pr.outputs['Geometry']
    sm = N.new('GeometryNodeSetMaterial'); sm.inputs['Material'].default_value = mat
    Lk.new(last, sm.inputs['Geometry']); Lk.new(sm.outputs['Geometry'], go.inputs[0])
    return t

def hair_mat(color):
    mel, red = COLORS[color]
    m = bpy.data.materials.new('hair_' + color); m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    hb = nt.nodes.new('ShaderNodeBsdfHairPrincipled')
    hb.parametrization = 'MELANIN'
    hb.inputs['Melanin'].default_value = mel
    hb.inputs['Melanin Redness'].default_value = red
    hb.inputs['Roughness'].default_value = 0.4
    hb.inputs['Radial Roughness'].default_value = 0.4
    hb.inputs['Coat'].default_value = 0.0
    if 'Random Roughness' in hb.inputs: hb.inputs['Random Roughness'].default_value = 0.25
    if 'Random Color' in hb.inputs: hb.inputs['Random Color'].default_value = 0.08
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(hb.outputs[0], out.inputs['Surface'])
    return m

# ------------------------------------------------------------------ build
SP = 0.55
heads = []
for i, req in enumerate(REQ):
    style, _, color = req.partition(':')
    st = STYLES[style]
    color = color or st['color']
    x = i * SP
    base = make_human(st['sex'], 22, x)
    h = Head(base)
    scalp, lab = make_scalp(h, st, 'scalp_' + style)
    guides = make_guides(h, st, scalp, lab, 'hair_' + style, i + 7)
    mod = guides.modifiers.new('hair', 'NODES')
    mod.node_group = hair_tree('ht_' + style, scalp, st, h, hair_mat(color))
    heads.append((style, x, h))
    print('BUILT', style, color)

bpy.context.view_layer.update()
for style, x, h in heads:
    ob = bpy.data.objects['hair_' + style]
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    print('STRANDS', style, len(ev.data.curves) if hasattr(ev.data, 'curves') else '?')

# ------------------------------------------------------------------ studio + 3 views
def look_rot(src, dst): return (Vector(dst) - Vector(src)).to_track_quat('-Z', 'Y').to_euler()
h0 = heads[0][2]
F = h0.F
world = bpy.data.worlds.new('W'); scene.world = world; world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.6, 0.62, 0.65, 1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.35
def area(nm, loc, tgt, e, s_):
    ld = bpy.data.lights.new(nm, 'AREA'); ld.energy = e; ld.size = s_
    ob = bpy.data.objects.new(nm, ld); scene.collection.objects.link(ob); ob.location = loc; ob.rotation_euler = look_rot(loc, tgt)
    return ob
scene.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'CUDA'; prefs.get_devices()
for d in prefs.devices: d.use = d.type == 'CUDA'
scene.cycles.device = 'GPU'
scene.cycles.samples = 48 if PREV else 256; scene.cycles.use_denoising = True
scene.cycles.denoising_prefilter = 'ACCURATE'
scene.view_settings.view_transform = 'AgX'
cd = bpy.data.cameras.new('cam'); cd.type = 'ORTHO'; cd.ortho_scale = 0.46
cam = bpy.data.objects.new('cam', cd); scene.collection.objects.link(cam); scene.camera = cam
CW = 300 if PREV else 600
scene.render.resolution_x = CW; scene.render.resolution_y = int(CW * 1.1)
cd.sensor_fit = 'VERTICAL'; cd.ortho_scale = 0.4
views = [('front', 0.0), ('side', math.radians(80)), ('back', math.radians(180))]
roots_of = {}
for style, x, h in heads:
    roots_of[style] = [o for o in bpy.data.objects if o.type not in ('CAMERA', 'LIGHT') and not o.name.startswith(('scalp_', 'hair_')) and abs(o.matrix_world.translation.x - x) < SP / 2] + [bpy.data.objects['scalp_' + style], bpy.data.objects['hair_' + style]]
tiles = {}
lights = []
for vn, ang in views:
    dirv = Vector((math.sin(ang), math.cos(ang) * F.y, 0)).normalized()
    side = Vector((dirv.y, -dirv.x, 0))
    for style, x, h in heads:
        for st2, objs in roots_of.items():
            for o in objs: o.hide_render = (st2 != style)
        c = Vector((h.XC, h.HC.y, h.ZE - 0.035))
        cam.location = c + dirv * 3; cam.rotation_euler = look_rot(cam.location, c)
        for l in lights: bpy.data.objects.remove(l)
        lights = [area('key', c + dirv * 2 + side * 1.4 + UP * 1.5, c, 260, 1.6),
                  area('fill', c + dirv * 2 - side * 1.8 + UP * 0.3, c, 80, 2),
                  area('rim', c - dirv * 1.8 + UP * 1.8, c, 320, 2)]
        fn = OUT + '_%s_%s.png' % (style, vn)
        scene.render.filepath = fn; bpy.ops.render.render(write_still=True)
        tiles[(vn, style)] = fn
rows = []
for vn, _ in views:
    row = []
    for style, x, h in heads:
        im = bpy.data.images.load(tiles[(vn, style)])
        w_, h_ = im.size
        row.append(np.array(im.pixels[:]).reshape(h_, w_, 4))
    rows.append(np.concatenate(row, axis=1))
arr = np.concatenate(rows[::-1], axis=0)
out = bpy.data.images.new('sheet', arr.shape[1], arr.shape[0], alpha=False)
out.pixels.foreach_set(arr.ravel().astype(np.float32))
out.filepath_raw = OUT + '.png'; out.file_format = 'PNG'; out.save()
bpy.ops.wm.save_as_mainfile(filepath=OUT + '.blend')
print('DONE')
