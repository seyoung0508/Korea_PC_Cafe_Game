# Alba PC - custom clothes library for MPFB (MakeHuman .mhclo, CC0 by us)
# usage: blender -b -P make_clothes.py
# Garments are cut out of the MakeHuman body itself (by nearest bone segment), pushed outward,
# matched back to the body with MPFB's MakeClothes code, so they refit to every age / body type.
# Each garment shape gets several material variants (= separate .mhclo files sharing one .obj).
import bpy, bmesh, os, math, uuid, random, sys
import numpy as np
from mathutils import Vector
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.clothesservice import ClothesService

random.seed(5)
DATA = os.path.join(os.environ['APPDATA'], 'Blender Foundation', 'Blender', '5.3', 'extensions', '.user',
                    'user_default', 'mpfb', 'data', 'clothes')
TEX = 1024

bpy.ops.wm.read_factory_settings(use_empty=True)
base = HumanService.create_human(mask_helpers=False)
dg = bpy.context.evaluated_depsgraph_get()
ev = base.evaluated_get(dg)
emesh = bpy.data.meshes.new_from_object(ev)
CO = np.array([v.co[:] for v in emesh.vertices])
NO = np.array([v.normal[:] for v in emesh.vertices])
NV = len(CO)

def group_verts(name):
    gi = base.vertex_groups[name].index
    return np.array([v.index for v in base.data.vertices if any(g.group == gi for g in v.groups)])
def jc(name):
    return CO[group_verts(name)].mean(axis=0)

BODY = group_verts('body')
in_body = np.zeros(NV, bool); in_body[BODY] = True

J = {}
for n in ('pelvis', 'neck', 'head', 'head-2'):
    J[n] = jc('joint-' + n)
for s in 'lr':
    for n in ('clavicle', 'shoulder', 'elbow', 'hand', 'hand-3', 'upper-leg', 'knee', 'ankle', 'foot-2'):
        J[s + n] = jc('joint-%s-%s' % (s, n))
SEGS = {'spine': ('pelvis', 'neck'), 'head': ('neck', 'head-2')}
for s in 'lr':
    SEGS[s + 'clav'] = ('neck', s + 'shoulder')
    SEGS[s + 'uarm'] = (s + 'shoulder', s + 'elbow')
    SEGS[s + 'farm'] = (s + 'elbow', s + 'hand')
    SEGS[s + 'hand'] = (s + 'hand', s + 'hand-3')
    SEGS[s + 'hip'] = ('pelvis', s + 'upper-leg')
    SEGS[s + 'thigh'] = (s + 'upper-leg', s + 'knee')
    SEGS[s + 'shin'] = (s + 'knee', s + 'ankle')
    SEGS[s + 'foot'] = (s + 'ankle', s + 'foot-2')
names = list(SEGS)
best_d = np.full(NV, 1e9); LAB = np.empty(NV, object); T = np.zeros(NV)
for nm in names:
    a, b = J[SEGS[nm][0]], J[SEGS[nm][1]]
    ab = b - a; L2 = (ab ** 2).sum()
    t = np.clip(((CO - a) @ ab) / L2, 0, 1)
    d = np.linalg.norm(CO - (a + t[:, None] * ab), axis=1)
    m = d < best_d
    best_d[m] = d[m]; LAB[m] = nm; T[m] = t[m]
KIND = np.array([l[1:] if l[0] in 'lr' and l not in ('spine', 'head') else l for l in LAB], object)
NECK_Z = J['neck'][2]
HEAD_CTR = J['head']
EYE = jc('helper-l-eye')
FRONT_SIGN = np.sign(EYE[1] - HEAD_CTR[1])           # sign of y pointing to the face
print('neck z', NECK_Z, 'front sign', FRONT_SIGN)

def sel(rule):
    return np.array([in_body[i] and rule(KIND[i], T[i], CO[i]) for i in range(NV)])

# ---------------------------------------------------------------- region rules (z-based landmarks)
Z_PEL = J['pelvis'][2]; Z_HIPJ = J['lupper-leg'][2]
Z_KNEE = (J['lknee'][2] + J['rknee'][2]) / 2; Z_ANK = (J['lankle'][2] + J['rankle'][2]) / 2
Z_WAIST = Z_PEL + 0.11          # natural waist (pants rise)
CY = J['pelvis'][1]
TRUNK = ('spine', 'clav', 'hip', 'thigh')
def top(k, t, p, hem, neck=0.035):
    if k == 'clav': return p[2] < NECK_Z - neck + 0.015 and p[2] > hem
    return k in TRUNK and hem < p[2] < NECK_Z - neck
def r_tee(k, t, p):       return top(k, t, p, Z_HIPJ - 0.02) or (k == 'uarm' and t < 0.45)
def r_long(k, t, p):      return top(k, t, p, Z_HIPJ - 0.02) or k == 'uarm' or (k == 'farm' and t < 0.94)
def r_hoodie(k, t, p):    return top(k, t, p, Z_HIPJ - 0.06, 0.02) or k == 'uarm' or (k == 'farm' and t < 0.94)
def r_jacket(k, t, p):    return top(k, t, p, Z_HIPJ - 0.10, 0.025) or k == 'uarm' or (k == 'farm' and t < 0.92)
def r_puffer(k, t, p):    return top(k, t, p, Z_HIPJ - 0.08, 0.0) or k == 'uarm' or (k == 'farm' and t < 0.9)
def r_vest(k, t, p):      return top(k, t, p, Z_HIPJ - 0.04, 0.07) and not (k == 'clav' and t > 0.5)
def r_pants(k, t, p):     return (k in TRUNK and p[2] < Z_WAIST) or k == 'shin' and t < 0.96
def r_shorts(k, t, p):    return k in TRUNK and Z_KNEE + 0.12 < p[2] < Z_WAIST
def r_sneakers(k, t, p):  return k == 'foot' or (k == 'shin' and t > 0.9)
def r_boots(k, t, p):     return k == 'foot' or (k == 'shin' and t > 0.62)

def baffle(p):            # puffer quilting: thickness pulses with height
    return 0.6 + 0.4 * abs(math.sin(p[2] * math.pi / 0.09))
def flare(p, k, t, a, b):
    if k == 'shin': return a + b * t
    if k == 'thigh': return a * max(0.0, (Z_HIPJ - p[2]) / (Z_HIPJ - Z_KNEE))
    return 0.0
def sole(p, k, t):        return 0.006 if p[2] < 0.03 else 0.0

SHAPES = {
    #  name        rule        offset  extra(p,k,t) -> added offset                 smooth iters
    'tee':        (r_tee,      0.009, None, 10),
    'longsleeve': (r_long,     0.009, None, 10),
    'hoodie':     (r_hoodie,   0.018, None, 14),
    'jacket':     (r_jacket,   0.022, None, 14),
    'puffer':     (r_puffer,   0.040, lambda p, k, t: 0.03 * (baffle(p) - 1), 16),
    'vest':       (r_vest,     0.028, None, 12),
    'pants':      (r_pants,    0.010, lambda p, k, t: flare(p, k, t, 0.004, 0.004), 10),
    'widepants':  (r_pants,    0.012, lambda p, k, t: flare(p, k, t, 0.018, 0.02), 14),
    'shorts':     (r_shorts,   0.011, lambda p, k, t: 0.015 * max(0.0, (Z_HIPJ - p[2]) / 0.25) if k == 'thigh' else 0.0, 10),
    'sneakers':   (r_sneakers, 0.010, sole, 4),
    'boots':      (r_boots,    0.012, sole, 4),
}

from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
BVH = BVHTree.FromPolygons([tuple(c) for c in CO], [tuple(f.vertices) for f in emesh.polygons if all(in_body[v] for v in f.vertices)])
KD = KDTree(NV)
for i, c in enumerate(CO):
    if in_body[i]: KD.insert(c, i)
KD.balance()

def relax(V, faces, offs, iters):
    """laplacian smoothing (cloth hides muscles / anatomy), then keep every vertex >= its offset outside the body"""
    n = len(V)
    nb = [set() for _ in range(n)]
    for f in faces:
        for a in range(len(f)):
            nb[f[a]].add(f[a - 1]); nb[f[a - 1]].add(f[a])
    rows = np.repeat(np.arange(n), [len(s) for s in nb]); cols = np.fromiter((j for s in nb for j in s), int)
    deg = np.array([max(len(s), 1) for s in nb], float)
    ec = {}
    for f in faces:
        for a in range(len(f)):
            e = tuple(sorted((f[a], f[a - 1]))); ec[e] = ec.get(e, 0) + 1
    free = np.ones(n)
    for e, c in ec.items():
        if c == 1: free[list(e)] = 0.0          # hems / cuffs stay where they were cut
    for it in range(iters):
        avg = np.zeros_like(V); np.add.at(avg, rows, V[cols]); avg /= deg[:, None]
        V = V + 0.5 * free[:, None] * (avg - V)
        for i in range(n):
            hit, nrm, fi, d = BVH.find_nearest(Vector(V[i]))
            if hit is None: continue
            dv = Vector(V[i]) - hit
            s = dv.dot(nrm)
            if s < offs[i]:
                V[i] = np.array(hit + nrm * offs[i])
    return V

SKIRTS = {'skirt_short': (Z_KNEE + 0.11, True), 'skirt_midi': (Z_KNEE - 0.16, False)}
SKIRT_V = np.zeros(NV, bool); SKIRT_V[group_verts('helper-skirt')] = True
def build_shape(name):
    if name in SKIRTS:
        hem, pleat = SKIRTS[name]
        vin = SKIRT_V & (CO[:, 2] > hem) & (CO[:, 2] < Z_WAIST)
        rule, off, iters = None, 0.006, 0
        def extra(p, k, t):
            a = math.atan2(p[0], p[1])
            e = 0.012 * max(0.0, (Z_HIPJ - p[2]) / 0.4)          # A-line flare
            return e + (0.005 * abs(math.sin(a * 26)) if pleat else 0.0)
    else:
        rule, off, extra, iters = SHAPES[name]
        vin = sel(rule)
    keep_f = [f for f in emesh.polygons if all(vin[v] for v in f.vertices)]
    used = sorted({v for f in keep_f for v in f.vertices})
    remap = {v: i for i, v in enumerate(used)}
    faces = [[remap[v] for v in f.vertices] for f in keep_f]
    offs = np.array([off + (extra(CO[v], KIND[v], T[v]) if extra else 0.0) for v in used])
    V = CO[used] + NO[used] * offs[:, None]
    if iters: V = relax(V, faces, offs * 0.85, iters)
    uvsrc = emesh.uv_layers.active.data
    luv = [uvsrc[li].uv[:] for f in keep_f for li in f.loop_indices]
    bm = bmesh.new()
    bv = [bm.verts.new(c) for c in V]
    for f in faces: bm.faces.new([bv[i] for i in f])
    uvl = bm.loops.layers.uv.new('UVMap')
    k = 0
    for f in bm.faces:
        for l in f.loops: l[uvl].uv = luv[k]; k += 1
    srcidx = list(used)
    if name == 'hoodie':
        add_hood(bm)
    # rebuild as a clean mesh (no inherited vertex-group / attribute data from the body)
    bm.verts.index_update(); bm.faces.ensure_lookup_table()
    uvl = bm.loops.layers.uv.active
    vco = [v.co[:] for v in bm.verts]
    fcs = [[v.index for v in f.verts] for f in bm.faces]
    luv = [l[uvl].uv[:] for f in bm.faces for l in f.loops] if uvl else None
    bm.free()
    me = bpy.data.meshes.new(name); me.from_pydata(vco, [], fcs); me.update()
    if luv:
        uvd = me.uv_layers.new(name='UVMap').data
        for i, uv in enumerate(luv): uvd[i].uv = uv
    ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    for vg in list(ob.vertex_groups): ob.vertex_groups.remove(vg)
    vg = ob.vertex_groups.new(name='helper-skirt' if name in SKIRTS else 'body'); vg.add(list(range(len(me.vertices))), 1.0, 'REPLACE')
    if name in SKIRTS:     # body under the skirt: trunk below the waist and thighs above the hem
        hem = SKIRTS[name][0]
        cover = np.array([in_body[i] and KIND[i] in TRUNK and hem + 0.05 < CO[i][2] < Z_WAIST - 0.02 for i in range(NV)])
        return ob, set(np.nonzero(cover)[0].tolist()), cover
    return ob, set(srcidx), vin

def add_hood(bm):
    """hood lying on the upper back: a thick roll around the back of the neck"""
    c = Vector(J['neck']); back = Vector((0, -FRONT_SIGN, 0))
    ring = []
    N, M = 20, 8
    for i in range(N + 1):
        a = math.pi * (i / N)                     # half ring behind the neck
        d = Vector((math.cos(a), -FRONT_SIGN * math.sin(a), 0))
        row = []
        for j in range(M):
            b = 2 * math.pi * j / M
            r = 0.035 + 0.025 * math.sin(a)        # thicker in the middle
            ctr = c + d * (0.075 + 0.02 * math.sin(a)) + Vector((0, 0, -0.035 - 0.05 * math.sin(a)))
            off = d * math.cos(b) * r + Vector((0, 0, 1)) * math.sin(b) * r
            row.append(bm.verts.new(ctr + off))
        ring.append(row)
    for i in range(N):
        for j in range(M):
            bm.faces.new((ring[i][j], ring[i][(j + 1) % M], ring[i + 1][(j + 1) % M], ring[i + 1][j]))

# ---------------------------------------------------------------- texture baking (UV space)
def bake_maps(ob):
    """rasterise the garment into its UV space: returns position map (H,W,3), mask, label-T map"""
    me = ob.data
    uv = me.uv_layers.active.data
    P = np.zeros((TEX, TEX, 3), np.float32); MSK = np.zeros((TEX, TEX), bool)
    me.calc_loop_triangles()
    for tri in me.loop_triangles:
        uvs = np.array([uv[l].uv[:] for l in tri.loops]) * (TEX - 1)
        ps = np.array([me.vertices[v].co[:] for v in tri.vertices])
        x0, y0 = np.floor(uvs.min(0)).astype(int); x1, y1 = np.ceil(uvs.max(0)).astype(int)
        x0, y0 = max(x0, 0), max(y0, 0); x1, y1 = min(x1, TEX - 1), min(y1, TEX - 1)
        if x1 < x0 or y1 < y0: continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        (ax, ay), (bx, by), (cx, cy) = uvs
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-9: continue
        w0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
        w1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
        w2 = 1 - w0 - w1
        m = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not m.any(): continue
        pos = w0[..., None] * ps[0] + w1[..., None] * ps[1] + w2[..., None] * ps[2]
        P[ys[m], xs[m]] = pos[m]; MSK[ys[m], xs[m]] = True
    # dilate a few pixels so seams do not show the background
    for _ in range(4):
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sh = np.roll(np.roll(MSK, dy, 0), dx, 1); shp = np.roll(np.roll(P, dy, 0), dx, 1)
            add = sh & ~MSK
            P[add] = shp[add]; MSK |= add
    return P, MSK

YY, XX = np.mgrid[0:TEX, 0:TEX] / TEX
def fnoise(scale, seed):
    rng = np.random.default_rng(seed)
    g = rng.random((scale + 2, scale + 2))
    xs = XX * scale; ys = YY * scale
    x0 = xs.astype(int); y0 = ys.astype(int); fx = xs - x0; fy = ys - y0
    fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy)
    a = g[y0, x0]; b = g[y0, x0 + 1]; c = g[y0 + 1, x0]; d = g[y0 + 1, x0 + 1]
    return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fy
GRAIN = 0.92 + 0.08 * (0.6 * fnoise(180, 1) + 0.4 * fnoise(40, 2))

def tex_solid(col):
    def f(P, M): return np.ones((TEX, TEX, 3)) * np.array(col) * GRAIN[..., None]
    return f
def tex_jeans(col):
    def f(P, M):
        tw = 0.94 + 0.06 * np.sin((XX + YY) * TEX * 1.3)
        fade = 0.85 + 0.25 * fnoise(12, 3)
        return np.array(col) * (tw * fade * GRAIN)[..., None]
    return f
def tex_check(c1, c2, c3, n=22):
    def f(P, M):
        a = (np.sin(XX * n * 2 * math.pi) > 0.3); b = (np.sin(YY * n * 2 * math.pi) > 0.3)
        col = np.ones((TEX, TEX, 3)) * np.array(c1)
        col[a ^ b] = c2; col[a & b] = c3
        return col * GRAIN[..., None]
    return f
def tex_stripe_z(base, band, zs, w=0.025):
    """horizontal bands by body height (reflective strips, uniform stripes)"""
    def f(P, M):
        col = np.ones((TEX, TEX, 3)) * np.array(base)
        for z in zs:
            col[np.abs(P[..., 2] - z) < w] = band
        return col * GRAIN[..., None]
    return f
def tex_puffer(col):
    def f(P, M):
        sh = 0.8 + 0.2 * np.abs(np.sin(P[..., 2] * math.pi / 0.085))
        return np.array(col) * (sh * GRAIN)[..., None]
    return f

Z_CHEST = J['neck'][2] - 0.18
def front(P): return (P[..., 1] - CY) * FRONT_SIGN > 0
def tex_blazer(col, tie, shirt=(0.88, 0.88, 0.9), lapel=True):
    def f(P, M):
        c = np.ones((TEX, TEX, 3)) * np.array(col)
        depth = NECK_Z - P[..., 2]
        v = front(P) & (depth > 0) & (np.abs(P[..., 0]) < 0.085 * np.clip(1 - depth / 0.27, 0, 1))
        c[v] = shirt
        if tie is not None:
            c[v & (np.abs(P[..., 0]) < 0.016 * (1 + depth * 2))] = tie
        if lapel:   # lapel edge + buttons
            edge = front(P) & (depth > 0) & (np.abs(np.abs(P[..., 0]) - 0.085 * np.clip(1 - depth / 0.27, 0, 1)) < 0.006) & (depth < 0.27)
            c[edge] = np.array(col) * 0.55
            for bz in (0.33, 0.42):
                c[front(P) & (np.hypot(P[..., 0], depth - bz) < 0.009)] = np.array(col) * 0.4
        return c * GRAIN[..., None]
    return f
def tex_shoe(upper, sole_c=(0.85, 0.85, 0.83), h=0.028, lace=None):
    def f(P, M):
        c = np.ones((TEX, TEX, 3)) * np.array(upper)
        c[P[..., 2] < h] = sole_c
        if lace is not None:
            c[front(P) & (P[..., 2] > h + 0.02) & (np.abs(np.sin(P[..., 2] * 220)) > 0.8) & (np.abs(np.abs(P[..., 0]) - 0.11) < 0.012)] = lace
        return c * GRAIN[..., None]
    return f
def tex_pleat(col, check=None):
    def f(P, M):
        a = np.arctan2(P[..., 0], P[..., 1])
        sh = 0.82 + 0.18 * np.abs(np.sin(a * 26))
        c = np.ones((TEX, TEX, 3)) * np.array(col)
        if check is not None:
            g = (np.sin(a * 40) > 0.6) | (np.sin(P[..., 2] * 160) > 0.85)
            c[g] = check
        return c * (sh * GRAIN)[..., None]
    return f
VARIANTS = {
    'tee': [('tee_white', tex_solid((0.85, 0.85, 0.83))), ('tee_black', tex_solid((0.03, 0.03, 0.035))),
            ('tee_grey', tex_solid((0.35, 0.35, 0.36))), ('tee_lemon', tex_solid((0.9, 0.82, 0.25))),
            ('tee_purple', tex_solid((0.32, 0.2, 0.5))), ('tee_navy', tex_solid((0.05, 0.08, 0.2)))],
    'longsleeve': [('shirt_school_white', tex_solid((0.88, 0.88, 0.9))), ('shirt_office_blue', tex_solid((0.6, 0.72, 0.88))),
                   ('shirt_flannel_red', tex_check((0.45, 0.05, 0.05), (0.08, 0.06, 0.06), (0.25, 0.04, 0.04))),
                   ('knit_cream', tex_solid((0.82, 0.76, 0.64))), ('knit_brown', tex_solid((0.28, 0.17, 0.1))),
                   ('police_shirt', tex_solid((0.08, 0.11, 0.2))), ('workshirt_grey', tex_solid((0.38, 0.4, 0.42)))],
    'hoodie': [('hoodie_grey', tex_solid((0.42, 0.42, 0.43))), ('hoodie_black', tex_solid((0.035, 0.035, 0.04))),
               ('hoodie_navy', tex_solid((0.06, 0.09, 0.22))), ('hoodie_ivory', tex_solid((0.82, 0.8, 0.72)))],
    'jacket': [('blazer_school_navy', tex_blazer((0.05, 0.07, 0.18), (0.45, 0.06, 0.08))),
               ('blazer_school_green', tex_blazer((0.07, 0.17, 0.12), (0.06, 0.08, 0.2))),
               ('blazer_school_navy_ribbon', tex_blazer((0.05, 0.07, 0.18), (0.55, 0.07, 0.1))),
               ('blazer_black', tex_blazer((0.03, 0.03, 0.035), None, (0.85, 0.85, 0.86))),
               ('suit_grey', tex_blazer((0.2, 0.21, 0.23), (0.08, 0.1, 0.25))), ('workjacket_beige', tex_solid((0.55, 0.46, 0.32))),
               ('workjacket_khaki', tex_solid((0.3, 0.31, 0.2))), ('nylon_jacket_black', tex_solid((0.05, 0.05, 0.06))),
               ('coverall_navy_top', tex_stripe_z((0.08, 0.1, 0.2), (0.8, 0.8, 0.82), [Z_CHEST], 0.018))],
    'puffer': [('padding_black', tex_puffer((0.03, 0.03, 0.035))), ('padding_navy', tex_puffer((0.05, 0.07, 0.17))),
               ('padding_white', tex_puffer((0.8, 0.8, 0.8))), ('padding_purple', tex_puffer((0.3, 0.18, 0.45))),
               ('padding_lemon', tex_puffer((0.85, 0.78, 0.25)))],
    'vest': [('hivis_vest', tex_stripe_z((0.75, 0.95, 0.05), (0.75, 0.75, 0.75), [Z_CHEST, Z_WAIST + 0.05])),
             ('police_vest', tex_stripe_z((0.8, 0.95, 0.08), (0.08, 0.1, 0.22), [Z_CHEST + 0.04], 0.04))],
    'pants': [('jeans_blue', tex_jeans((0.12, 0.2, 0.4))), ('jeans_black', tex_jeans((0.05, 0.05, 0.06))),
              ('slacks_grey', tex_solid((0.22, 0.22, 0.24))), ('slacks_black', tex_solid((0.03, 0.03, 0.035))),
              ('school_pants_navy', tex_solid((0.05, 0.07, 0.17))), ('school_pants_grey', tex_solid((0.25, 0.26, 0.28))),
              ('police_pants', tex_solid((0.06, 0.08, 0.16))),
              ('workpants_navy', tex_stripe_z((0.08, 0.1, 0.2), (0.75, 0.75, 0.75), [Z_KNEE - 0.08], 0.02)),
              ('kid_pants_khaki', tex_solid((0.45, 0.4, 0.28))), ('jogger_grey', tex_solid((0.45, 0.45, 0.46)))],
    'widepants': [('wide_beige', tex_solid((0.68, 0.6, 0.48))), ('wide_black', tex_solid((0.04, 0.04, 0.045))),
                  ('wide_denim', tex_jeans((0.25, 0.35, 0.55))), ('cargo_olive', tex_solid((0.26, 0.28, 0.17)))],
    'skirt_short': [('skirt_school_navy', tex_pleat((0.05, 0.07, 0.18))), ('skirt_school_check', tex_pleat((0.12, 0.14, 0.2), (0.4, 0.1, 0.1))),
                    ('skirt_school_grey', tex_pleat((0.3, 0.31, 0.34)))],
    'skirt_midi': [('midi_beige', tex_solid((0.7, 0.62, 0.5))), ('midi_black', tex_solid((0.04, 0.04, 0.045))),
                   ('midi_denim', tex_jeans((0.25, 0.35, 0.55))), ('midi_brown', tex_solid((0.3, 0.19, 0.12)))],
    'sneakers': [('sneakers_white', tex_shoe((0.85, 0.85, 0.85), (0.9, 0.9, 0.88), lace=(0.7, 0.7, 0.7))),
                 ('sneakers_black', tex_shoe((0.04, 0.04, 0.045), (0.85, 0.85, 0.83), lace=(0.85, 0.85, 0.85))),
                 ('sneakers_kid_blue', tex_shoe((0.1, 0.3, 0.7), (0.9, 0.9, 0.9))), ('sneakers_kid_pink', tex_shoe((0.85, 0.4, 0.55), (0.9, 0.9, 0.9))),
                 ('loafer_black', tex_shoe((0.025, 0.02, 0.02), (0.05, 0.04, 0.04), 0.015)),
                 ('dress_brown', tex_shoe((0.2, 0.1, 0.05), (0.06, 0.04, 0.03), 0.015))],
    'boots': [('workboots_brown', tex_shoe((0.3, 0.18, 0.08), (0.1, 0.08, 0.06), 0.035, lace=(0.15, 0.1, 0.05))),
              ('safetyboots_black', tex_shoe((0.04, 0.04, 0.04), (0.6, 0.45, 0.1), 0.035)),
              ('policeboots_black', tex_shoe((0.02, 0.02, 0.022), (0.03, 0.03, 0.03), 0.03))],
    'shorts': [('shorts_denim', tex_jeans((0.2, 0.3, 0.5))), ('shorts_black', tex_solid((0.04, 0.04, 0.05))),
               ('shorts_beige', tex_solid((0.65, 0.58, 0.45))), ('shorts_red_kid', tex_solid((0.6, 0.08, 0.08)))],
}

def write_variant(shape, vname, ob, P, M, texf, mhclo_text_base):
    d = os.path.join(DATA, 'alba_' + vname); os.makedirs(d, exist_ok=True)
    col = np.clip(texf(P, M), 0, 1)
    img = bpy.data.images.new(vname, TEX, TEX, alpha=False)
    rgba = np.concatenate([col, np.ones((TEX, TEX, 1))], 2).astype(np.float32)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = os.path.join(d, 'alba_%s_diffuse.png' % vname); img.file_format = 'PNG'; img.save()
    bpy.data.images.remove(img)
    with open(os.path.join(d, 'alba_%s.mhmat' % vname), 'w', encoding='utf8') as fh:
        fh.write('# CC0 - Alba PC\nname alba_%s\ndiffuseColor 1.0 1.0 1.0\nspecularColor 0.1 0.1 0.1\nshininess 0.15\n'
                 'opacity 1.0\ntransparent False\nbackfaceCull False\ndiffuseTexture alba_%s_diffuse.png\n' % (vname, vname))
    txt = mhclo_text_base.replace('name alba_%s\n' % shape, 'name alba_%s\n' % vname)
    txt = txt.replace('obj_file alba_%s.obj' % shape, 'obj_file alba_%s.obj\nmaterial alba_%s.mhmat' % (vname, vname))
    import re
    txt = re.sub(r'uuid [0-9a-f-]+', 'uuid ' + str(uuid.uuid4()), txt)
    with open(os.path.join(d, 'alba_%s.mhclo' % vname), 'w', encoding='utf8') as fh:
        fh.write(txt)
    return d

def make(shape, zdepth):
    ob, src, vin = build_shape(shape)
    # delete group: covered body vertices, minus a 1-ring border so the skin never shows a gap
    border = set()
    for f in emesh.polygons:
        vs = list(f.vertices)
        inside = [vin[v] for v in vs]
        if any(inside) and not all(inside):
            border.update(vs)
    hide = [i for i in src if i not in border and in_body[i]]
    gname = 'del_' + shape
    g = base.vertex_groups.get(gname) or base.vertex_groups.new(name=gname)
    g.add(hide, 1.0, 'REPLACE')
    mh = ClothesService.create_mhclo_from_clothes_matching(base, ob, properties_dict={'name': 'alba_' + shape}, delete_group=gname)
    mh.uuid = str(uuid.uuid4()); mh.zdepth = zdepth; mh.author = 'Alba PC'; mh.license = 'CC0'
    tmpdir = os.path.join(DATA, '_alba_tmp'); os.makedirs(tmpdir, exist_ok=True)
    tmp = os.path.join(tmpdir, 'alba_%s.mhclo' % shape)
    mh.write_mhclo(tmp, also_export_mhmat=False, also_export_obj=True, reference_scale=ClothesService.get_reference_scale(base))
    base_txt = open(tmp, encoding='utf8').read()
    P, M = bake_maps(ob)
    objtxt = open(tmp.replace('.mhclo', '.obj'), encoding='utf8').read()
    for vname, texf in VARIANTS[shape]:
        d = write_variant(shape, vname, ob, P, M, texf, base_txt.replace('obj_file alba_%s.obj' % shape, 'obj_file alba_%s.obj' % shape))
        with open(os.path.join(d, 'alba_%s.obj' % vname), 'w', encoding='utf8') as fh:
            fh.write(objtxt)
        # mhclo must point to the variant-local obj
        p = os.path.join(d, 'alba_%s.mhclo' % vname)
        t = open(p, encoding='utf8').read().replace('obj_file alba_%s.obj' % shape, 'obj_file alba_%s.obj' % vname)
        open(p, 'w', encoding='utf8').write(t)
        print('WROTE', vname)

ZD = {'tee': 40, 'longsleeve': 42, 'hoodie': 46, 'jacket': 52, 'puffer': 60, 'vest': 56,
      'pants': 38, 'widepants': 38, 'shorts': 38, 'skirt_short': 39, 'skirt_midi': 39, 'sneakers': 36, 'boots': 37}
only = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
for shape in list(SHAPES) + list(SKIRTS):
    if only and shape not in only: continue
    make(shape, ZD[shape])
print('DONE')
