# Alba PC - procedural hair-card hairstyles for MPFB (MakeHuman .mhclo, CC0 by us)
# usage: blender -b -P make_hair.py [-- style style ...]
# Korean salon styles (2026 trends): dandy, see-through dandy, garma (side part) perm, leaf cut, textured crop,
# classic side part, kid bowl; tassel bob, C-curl bob, hush cut, long layered + curtain bangs,
# long straight, low ponytail, middle-age volume perm.
# Each style = scalp cap + several hundred alpha hair cards grown over the head (collision with the body),
# matched to the body with MPFB MakeClothes code so it refits to every head; colour variants share one .obj.
import bpy, bmesh, os, math, uuid, random, re, sys
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.clothesservice import ClothesService

DATA = os.path.join(os.environ['APPDATA'], 'Blender Foundation', 'Blender', '5.3', 'extensions', '.user',
                    'user_default', 'mpfb', 'data', 'hair')
TEX = 1024

bpy.ops.wm.read_factory_settings(use_empty=True)
base = HumanService.create_human(mask_helpers=False)
ev = base.evaluated_get(bpy.context.evaluated_depsgraph_get())
emesh = bpy.data.meshes.new_from_object(ev)
CO = np.array([v.co[:] for v in emesh.vertices]); NO = np.array([v.normal[:] for v in emesh.vertices]); NV = len(CO)

def gverts(name):
    gi = base.vertex_groups[name].index
    return np.array([v.index for v in base.data.vertices if any(g.group == gi for g in v.groups)])
def jc(name): return CO[gverts('joint-' + name)].mean(axis=0)
BODY = gverts('body'); in_body = np.zeros(NV, bool); in_body[BODY] = True
BVH = BVHTree.FromPolygons([tuple(c) for c in CO], [tuple(f.vertices) for f in emesh.polygons if all(in_body[v] for v in f.vertices)])

NECK = jc('neck'); HEAD2 = jc('head-2')
EYE_L = CO[gverts('helper-l-eye')].mean(axis=0); EYE_R = CO[gverts('helper-r-eye')].mean(axis=0)
ZE = (EYE_L[2] + EYE_R[2]) / 2
head_v = np.array([i for i in BODY if CO[i][2] > NECK[2] + 0.02])
HC = Vector(CO[head_v][CO[head_v][:, 2] > ZE - 0.03].mean(axis=0))
FS = 1.0 if (EYE_L[1] + EYE_R[1]) / 2 > HC.y else -1.0
F = Vector((0, FS, 0)); R = Vector((1, 0, 0)); UP = Vector((0, 0, 1))
fr = CO[head_v]; fr = fr[(np.abs(fr[:, 0]) < 0.015) & ((fr[:, 1] - HC.y) * FS > 0.03)]
Z_CHIN = fr[:, 2].min(); Z_TOP = CO[head_v][:, 2].max(); NZ = NECK[2]
SHOULDER_Z = jc('l-shoulder')[2]
print('ZE', ZE, 'chin', Z_CHIN, 'top', Z_TOP, 'neck', NZ, 'HC', HC[:])

def azimuth(p):
    d = Vector(p) - HC
    return math.atan2(d.dot(R), d.dot(F))           # 0 front, +right(x+), +-pi back
def interp(x, pts):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1: return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]
HAIRLINE = [(0, ZE + 0.058), (0.6, ZE + 0.052), (1.05, ZE + 0.03), (1.35, ZE + 0.025), (1.75, ZE + 0.03),
            (2.1, ZE - 0.035), (2.55, NZ + 0.055), (math.pi, NZ + 0.045)]
def hairline(az): return interp(abs(az), HAIRLINE)

# ---------------------------------------------------------------- scalp
scalp = np.array([in_body[i] and CO[i][2] > NECK[2] and CO[i][2] > hairline(azimuth(CO[i])) for i in range(NV)])
capv = np.array([scalp[i] and CO[i][2] > hairline(azimuth(CO[i])) + (0.014 if abs(azimuth(CO[i])) < 1.3 else 0.008) for i in range(NV)])
SCALP_F = [f for f in emesh.polygons if all(scalp[v] for v in f.vertices)]
areas = np.array([f.area for f in SCALP_F]); cum = np.cumsum(areas) / areas.sum()
print('scalp faces', len(SCALP_F))

def sample_roots(n, rng):
    out = []
    for _ in range(n):
        f = SCALP_F[int(np.searchsorted(cum, rng.random()))]
        vs = [Vector(CO[v]) for v in f.vertices]
        a, b = rng.random(), rng.random()
        if a + b > 1: a, b = 1 - a, 1 - b
        p = vs[0] + (vs[1] - vs[0]) * a + (vs[2] - vs[0]) * b
        out.append((p, Vector(f.normal)))
    return out

def tangent(v, n):
    t = v - n * v.dot(n)
    return t.normalized() if t.length > 1e-6 else v.normalized()

# ---------------------------------------------------------------- styles
# flow: 'crown' (radial from crown whorl), 'part' (away from part line at x=part), 'back' (combed back + side),
#       'pony' (gathered to a low ponytail)
# length L(az, z_root) in m, or tip_z(az) target height; curl >0 inward C-curl, <0 outward flick
# bangs: None | 'full' | 'seethrough' | 'curtain' | 'swept'
def S(**k):
    d = dict(flow='crown', part=0.0, n=900, vol=0.010, layers=0.010, grav=1.0, stiff=0.03, L=None, tip=None,
             curl=0.0, curl_len=0.05, wave=0.0, bangs=None, bang_tip=ZE + 0.012, bang_keep=1.0, cap=0.004,
             width=0.0085, step=0.011, sex='m', slack=0.004, hug_all=False)
    d.update(k)
    if d['hug_all']:
        d['n'] = int(d['n'] * 2.3); d['layers'] = min(d['layers'], 0.004)
    else:   # long hair: fewer, wider, longer-step cards (Unity budget)
        d['n'] = int(d['n'] * 1.5); d['width'] = 0.012; d['step'] = max(d['step'], 0.018)
    return d
def zone_len(front, side, back, top=None):
    def f(az, zr):
        a = abs(az)
        base_l = interp(a, [(0, front), (1.2, side), (2.0, side), (2.6, back), (math.pi, back)])
        if top is not None and zr > ZE + 0.09:
            base_l = max(base_l, top)
        return base_l
    return f
STYLES = {
    # ---- men (Hongdae salon favourites)
    'dandy':        S(hug_all=True, flow='crown', L=zone_len(0.115, 0.06, 0.045, 0.09), bangs='full', curl=0.6, vol=0.012),
    'seethrough':   S(hug_all=True, flow='crown', L=zone_len(0.11, 0.055, 0.045, 0.085), bangs='seethrough', bang_keep=0.38, curl=0.5, vol=0.012),
    'garma':        S(hug_all=True, flow='part', part=0.035, L=zone_len(0.13, 0.05, 0.045, 0.1), bangs='swept', curl=0.9, wave=0.6, vol=0.017, bang_tip=ZE + 0.02),
    'leaf':         S(flow='part', part=0.0, L=zone_len(0.13, 0.075, 0.06, 0.11), bangs='curtain', curl=-1.2, curl_len=0.05, vol=0.016, bang_tip=ZE - 0.01),
    'crop':         S(hug_all=True, flow='crown', L=zone_len(0.05, 0.018, 0.018, 0.05), bangs='full', grav=0.4, vol=0.008, bang_tip=ZE + 0.045, n=1000, width=0.011, step=0.009),
    'sidepart':     S(hug_all=True, flow='back', part=0.045, L=zone_len(0.065, 0.025, 0.022, 0.06), grav=0.3, vol=0.009, n=950, width=0.012, step=0.01),
    'senior_short': S(hug_all=True, flow='back', part=0.04, L=zone_len(0.045, 0.02, 0.02, 0.04), grav=0.3, vol=0.006, n=900, width=0.011, step=0.009),
    'kid_bowl':     S(hug_all=True, flow='crown', L=zone_len(0.10, 0.07, 0.06, 0.09), bangs='full', curl=1.0, vol=0.013, bang_tip=ZE + 0.02),
    # ---- men, from the user's reference photos
    'mash':         S(flow='crown', tip=lambda az: interp(abs(az), [(0, ZE), (1.2, ZE - 0.05), (2.2, ZE - 0.06), (math.pi, NZ + 0.02)]),
                      bangs='full', bang_tip=ZE + 0.006, curl=0.8, curl_len=0.04, vol=0.014),
    'wolf_mash':    S(flow='crown', tip=lambda az: interp(abs(az), [(0, ZE), (1.2, ZE - 0.065), (2.2, Z_CHIN + 0.01), (math.pi, NZ - 0.05)]),
                      bangs='seethrough', bang_keep=0.65, bang_tip=ZE - 0.006, curl=-0.5, vol=0.014, layers=0.014),
    'soft_mullet':  S(flow='crown', tip=lambda az: interp(abs(az), [(0, ZE), (1.2, Z_CHIN + 0.02), (2.2, Z_CHIN - 0.01), (math.pi, NZ - 0.07)]),
                      bangs='full', bang_tip=ZE - 0.008, curl=0.35, wave=0.5, vol=0.016, layers=0.014),
    # ---- women
    'long_wave':    S(flow='part', part=0.0, tip=lambda az: interp(abs(az), [(0, Z_CHIN - 0.03), (0.9, SHOULDER_Z - 0.12), (math.pi, SHOULDER_Z - 0.22)]),
                      wave=2.0, curl=0.4, vol=0.014, layers=0.014, n=1250, step=0.015,
                      bangs='seethrough', bang_keep=0.3, bang_tip=ZE - 0.04, sex='f'),
    'pixie_bangs':  S(flow='crown', tip=lambda az: interp(abs(az), [(0, ZE), (1.2, ZE - 0.055), (2.2, ZE - 0.06), (math.pi, NZ + 0.02)]),
                      bangs='full', bang_tip=ZE + 0.012, curl=0.7, curl_len=0.04, vol=0.013, sex='f'),
    'hime':         S(flow='part', part=0.0, tip=lambda az: interp(abs(az), [(0, Z_CHIN - 0.01), (0.85, Z_CHIN - 0.02), (1.15, SHOULDER_Z - 0.14), (math.pi, SHOULDER_Z - 0.18)]),
                      bangs='full', bang_tip=ZE + 0.008, curl=0.1, vol=0.011, n=1250, step=0.015, sex='f'),
    'wolf_cut':     S(flow='crown', tip=lambda az: interp(abs(az), [(0, Z_CHIN), (1.0, NZ - 0.03), (2.0, SHOULDER_Z - 0.03), (math.pi, SHOULDER_Z - 0.07)]),
                      bangs='curtain', bang_tip=ZE - 0.02, curl=-1.0, curl_len=0.05, vol=0.016, layers=0.016, n=1150, sex='f'),
    'tassel_bob':   S(flow='part', part=0.0, tip=lambda az: Z_CHIN - 0.005, curl=0.3, vol=0.012, n=1100, sex='f'),
    'ccurl_bob':    S(flow='part', part=0.02, tip=lambda az: Z_CHIN - 0.02, curl=1.6, curl_len=0.06, vol=0.015, n=1100,
                      bangs='seethrough', bang_keep=0.45, sex='f'),
    'hush':         S(flow='crown', tip=lambda az: interp(abs(az), [(0, ZE - 0.05), (1.0, Z_CHIN - 0.03), (2.0, NZ - 0.02), (math.pi, NZ - 0.03)]),
                      curl=-1.4, curl_len=0.05, vol=0.016, n=1150, bangs='curtain', bang_tip=ZE - 0.025, wave=0.4, sex='f'),
    'long_layered': S(flow='part', part=0.0, tip=lambda az: interp(abs(az), [(0, Z_CHIN - 0.02), (0.9, NZ - 0.08), (1.6, SHOULDER_Z - 0.12), (math.pi, SHOULDER_Z - 0.16)]),
                      curl=1.0, curl_len=0.07, vol=0.013, n=1250, bangs='curtain', bang_tip=ZE - 0.04, step=0.015, sex='f'),
    'long_straight': S(flow='part', part=0.03, tip=lambda az: SHOULDER_Z - 0.13, curl=0.2, vol=0.011, n=1250, step=0.015, sex='f'),
    'ponytail':     S(flow='pony', L=lambda az, zr: 0.26, vol=0.006, n=1000, grav=1.0, bangs='seethrough', bang_keep=0.3, sex='f'),
    'mom_perm':     S(flow='crown', tip=lambda az: interp(abs(az), [(0, ZE + 0.02), (1.2, Z_CHIN + 0.01), (math.pi, NZ + 0.01)]),
                      curl=1.2, wave=2.2, vol=0.03, layers=0.018, n=1100, sex='f'),
}
COLORS = {   # name: (rgb, grey mix for salt & pepper)
    'black': ((0.018, 0.016, 0.015), 0.0), 'darkbrown': ((0.045, 0.03, 0.022), 0.0),
    'choco': ((0.11, 0.065, 0.04), 0.0), 'ash': ((0.12, 0.105, 0.095), 0.0),
    'lightbrown': ((0.3, 0.18, 0.1), 0.0), 'saltpepper': ((0.03, 0.028, 0.027), 0.45), 'grey': ((0.42, 0.41, 0.4), 0.8),
}
STYLE_COLORS = {
    'dandy': ['black', 'darkbrown', 'choco'], 'seethrough': ['black', 'darkbrown', 'ash'], 'garma': ['black', 'darkbrown', 'choco'],
    'leaf': ['black', 'darkbrown', 'ash'], 'crop': ['black', 'darkbrown'], 'sidepart': ['black', 'darkbrown', 'saltpepper'],
    'senior_short': ['saltpepper', 'grey'], 'kid_bowl': ['black', 'darkbrown'],
    'tassel_bob': ['black', 'darkbrown', 'choco'], 'ccurl_bob': ['black', 'darkbrown', 'choco', 'ash'],
    'hush': ['black', 'ash', 'choco'], 'long_layered': ['darkbrown', 'choco', 'ash', 'black'],
    'long_straight': ['black', 'darkbrown'], 'ponytail': ['black', 'darkbrown', 'choco'],
    'mash': ['black', 'darkbrown'], 'wolf_mash': ['black', 'darkbrown', 'ash'], 'soft_mullet': ['black', 'darkbrown'],
    'long_wave': ['choco', 'darkbrown', 'lightbrown'], 'pixie_bangs': ['black', 'darkbrown'], 'hime': ['lightbrown', 'black', 'choco'],
    'wolf_cut': ['black', 'darkbrown', 'ash'],
    'mom_perm': ['darkbrown', 'black', 'saltpepper', 'grey'],
}

CROWN = HC + (-F) * 0.055 + UP * 0.09
PONY_G = None

def bang_zone(p):
    return abs(azimuth(p)) < 0.9 and p.z > hairline(azimuth(p)) - 0.005 and (p - HC).dot(F) > -0.005

def root_dir(st, p, n):
    side = 1.0 if p.x - st['part'] >= 0 else -1.0
    if st['flow'] == 'crown':
        d = p - CROWN
        if st['tip'] is not None and (abs(azimuth(p)) < 1.1 or d.dot(F) > 0):
            d = R * (1 if p.x >= 0 else -1) * 1.0 + UP * -0.5 + (-F) * 0.35
    elif st['flow'] == 'part':
        d = R * side * 1.0 + UP * -0.6 + (-F) * 0.25
    elif st['flow'] == 'back':
        d = (-F) * 1.0 + R * side * 0.45 + UP * -0.2
    else:  # pony
        d = PONY_G - p
    return tangent(d, n), side

def grow(st, p0, n, rng):
    """returns list of points of one strand card centre line"""
    vol = st['vol'] + rng.random() * st['layers']
    d, side = root_dir(st, p0, n)
    is_bang = st['bangs'] and bang_zone(p0)
    tip = st['tip'](azimuth(p0)) if st['tip'] else None
    L = st['L'](azimuth(p0), p0.z) if st['L'] else 3.0
    if is_bang:
        kind = st['bangs']
        if kind in ('full', 'seethrough'):
            d = tangent(F * 1.0 + UP * -0.8 + R * (p0.x * 3.0), n)
        elif kind == 'curtain':
            d = tangent(F * 0.7 + UP * -0.7 + R * (1 if p0.x >= 0 else -1) * 0.9, n)
        elif kind == 'swept':
            d = tangent(F * 0.9 + R * -side * 0.2 + R * (1 if p0.x >= st['part'] else -1) * 0.8 + UP * -0.3, n)
        tip = st['bang_tip'] + rng.uniform(-0.009, 0.009) + 0.012 * (abs(p0.x - HC.x) / 0.07) ** 2
        L = 0.2
    elif tip is not None:
        tip += rng.uniform(-0.012, 0.012)
    L *= rng.uniform(0.88, 1.08)
    p = p0 + n * vol * 0.3
    pts = [p.copy()]
    length = 0.0
    step = st['step']
    pony_tail = False
    while length < L:
        if tip is not None and p.z < tip: break
        g = st['grav'] * min(1.0, length / max(st['stiff'], 1e-3))
        if st['flow'] == 'pony' and not is_bang:
            if not pony_tail:
                to_g = PONY_G - p
                if to_g.length < 0.02:
                    pony_tail = True; length = 0.0; L = rng.uniform(0.18, 0.26)
                    d = Vector((rng.uniform(-0.3, 0.3), -FS * 0.45, -1.0)).normalized()
                else:
                    d = (d * 0.5 + to_g.normalized() * 0.5).normalized()
                    g = 0.0
            else:
                g = 1.0
        d = (d + Vector((0, 0, -1)) * g * 0.35).normalized()
        # C-curl / flick near the end
        remaining = (L - length) if tip is None else max(0.0, (p.z - tip) / max(-d.z, 0.3))
        if st['curl'] and remaining < st['curl_len'] and abs(azimuth(p)) > 1.05:
            radial = Vector((p.x - HC.x, p.y - HC.y, 0))
            if radial.length > 1e-6:
                d = (d + (-radial.normalized()) * st['curl'] * 0.25).normalized()
        if st['wave']:
            perp = d.cross(Vector((p - HC)).normalized())
            if perp.length > 1e-6:
                d = (d + perp.normalized() * st['wave'] * 0.12 * math.sin(length * 90 + p0.x * 300)).normalized()
        q = p + d * step
        want0 = vol if not pony_tail else 0.002
        rl, rn, _, _ = BVH.ray_cast(p, d, step + want0)          # never tunnel through the skin
        if rl is not None:
            q = rl + rn * want0 + (d - rn * d.dot(rn)) * 0.3 * step
            d = (d - rn * d.dot(rn)).normalized() if (d - rn * d.dot(rn)).length > 1e-6 else d
        hit, nrm, fi, dist = BVH.find_nearest(q)
        if hit is not None:
            s = (q - hit).dot(nrm)
            want = vol if not pony_tail else 0.0
            hug = (not pony_tail) and (st['hug_all'] or q.z > ZE - 0.025) and (st['flow'] != 'pony' or is_bang)
            if s < want or (hug and s > want + st['slack']):
                q = hit + nrm * (want if s < want else want + st['slack'])
                d = (q - p).normalized() if (q - p).length > 1e-6 else d
        # keep the face clear: only bangs may come down in front of it (and only to their tip)
        rel = q - HC
        zc = (hairline(0.0) + Z_CHIN) / 2 - 0.005; hz = (hairline(0.0) - Z_CHIN) / 2 + 0.02
        u = (q.z - zc) / hz
        if not is_bang and rel.dot(F) > -0.01 and q.z <= zc + 0.01 and abs(q.x - HC.x) < abs(p.x - HC.x):
            q = Vector((p.x, q.y, q.z))                              # below the eyes hair never moves in towards the face
            hitm, nrmm, _, _ = BVH.find_nearest(q)
            if hitm is not None and (q - hitm).dot(nrmm) < vol: q = hitm + nrmm * vol
        if rel.dot(F) > 0.02 and 0.0 < u < 1.0:
            half = 0.082 * math.sqrt(max(0.0, 1 - u * u)) if u > 0 else 0.082 - 0.012 * min(1.0, -u)
            if abs(rel.x) < half and not (is_bang and q.z > tip - 0.004):
                sx = 1.0 if (rel.x if abs(rel.x) > 1e-4 else p0.x - HC.x) >= 0 else -1.0
                q = Vector((HC.x + sx * half, q.y, q.z))
                hit2, nrm2, _, _ = BVH.find_nearest(q)
                if hit2 is not None and (q - hit2).dot(nrm2) < vol:
                    q = hit2 + nrm2 * vol
                d = Vector((sx * 0.15, 0, -1)).normalized()      # fall straight down along the face frame
        pts.append(q.copy())
        length += (q - p).length
        p = q
        if len(pts) > 70: break
    return pts

def card_mesh(st, seed):
    rng = np.random.default_rng(seed)
    random.seed(seed)
    verts, faces, uvs, groups = [], [], [], []
    for p0, n in sample_roots(st['n'], rng):
        if st['bangs'] == 'seethrough' and bang_zone(p0) and rng.random() > st['bang_keep']:
            continue
        pts = grow(st, p0, n, rng)
        if len(pts) < 2: continue
        w = st['width'] * rng.uniform(0.8, 1.25)
        col = int(rng.integers(0, 6))          # which strand column of the atlas
        u0 = 0.25 + col * 0.125; u1 = u0 + 0.12
        total = sum((pts[i + 1] - pts[i]).length for i in range(len(pts) - 1))
        acc = 0.0
        base_i = len(verts)
        for i, q in enumerate(pts):
            if i: acc += (pts[i] - pts[i - 1]).length
            dd = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)])
            dd = dd.normalized() if dd.length > 1e-6 else Vector((0, 0, -1))
            hit, nrm, _, _ = BVH.find_nearest(q)
            out = (q - hit).normalized() if hit is not None and (q - hit).length > 1e-6 else (q - HC).normalized()
            wv = dd.cross(out).normalized() * w * (1.0 - 0.45 * (acc / max(total, 1e-6)))
            verts += [q - wv * 0.5, q + wv * 0.5]
            v = acc / max(total, 1e-6)
            uvs += [(u0, 1 - v * 0.98), (u1, 1 - v * 0.98)]
        for i in range(len(pts) - 1):
            a = base_i + 2 * i
            faces.append((a, a + 1, a + 3, a + 2))
    return verts, faces, uvs

def cap_mesh(st):
    CAP_F = [f for f in SCALP_F if all(capv[v] for v in f.vertices)]
    used = sorted({v for f in CAP_F for v in f.vertices})
    remap = {v: i for i, v in enumerate(used)}
    verts = [Vector(CO[v]) + Vector(NO[v]) * st['cap'] for v in used]
    faces = [tuple(remap[v] for v in f.vertices) for f in CAP_F]
    xs = np.array([v.x for v in verts]); ys = np.array([v.y for v in verts])
    uvs = {}
    for i, v in enumerate(verts):
        uvs[i] = (0.01 + 0.23 * (v.x - xs.min()) / (np.ptp(xs) + 1e-6), 0.02 + 0.96 * (v.y - ys.min()) / (np.ptp(ys) + 1e-6))
    return verts, faces, uvs

def build(name):
    global PONY_G
    st = STYLES[name]
    hit, _, _, _ = BVH.find_nearest(HC + (-F) * 0.12 + UP * -0.035)
    PONY_G = hit + (hit - HC).normalized() * 0.02
    cv, cf, cuv = cap_mesh(st)
    hv, hf, huv = card_mesh(st, abs(hash(name)) % 10000)
    bm = bmesh.new()
    allv = [bm.verts.new(v) for v in cv] + [bm.verts.new(v) for v in hv]
    uvl = bm.loops.layers.uv.new('UVMap')
    for f in cf:
        face = bm.faces.new([allv[i] for i in f])
        for l, i in zip(face.loops, f): l[uvl].uv = cuv[i]
    off = len(cv)
    for f in hf:
        try:
            face = bm.faces.new([allv[off + i] for i in f])
        except ValueError:
            continue
        for l, i in zip(face.loops, f): l[uvl].uv = huv[i]
    # clean mesh
    bm.verts.index_update()
    vco = [v.co[:] for v in bm.verts]; fcs = [[v.index for v in f.verts] for f in bm.faces]
    luv = [l[uvl].uv[:] for f in bm.faces for l in f.loops]
    bm.free()
    me = bpy.data.meshes.new(name); me.from_pydata(vco, [], fcs); me.update()
    uvd = me.uv_layers.new(name='UVMap').data
    for i, uv in enumerate(luv): uvd[i].uv = uv
    ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    vg = ob.vertex_groups.new(name='body'); vg.add(list(range(len(me.vertices))), 1.0, 'REPLACE')
    print(name, 'verts', len(me.vertices), 'faces', len(me.polygons))
    return ob

# ---------------------------------------------------------------- strand atlas (grey value + alpha)
def strand_atlas(seed=3):
    rng = np.random.default_rng(seed)
    lum = np.zeros((TEX, TEX)); alpha = np.zeros((TEX, TEX))
    vv = np.linspace(1, 0, TEX)[:, None]              # image row 0 is v=0 (bottom); v=1 = root at top
    # cap area: dense opaque strands
    cx = int(TEX * 0.245)
    for _ in range(1600):
        x = rng.integers(0, cx); w = 1; b = rng.uniform(0.7, 1.1)
        lum[:, x:x + w] = np.maximum(lum[:, x:x + w], b)
    alpha[:, :cx] = 1.0
    lum[:, :cx] = np.maximum(lum[:, :cx], 0.45) * 0.7
    # card columns: separated strands, tapering tips
    for c in range(6):
        x0 = int(TEX * (0.25 + c * 0.125)); x1 = int(TEX * (0.25 + c * 0.125 + 0.12))
        for _ in range(42 + c * 6):
            x = rng.integers(x0 + 2, x1 - 2); w = rng.integers(1, 3)
            end = rng.uniform(0.0, 0.2)             # tip ends (v from bottom)
            b = rng.uniform(0.75, 1.15)
            col = np.clip((vv - end) / 0.15, 0, 1) * rng.uniform(0.75, 1.0)
            alpha[:, x:x + w] = np.maximum(alpha[:, x:x + w], col)
            lum[:, x:x + w] = np.maximum(lum[:, x:x + w], b * (0.75 + 0.25 * vv))
        # fade in at the root so card starts melt into the layer below
        alpha[:, x0:x1] *= np.clip((1 - vv) / 0.1, 0, 1)
        # soft card edges
        edge = np.clip(np.minimum(np.arange(TEX) - x0, x1 - np.arange(TEX)) / 6.0, 0, 1)
        alpha[:, x0:x1] *= edge[x0:x1][None, :]
    return lum, alpha
LUM, ALPHA = strand_atlas()

def write_color(name, cname, mhclo_txt, objtxt):
    (rgb, gmix) = COLORS[cname]
    vname = '%s_%s' % (name, cname)
    d = os.path.join(DATA, 'alba_hair_' + vname); os.makedirs(d, exist_ok=True)
    rng = np.random.default_rng(len(vname))
    col = np.array(rgb)[None, None, :] * LUM[..., None]
    if gmix:
        mask = rng.random((1, TEX)) < gmix
        greycol = np.array((0.55, 0.54, 0.52))[None, None, :] * LUM[..., None]
        col = np.where(mask[..., None], greycol, col)
    rgba = np.concatenate([np.clip(col, 0, 1), ALPHA[..., None]], 2)[::-1].astype(np.float32)
    img = bpy.data.images.new(vname, TEX, TEX, alpha=True)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = os.path.join(d, 'alba_hair_%s_diffuse.png' % vname); img.file_format = 'PNG'; img.save()
    bpy.data.images.remove(img)
    with open(os.path.join(d, 'alba_hair_%s.mhmat' % vname), 'w', encoding='utf8') as fh:
        fh.write('# CC0 - Alba PC\nname alba_hair_%s\ndiffuseColor 1.0 1.0 1.0\nspecularColor 0.25 0.25 0.25\nshininess 0.6\n'
                 'opacity 1.0\ntransparent True\nalphaToCoverage True\nbackfaceCull False\ncastShadows True\nreceiveShadows True\n'
                 'diffuseTexture alba_hair_%s_diffuse.png\n' % (vname, vname))
    t = mhclo_txt.replace('name alba_hair_%s\n' % name, 'name alba_hair_%s\n' % vname)
    t = t.replace('obj_file alba_hair_%s.obj' % name, 'obj_file alba_hair_%s.obj\nmaterial alba_hair_%s.mhmat' % (vname, vname))
    t = re.sub(r'uuid [0-9a-f-]+', 'uuid ' + str(uuid.uuid4()), t)
    t = t.replace('basemesh hm08\n', 'basemesh hm08\ntag Hair\n')
    open(os.path.join(d, 'alba_hair_%s.mhclo' % vname), 'w', encoding='utf8').write(t)
    open(os.path.join(d, 'alba_hair_%s.obj' % vname), 'w', encoding='utf8').write(objtxt)
    print('WROTE', vname)

def make(name):
    ob = build(name)
    mh = ClothesService.create_mhclo_from_clothes_matching(base, ob, properties_dict={'name': 'alba_hair_' + name})
    mh.uuid = str(uuid.uuid4()); mh.zdepth = 70; mh.author = 'Alba PC'; mh.license = 'CC0'
    tmpdir = os.path.join(DATA, '_alba_tmp'); os.makedirs(tmpdir, exist_ok=True)
    tmp = os.path.join(tmpdir, 'alba_hair_%s.mhclo' % name)
    mh.write_mhclo(tmp, also_export_mhmat=False, also_export_obj=True, reference_scale=ClothesService.get_reference_scale(base))
    txt = open(tmp, encoding='utf8').read(); objtxt = open(tmp.replace('.mhclo', '.obj'), encoding='utf8').read()
    for c in STYLE_COLORS[name]:
        write_color(name, c, txt, objtxt)
    bpy.data.objects.remove(ob)

only = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
for name in STYLES:
    if only and name not in only: continue
    make(name)
print('DONE')
