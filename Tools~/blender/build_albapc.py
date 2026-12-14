# Alba PC - Korean PC cafe preview scene (Blender 5.x, run headless)
# usage: blender -b -P build_albapc.py -- <outdir> <preview|final>
import bpy, bmesh, math, random, sys, os
from mathutils import Vector, Euler

argv = sys.argv[sys.argv.index('--') + 1:]
OUT = argv[0]
MODE = argv[1] if len(argv) > 1 else 'preview'
os.makedirs(OUT, exist_ok=True)
random.seed(7)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = 'PCBang'
FONT = bpy.data.fonts.load('C:/Windows/Fonts/malgunbd.ttf')

# ------------------------------------------------------------------ helpers
def coll_new(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent if parent else scene.collection).children.link(c)
    return c

def get_bsdf(m):
    if m.node_tree is None:
        try: m.use_nodes = True
        except Exception: pass
    return next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')

def mat(name, color, rough=0.5, metal=0.0, emit=None, estr=0.0, trans=0.0, ior=1.45, coat=0.0):
    m = bpy.data.materials.new(name)
    b = get_bsdf(m)
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    if emit:
        b.inputs['Emission Color'].default_value = (*emit, 1)
        b.inputs['Emission Strength'].default_value = estr
    if trans:
        b.inputs['Transmission Weight'].default_value = trans
        b.inputs['IOR'].default_value = ior
    if coat:
        b.inputs['Coat Weight'].default_value = coat
    return m

def finish(ob, coll, m):
    coll.objects.link(ob)
    if m is not None:
        ob.data.materials.append(m)
    return ob

def mesh_from_bm(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    return me

def smooth(ob):
    for p in ob.data.polygons: p.use_smooth = True

def box(name, size, loc, coll, m, bevel=0.0, seg=3, rot=(0, 0, 0), sub=0, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    ob = bpy.data.objects.new(name, mesh_from_bm(name, bm))
    finish(ob, coll, m)
    ob.location = loc; ob.rotation_euler = rot
    if parent: ob.parent = parent
    if bevel > 0:
        md = ob.modifiers.new('bev', 'BEVEL'); md.width = bevel; md.segments = seg
        md.limit_method = 'NONE'
        if sub == 0:
            md.harden_normals = True
        smooth(ob)
    if sub:
        s = ob.modifiers.new('sub', 'SUBSURF'); s.levels = sub; s.render_levels = sub
        smooth(ob)
    return ob

def cyl(name, r, depth, loc, coll, m, rot=(0, 0, 0), seg=32, bevel=0.0, r2=None, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg,
                          radius1=r, radius2=(r if r2 is None else r2), depth=depth)
    ob = bpy.data.objects.new(name, mesh_from_bm(name, bm))
    finish(ob, coll, m)
    ob.location = loc; ob.rotation_euler = rot
    if parent: ob.parent = parent
    for p in ob.data.polygons:
        p.use_smooth = abs(p.normal.z) < 0.5
    if bevel > 0:
        md = ob.modifiers.new('bev', 'BEVEL'); md.width = bevel; md.segments = 2
        md.limit_method = 'ANGLE'; md.harden_normals = True
    return ob

def sphere(name, scale, loc, coll, m, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
    bmesh.ops.scale(bm, vec=scale, verts=bm.verts)
    ob = bpy.data.objects.new(name, mesh_from_bm(name, bm))
    finish(ob, coll, m); smooth(ob)
    ob.location = loc
    if parent: ob.parent = parent
    return ob

def quad(name, pts, coll, m):
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in pts]
    bm.faces.new(vs)
    ob = bpy.data.objects.new(name, mesh_from_bm(name, bm))
    return finish(ob, coll, m)

def tube(name, pts, radius, coll, m, closed=True, parent=None):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'
    sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
    for p, co in zip(sp.points, pts): p.co = (*co, 1)
    sp.use_cyclic_u = closed; sp.use_smooth = True
    cu.bevel_depth = radius; cu.bevel_resolution = 3
    ob = bpy.data.objects.new(name, cu)
    finish(ob, coll, m)
    if parent: ob.parent = parent
    return ob

def rrect(w, h, r, n=6):
    pts = []
    for cx, cy, a0 in ((w/2-r, h/2-r, 0), (-w/2+r, h/2-r, 90), (-w/2+r, -h/2+r, 180), (w/2-r, -h/2+r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts

def text(name, body, size, loc, rot, coll, m, align='CENTER', extrude=0.004):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = body; cu.font = FONT; cu.size = size
    cu.align_x = align; cu.align_y = 'CENTER'; cu.extrude = extrude
    ob = bpy.data.objects.new(name, cu)
    finish(ob, coll, m)
    ob.location = loc; ob.rotation_euler = rot
    return ob

def empty(name, coll, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    coll.objects.link(e); e.location = loc; e.rotation_euler = rot
    if parent: e.parent = parent
    return e

def inst(name, src, coll, loc, rotz=0.0):
    e = bpy.data.objects.new(name, None)
    e.instance_type = 'COLLECTION'; e.instance_collection = src
    e.location = loc; e.rotation_euler = (0, 0, rotz)
    coll.objects.link(e)
    return e

def look_rot(src, dst):
    return (Vector(dst) - Vector(src)).to_track_quat('-Z', 'Y').to_euler()

# ------------------------------------------------------------------ materials
M = {}
M['leather'] = mat('Leather', (0.012, 0.012, 0.014), 0.42)
b = get_bsdf(M['leather']); nt = M['leather'].node_tree
vor = nt.nodes.new('ShaderNodeTexVoronoi'); vor.inputs['Scale'].default_value = 260
bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 0.12; bump.inputs['Distance'].default_value = 0.0008
nt.links.new(vor.outputs['Distance'], bump.inputs['Height']); nt.links.new(bump.outputs['Normal'], b.inputs['Normal'])
M['piping'] = mat('Piping', (0.85, 0.85, 0.85), 0.45)
M['blackplastic'] = mat('BlackPlastic', (0.015, 0.015, 0.016), 0.45)
M['chrome'] = mat('Chrome', (0.8, 0.8, 0.82), 0.15, metal=1.0)
M['whiteplastic'] = mat('WhitePlastic', (0.82, 0.82, 0.8), 0.32)
M['deskblack'] = mat('DeskTop', (0.02, 0.02, 0.022), 0.28)
M['wood'] = mat('WoodEdge', (0.32, 0.17, 0.08), 0.5)
M['acrylic'] = mat('Acrylic', (0.95, 0.97, 0.97), 0.03, trans=1.0, ior=1.49)
M['alu'] = mat('Aluminium', (0.6, 0.6, 0.62), 0.3, metal=1.0)
M['red'] = mat('RedAccent', (0.55, 0.02, 0.02), 0.4)
M['keywhite'] = mat('KeyWhite', (0.85, 0.85, 0.85), 0.5)
M['keyred'] = mat('KeyRed', (0.7, 0.04, 0.05), 0.5)
M['ledwhite'] = mat('LEDWhite', (1, 1, 1), 0.5, emit=(1.0, 0.97, 0.92), estr=12)
M['ledcyan'] = mat('LEDCyan', (0, 0, 0), 0.5, emit=(0.1, 0.6, 1.0), estr=6)
M['signwhite'] = mat('SignWhite', (0.9, 0.9, 0.9), 0.4, emit=(1, 1, 1), estr=4)
M['signblack'] = mat('SignBlack', (0.01, 0.01, 0.01), 0.4)
M['ceiling'] = mat('Ceiling', (0.035, 0.035, 0.038), 0.85)
M['duct'] = mat('Duct', (0.09, 0.09, 0.095), 0.55, metal=0.6)
M['darkwall'] = mat('DarkWall', (0.07, 0.07, 0.075), 0.6)
M['green'] = mat('ExitGreen', (0, 0, 0), 0.5, emit=(0.1, 1.0, 0.3), estr=6)
M['yellow'] = mat('KioskYellow', (0.95, 0.68, 0.02), 0.35)
M['shelfwhite'] = mat('ShelfWhite', (0.85, 0.85, 0.85), 0.4)

def mat_mat():
    m = mat('DeskMat', (0.5, 0.03, 0.03), 0.7)
    b = get_bsdf(m); nt = m.node_tree
    tc = nt.nodes.new('ShaderNodeTexCoord')
    wave = nt.nodes.new('ShaderNodeTexWave'); wave.inputs['Scale'].default_value = 4.0
    wave.bands_direction = 'DIAGONAL'
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.45, 0.02, 0.02, 1); ramp.color_ramp.elements[1].color = (0.06, 0.02, 0.03, 1)
    ramp.color_ramp.elements[0].position = 0.55; ramp.color_ramp.elements[1].position = 0.6
    nt.links.new(tc.outputs['Object'], wave.inputs['Vector']); nt.links.new(wave.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], b.inputs['Base Color'])
    return m
M['deskmat'] = mat_mat()

# ---- vintage Taegukgi mouse pad texture (drawn with numpy, official proportions) ----
import numpy as np
def vnoise(h, w, cell, rng):
    gh, gw = h // cell + 2, w // cell + 2
    g = rng.random((gh, gw))
    ys = np.arange(h) / cell; xs = np.arange(w) / cell
    y0 = ys.astype(int); x0 = xs.astype(int)
    fy = ys - y0; fx = xs - x0
    fy = fy * fy * (3 - 2 * fy); fx = fx * fx * (3 - 2 * fx)
    a = g[y0][:, x0]; b = g[y0][:, x0 + 1]; c_ = g[y0 + 1][:, x0]; d = g[y0 + 1][:, x0 + 1]
    top = a + (b - a) * fx[None, :]; bot = c_ + (d - c_) * fx[None, :]
    return top + (bot - top) * fy[:, None]

def make_flag_pad(path, W=2000, H=800):
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # flag units: pad height = 2 units (official flag height), origin at centre, y up
    s = 2.0 / H
    X = (xx - W / 2) * s; Y = (yy - H / 2) * s
    n = sum(wt * vnoise(H, W, cell, rng) for cell, wt in ((320, 0.35), (120, 0.25), (45, 0.2), (14, 0.12), (4, 0.08)))
    # parchment background with dark burnt corners (darker on the left like the reference)
    vign = np.sqrt((X / 2.6) ** 2 + (Y / 1.15) ** 2)
    burn = np.clip((vign - 0.55) * 1.6 + (n - 0.5) * 1.4 - (X + 2.5) * -0.05, 0, 1)
    burn = np.clip(burn + np.clip(-X - 1.3, 0, 1) * 0.6 * (n + 0.3), 0, 1)
    paper = np.array([0.84, 0.72, 0.55]); dark = np.array([0.16, 0.11, 0.07])
    col = paper[None, None] * (1 - burn[..., None]) + dark[None, None] * burn[..., None]
    col *= (0.85 + 0.3 * n)[..., None]
    # taegeuk (diameter 1 unit), split along the geon-gon diagonal; red head toward geon (upper-left)
    d = np.array([-3.0, 2.0]); d /= np.linalg.norm(d)
    nrm = np.array([d[1], -d[0]])
    if nrm[1] < 0: nrm = -nrm
    R = 0.5
    inside = X ** 2 + Y ** 2 <= R ** 2
    red_c = (X - d[0] * R / 2) ** 2 + (Y - d[1] * R / 2) ** 2 <= (R / 2) ** 2
    blu_c = (X + d[0] * R / 2) ** 2 + (Y + d[1] * R / 2) ** 2 <= (R / 2) ** 2
    upper = X * nrm[0] + Y * nrm[1] > 0
    red = inside & (red_c | (upper & ~blu_c))
    blue = inside & ~red
    RED = np.array([0.72, 0.13, 0.15]); BLUE = np.array([0.13, 0.2, 0.42]); BLK = np.array([0.05, 0.045, 0.04])
    wear = (0.78 + 0.35 * n)[..., None]
    col[red] = (RED[None] * wear[red]); col[blue] = (BLUE[None] * wear[blue])
    # trigrams: bars 1/2 long, 1/12 thick, 1/24 apart; inner edge 3/4 from centre; spread wider on the pad
    D = 1.0; L = D / 2; t = D / 12; gap = D / 24
    spread = 1.45
    def trigram(direction, pattern):
        u = np.array(direction, float); u /= np.linalg.norm(u)
        v = np.array([-u[1], u[0]])
        dist = 0.75 * D * spread
        mask = np.zeros_like(X, dtype=bool)
        for i, solid in enumerate(pattern):
            r0 = dist + i * (t + gap)
            a = (X * u[0] + Y * u[1]) - r0
            b = X * v[0] + Y * v[1]
            bar = (a >= 0) & (a <= t) & (np.abs(b) <= L / 2)
            if not solid: bar &= np.abs(b) >= gap / 2
            mask |= bar
        return mask
    tri = (trigram((-3, 2), (1, 1, 1)) | trigram((3, -2), (0, 0, 0)) |
           trigram((3, 2), (0, 1, 0)) | trigram((-3, -2), (1, 0, 1)))
    col[tri] = BLK[None] * wear[tri]
    # scuffs: lighten specks everywhere
    speck = vnoise(H, W, 2, rng) > 0.93
    col[speck] = col[speck] * 0.6 + 0.4 * paper
    # stitched black border
    bw = 10
    col[:bw] = col[-bw:] = 0.02; col[:, :bw] = col[:, -bw:] = 0.02
    img = bpy.data.images.new('TaegukgiPad', W, H, alpha=False)
    rgba = np.concatenate([np.clip(col, 0, 1), np.ones((H, W, 1))], axis=2).astype(np.float32)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = path; img.file_format = 'PNG'; img.save()
    img.pack()
    return img

def pad_mat():
    img = make_flag_pad(os.path.join(OUT, 'taegukgi_pad.png'))
    m = mat('FlagPad', (1, 1, 1), 0.75)
    b = get_bsdf(m); nt = m.node_tree
    tc = nt.nodes.new('ShaderNodeTexCoord'); sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    inv = nt.nodes.new('ShaderNodeMath'); inv.operation = 'SUBTRACT'; inv.inputs[0].default_value = 1.0
    nt.links.new(sep.outputs['Y'], inv.inputs[1])
    comb = nt.nodes.new('ShaderNodeCombineXYZ')
    nt.links.new(inv.outputs[0], comb.inputs[0]); nt.links.new(sep.outputs['X'], comb.inputs[1])
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = img; tex.interpolation = 'Cubic'
    nt.links.new(comb.outputs[0], tex.inputs['Vector']); nt.links.new(tex.outputs['Color'], b.inputs['Base Color'])
    return m
M['flagpad'] = pad_mat()

# per-seat RGB colour (Object Info random -> constant palette)
def rgb_mat(name, strength):
    m = mat(name, (0.02, 0.02, 0.02), 0.3)
    b = get_bsdf(m); nt = m.node_tree
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.color_ramp.interpolation = 'CONSTANT'
    pal = [(0.55, 0.08, 1.0), (0.05, 0.65, 1.0), (1.0, 0.08, 0.55), (1.0, 1.0, 1.0), (1.0, 0.55, 0.08), (0.1, 1.0, 0.45)]
    els = ramp.color_ramp.elements
    els[0].position = 0.0; els[0].color = (*pal[0], 1)
    els[1].position = 1 / 6; els[1].color = (*pal[1], 1)
    for i in range(2, 6):
        e = els.new(i / 6); e.color = (*pal[i], 1)
    nt.links.new(oi.outputs['Random'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], b.inputs['Emission Color'])
    b.inputs['Emission Strength'].default_value = strength
    return m
M['rgb'] = rgb_mat('RGB', 9)
M['rgbsoft'] = rgb_mat('RGBSoft', 2.5)
M['gunmetal'] = mat('Gunmetal', (0.32, 0.33, 0.35), 0.32, metal=0.85)
M['smokeglass'] = mat('SmokedGlass', (0.75, 0.75, 0.8), 0.02, trans=1.0, ior=1.5)
M['pcb'] = mat('PCB', (0.025, 0.025, 0.03), 0.4)
M['heatsink'] = mat('Heatsink', (0.7, 0.7, 0.72), 0.3, metal=1.0)

def tile_mat(name, axes, w, h, c1, c2, mortar, msize, rough, rough_mortar, veins=False):
    m = mat(name, c1, rough)
    b = get_bsdf(m); nt = m.node_tree
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ'); comb = nt.nodes.new('ShaderNodeCombineXYZ')
    nt.links.new(tc.outputs['Object'], sep.inputs[0])
    nt.links.new(sep.outputs[axes[0]], comb.inputs[0]); nt.links.new(sep.outputs[axes[1]], comb.inputs[1])
    br = nt.nodes.new('ShaderNodeTexBrick')
    br.offset = 0.0; br.offset_frequency = 1
    br.inputs['Scale'].default_value = 1.0
    br.inputs['Brick Width'].default_value = w; br.inputs['Row Height'].default_value = h
    br.inputs['Mortar Size'].default_value = msize; br.inputs['Mortar Smooth'].default_value = 0.2
    br.inputs['Color1'].default_value = (*c1, 1); br.inputs['Color2'].default_value = (*c2, 1)
    br.inputs['Mortar'].default_value = (*mortar, 1)
    br.inputs['Bias'].default_value = 0.0
    nt.links.new(comb.outputs[0], br.inputs['Vector'])
    col_out = br.outputs['Color']
    if veins:
        noise = nt.nodes.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 1.5
        noise.inputs['Detail'].default_value = 12; noise.inputs['Distortion'].default_value = 4
        nt.links.new(comb.outputs[0], noise.inputs['Vector'])
        sub = nt.nodes.new('ShaderNodeMath'); sub.operation = 'SUBTRACT'; sub.inputs[1].default_value = 0.5
        ab = nt.nodes.new('ShaderNodeMath'); ab.operation = 'ABSOLUTE'
        nt.links.new(noise.outputs['Fac'], sub.inputs[0]); nt.links.new(sub.outputs[0], ab.inputs[0])
        vr = nt.nodes.new('ShaderNodeValToRGB')
        vr.color_ramp.elements[0].position = 0.0; vr.color_ramp.elements[0].color = (0.72, 0.72, 0.74, 1)
        vr.color_ramp.elements[1].position = 0.012; vr.color_ramp.elements[1].color = (1, 1, 1, 1)
        nt.links.new(ab.outputs[0], vr.inputs['Fac'])
        mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        nt.links.new(br.outputs['Color'], mix.inputs['A']); nt.links.new(vr.outputs['Color'], mix.inputs['B'])
        col_out = mix.outputs['Result']
    nt.links.new(col_out, b.inputs['Base Color'])
    # roughness: tile vs mortar plus slight noise
    rn = nt.nodes.new('ShaderNodeTexNoise'); rn.inputs['Scale'].default_value = 2.0
    nt.links.new(comb.outputs[0], rn.inputs['Vector'])
    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['To Min'].default_value = rough * 0.7; mr.inputs['To Max'].default_value = rough * 1.5
    nt.links.new(rn.outputs['Fac'], mr.inputs['Value'])
    mix2 = nt.nodes.new('ShaderNodeMix'); mix2.data_type = 'FLOAT'
    nt.links.new(br.outputs['Fac'], mix2.inputs['Factor'])
    nt.links.new(mr.outputs['Result'], mix2.inputs['A']); mix2.inputs['B'].default_value = rough_mortar
    nt.links.new(mix2.outputs['Result'], b.inputs['Roughness'])
    return m

M['floor'] = tile_mat('FloorTile', ('X', 'Y'), 0.6, 0.6, (0.055, 0.055, 0.06), (0.07, 0.07, 0.075), (0.11, 0.11, 0.11), 0.004, 0.16, 0.8)
M['wallY'] = tile_mat('WallPanelYZ', ('Y', 'Z'), 1.2, 0.6, (0.82, 0.82, 0.83), (0.78, 0.78, 0.8), (0.35, 0.35, 0.35), 0.002, 0.1, 0.5, veins=True)
M['wallX'] = tile_mat('WallPanelXZ', ('X', 'Z'), 1.2, 0.6, (0.82, 0.82, 0.83), (0.78, 0.78, 0.8), (0.35, 0.35, 0.35), 0.002, 0.1, 0.5, veins=True)

def screen_mat():
    m = bpy.data.materials.new('Screen')
    get_bsdf(m)
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.type != 'OUTPUT_MATERIAL': nt.nodes.remove(n)
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    off = nt.nodes.new('ShaderNodeBsdfPrincipled')
    off.inputs['Base Color'].default_value = (0.004, 0.004, 0.005, 1); off.inputs['Roughness'].default_value = 0.06
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ'); nt.links.new(tc.outputs['Object'], sep.inputs[0])
    wave = nt.nodes.new('ShaderNodeTexNoise'); wave.inputs['Scale'].default_value = 3
    nt.links.new(tc.outputs['Object'], wave.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.01, 0.06, 0.35, 1); ramp.color_ramp.elements[1].color = (0.08, 0.4, 0.85, 1)
    nt.links.new(wave.outputs['Fac'], ramp.inputs['Fac'])
    em = nt.nodes.new('ShaderNodeEmission'); em.inputs['Strength'].default_value = 1.6
    nt.links.new(ramp.outputs['Color'], em.inputs['Color'])
    gl = nt.nodes.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.05
    gl.inputs['Color'].default_value = (0.04, 0.04, 0.04, 1)
    add = nt.nodes.new('ShaderNodeAddShader')
    nt.links.new(em.outputs[0], add.inputs[0]); nt.links.new(gl.outputs[0], add.inputs[1])
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    gt = nt.nodes.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = 0.72
    nt.links.new(oi.outputs['Random'], gt.inputs[0])
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(gt.outputs[0], mix.inputs['Fac'])
    nt.links.new(off.outputs[0], mix.inputs[1]); nt.links.new(add.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs['Surface'])
    return m
M['screen'] = screen_mat()

def emissive_screen(name, color, strength):
    m = mat(name, (0.02, 0.02, 0.02), 0.1, emit=color, estr=strength)
    return m
M['kioskscreen'] = emissive_screen('KioskScreen', (0.15, 0.45, 1.0), 2.5)
M['tvscreen'] = emissive_screen('TVScreen', (0.05, 0.12, 0.3), 0.6)

# ------------------------------------------------------------------ asset collections
ASSETS = coll_new('ASSETS')

# ---- Chair (origin: floor under seat centre, sitter faces +X) ----
C_CHAIR = coll_new('Chair', ASSETS)
c = C_CHAIR
for i in range(5):
    a = math.radians(72 * i + 18)
    box('leg%d' % i, (0.32, 0.05, 0.035), (0.15 * math.cos(a), 0.15 * math.sin(a), 0.085), c, M['blackplastic'], bevel=0.008, rot=(0, -0.08, a))
    cx, cy = 0.31 * math.cos(a), 0.31 * math.sin(a)
    cyl('caster%d' % i, 0.03, 0.028, (cx, cy, 0.032), c, M['blackplastic'], rot=(math.pi / 2, 0, a + math.pi / 2), seg=20)
    box('casterfork%d' % i, (0.035, 0.04, 0.05), (cx * 0.97, cy * 0.97, 0.07), c, M['blackplastic'], bevel=0.006)
cyl('gas_cover', 0.03, 0.26, (0, 0, 0.22), c, M['blackplastic'], seg=24)
cyl('gas_chrome', 0.019, 0.12, (0, 0, 0.39), c, M['chrome'], seg=24)
box('mechanism', (0.26, 0.24, 0.045), (0, 0, 0.44), c, M['blackplastic'], bevel=0.01)
box('seat', (0.5, 0.52, 0.1), (0, 0, 0.5), c, M['leather'], bevel=0.035, seg=3, sub=1)
for s in (-1, 1):
    box('seatbolster%d' % s, (0.48, 0.07, 0.07), (0, s * 0.235, 0.56), c, M['leather'], bevel=0.028, sub=1)
    box('armpost%d' % s, (0.05, 0.035, 0.22), (-0.03, s * 0.3, 0.6), c, M['blackplastic'], bevel=0.01)
    box('armpad%d' % s, (0.26, 0.085, 0.035), (0.0, s * 0.3, 0.725), c, M['blackplastic'], bevel=0.014)
tube('seatpiping', [(x, y, 0.553) for x, y in rrect(0.46, 0.5, 0.06)], 0.006, c, M['piping'])
piv = empty('back_pivot', c, loc=(-0.23, 0, 0.5), rot=(0, -0.2, 0))
# racing-style backrest: width profile w(z), concave front (side wings come forward)
BACK_H = 0.88
def back_w(z):
    t = z / BACK_H
    keys = [(0.0, 0.40), (0.12, 0.50), (0.45, 0.54), (0.66, 0.44), (0.72, 0.30), (0.78, 0.31), (0.86, 0.33), (1.0, 0.30)]
    for (t0, w0), (t1, w1) in zip(keys, keys[1:]):
        if t <= t1:
            u = (t - t0) / (t1 - t0); u = u * u * (3 - 2 * u)
            return w0 + (w1 - w0) * u
    return keys[-1][1]
NZ, NY, THK = 28, 12, 0.09
def back_front(y, z):
    w = back_w(z)
    wing = 0.075 if z < 0.6 * BACK_H else 0.03
    return wing * (2 * y / w) ** 4
bm = bmesh.new()
grid = []
for iz in range(NZ + 1):
    z = BACK_H * iz / NZ
    w = back_w(z)
    row = []
    for iy in range(NY + 1):
        y = -w / 2 + w * iy / NY
        row.append(bm.verts.new((back_front(y, z), y, z)))
    grid.append(row)
for iz in range(NZ):
    for iy in range(NY):
        bm.faces.new((grid[iz][iy], grid[iz][iy + 1], grid[iz + 1][iy + 1], grid[iz + 1][iy]))
bob = bpy.data.objects.new('back', mesh_from_bm('back', bm)); finish(bob, c, M['leather']); smooth(bob)
bob.parent = piv; bob.location = (0, 0, 0.03)
so = bob.modifiers.new('solid', 'SOLIDIFY'); so.thickness = THK; so.offset = -1; so.use_even_offset = True
ss = bob.modifiers.new('sub', 'SUBSURF'); ss.levels = 1; ss.render_levels = 2
# piping along the outline, front and back edges
def outline(xoff, inset=0.0):
    pts = []
    zs = [BACK_H * i / 40 for i in range(41)]
    for z in zs: pts.append((z, back_w(z) / 2 - inset))
    right = [(back_front(y, z) + xoff, y, z + 0.03) for z, y in pts]
    left = [(back_front(-y, z) + xoff, -y, z + 0.03) for z, y in reversed(pts)]
    return right + left
tube('backpipe_f', outline(0.006, 0.03), 0.006, c, M['piping'], parent=piv)
tube('backpipe_b', outline(-THK - 0.004, 0.03), 0.006, c, M['piping'], parent=piv)
# inner stitched panel line (front)
inner = [(back_front(y, z) + 0.006, y, z + 0.03) for y, z in [(y * 0.62, z) for y, z in rrect(0.30, 0.48, 0.06)]]
inner = [(back_front(y, 0.34 + z) + 0.007, y, 0.34 + z + 0.03) for y, z in rrect(0.28, 0.46, 0.06)]
tube('backpanel', inner, 0.004, c, M['piping'], parent=piv)
box('headpillow', (0.06, 0.24, 0.12), (0.045, 0, 0.74), c, M['leather'], bevel=0.035, sub=1, parent=piv)
box('lumbar', (0.06, 0.28, 0.12), (0.05, 0, 0.2), c, M['leather'], bevel=0.035, sub=1, parent=piv)
text('chairlogo', 'ALBA', 0.06, (-THK - 0.003, 0, 0.62), (math.pi / 2, 0, -math.pi / 2), c, M['piping'], extrude=0.001).parent = piv

# ---- Monitor (origin: desk surface, screen faces -X) ----
C_MON = coll_new('Monitor', ASSETS); c = C_MON
box('mbase', (0.2, 0.26, 0.012), (0.02, 0, 0.006), c, M['whiteplastic'], bevel=0.005)
box('mneck', (0.03, 0.07, 0.3), (0.05, 0, 0.16), c, M['whiteplastic'], bevel=0.008, rot=(0, -0.12, 0))
box('mpanel', (0.026, 0.62, 0.37), (0.0, 0, 0.37), c, M['whiteplastic'], bevel=0.006)
box('mhump', (0.05, 0.26, 0.2), (0.03, 0, 0.36), c, M['whiteplastic'], bevel=0.02)
box('mbezel', (0.003, 0.612, 0.36), (-0.0135, 0, 0.372), c, M['blackplastic'])
box('mscreen', (0.002, 0.598, 0.335), (-0.0152, 0, 0.379), c, M['screen'])

# ---- Keyboard ----
C_KB = coll_new('Keyboard', ASSETS); c = C_KB
box('kbbase', (0.14, 0.44, 0.016), (0, 0, 0.008), c, M['whiteplastic'], bevel=0.004)
k = box('keys', (0.017, 0.017, 0.009), (-0.048, -0.184, 0.02), c, M['keywhite'], bevel=0.0025, seg=2)
a1 = k.modifiers.new('arrY', 'ARRAY'); a1.count = 18; a1.relative_offset_displace = (0, 1.2, 0)
a2 = k.modifiers.new('arrX', 'ARRAY'); a2.count = 4; a2.relative_offset_displace = (1.2, 0, 0)
k2 = box('fnkeys', (0.017, 0.017, 0.009), (0.052, -0.184, 0.02), c, M['keyred'], bevel=0.0025, seg=2)
a3 = k2.modifiers.new('arrY', 'ARRAY'); a3.count = 18; a3.relative_offset_displace = (0, 1.2, 0)

# ---- Mouse ----
C_MS = coll_new('Mouse', ASSETS); c = C_MS
sphere('mouse', (0.06, 0.034, 0.022), (0, 0, 0.01), c, M['blackplastic'])
box('mouseled', (0.03, 0.003, 0.004), (-0.035, 0, 0.012), c, M['red'])

# ---- Headset (origin: hook point) ----
C_HS = coll_new('Headset', ASSETS); c = C_HS
arc = [(0, 0.088 * math.cos(math.radians(a)), -0.095 + 0.088 * math.sin(math.radians(a))) for a in range(0, 181, 6)]
tube('band', arc, 0.011, c, M['blackplastic'], closed=False)
tube('bandred', [(0.0, y * 0.93, -0.095 + (z + 0.095) * 0.93) for _, y, z in arc[5:-5]], 0.008, c, M['red'], closed=False)
for s in (-1, 1):
    cyl('cup%d' % s, 0.048, 0.04, (0, s * 0.095, -0.115), c, M['blackplastic'], rot=(math.pi / 2, 0, 0), bevel=0.008)
    cyl('cupring%d' % s, 0.05, 0.008, (0, s * 0.112, -0.115), c, M['red'], rot=(math.pi / 2, 0, 0))
    cyl('cuppad%d' % s, 0.044, 0.02, (0, s * 0.072, -0.115), c, M['leather'], rot=(math.pi / 2, 0, 0), bevel=0.008)

# ---- Gaming PC case: angular frame, tempered glass side facing -X, front at +Y ----
C_PC = coll_new('PCCase', ASSETS); c = C_PC
def prism(name, pts, x0, x1, coll, m, bevel=0.0):
    bm = bmesh.new()
    vs = [bm.verts.new((x0, y, z)) for y, z in pts]
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    nv = [e for e in ext['geom'] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, vec=(x1 - x0, 0, 0), verts=nv)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = bpy.data.objects.new(name, mesh_from_bm(name, bm)); finish(ob, coll, m)
    if bevel:
        md = ob.modifiers.new('bev', 'BEVEL'); md.width = bevel; md.segments = 2
        md.limit_method = 'ANGLE'; md.harden_normals = True; smooth(ob)
    return ob
def strip(name, p, q, x, wx, th, coll, m, inset=0.0):
    p, q = Vector((0, *p)), Vector((0, *q))
    dvec = q - p; l = dvec.length; a = math.atan2(dvec.z, dvec.y)
    mid = (p + q) / 2
    nrm = Vector((0, -math.sin(a), math.cos(a)))  # left normal of the edge
    mid = mid + nrm * inset
    return box(name, (wx, l + th, th), (x, mid.y, mid.z), coll, m, rot=(a, 0, 0))
PW = 0.22
PROF = [(-0.215, 0.04), (0.2, 0.04), (0.235, 0.1), (0.235, 0.3), (0.1, 0.47), (-0.215, 0.47)]
prism('sidepanel', PROF, PW / 2 - 0.012, PW / 2, c, M['gunmetal'], bevel=0.004)
prism('innertray', PROF, PW / 2 - 0.016, PW / 2 - 0.012, c, M['pcb'])
for i in range(len(PROF)):
    p, q = PROF[i], PROF[(i + 1) % len(PROF)]
    strip('shell%d' % i, p, q, 0.0, PW, 0.02, c, M['gunmetal'], inset=-0.01)
prism('glass', PROF, -PW / 2 - 0.004, -PW / 2, c, M['smokeglass'])
# glass-side frame edges
for i in range(len(PROF)):
    p, q = PROF[i], PROF[(i + 1) % len(PROF)]
    strip('glassframe%d' % i, p, q, -PW / 2 + 0.004, 0.016, 0.014, c, M['gunmetal'], inset=-0.004)
# infinity-mirror light strips on the front edges (stacked, fading inward)
for k, (inset, mm) in enumerate(((0.012, M['rgb']), (0.026, M['rgbsoft']), (0.04, M['rgbsoft']))):
    for (p, q) in ((PROF[2], PROF[3]), (PROF[3], PROF[4])):
        strip('infinity%d' % k, p, q, -PW / 2 + 0.006, 0.004, 0.005, c, mm, inset=inset)
# top fins (angled blades on both sides)
for xf in (-PW / 2 + 0.006, PW / 2 - 0.006):
    prism('fin1', [(0.11, 0.465), (-0.04, 0.525), (-0.07, 0.465)], xf - 0.004, xf + 0.004, c, M['gunmetal'], bevel=0.002)
    prism('fin2', [(-0.07, 0.465), (-0.2, 0.515), (-0.215, 0.465)], xf - 0.004, xf + 0.004, c, M['gunmetal'], bevel=0.002)
# feet
for yf in (-0.15, 0.15):
    prism('foot', [(yf - 0.05, 0.0), (yf + 0.05, 0.0), (yf + 0.03, 0.04), (yf - 0.03, 0.04)], -PW / 2 + 0.01, PW / 2 - 0.01, c, M['gunmetal'])
# interior: motherboard, cooler, RAM, GPU, PSU shroud, fans
box('mobo', (0.004, 0.24, 0.25), (PW / 2 - 0.02, -0.06, 0.3), c, M['pcb'])
box('mobo_vrm', (0.02, 0.18, 0.03), (PW / 2 - 0.035, -0.07, 0.41), c, M['heatsink'], bevel=0.003)
box('cooler', (0.06, 0.08, 0.08), (PW / 2 - 0.055, -0.07, 0.33), c, M['heatsink'], bevel=0.004)
cyl('coolertop', 0.032, 0.006, (PW / 2 - 0.088, -0.07, 0.33), c, M['rgb'], rot=(0, math.pi / 2, 0))
for i in range(4):
    box('ram%d' % i, (0.035, 0.006, 0.1), (PW / 2 - 0.04, 0.01 + i * 0.012, 0.33), c, M['pcb'])
    box('ramled%d' % i, (0.035, 0.006, 0.008), (PW / 2 - 0.04, 0.01 + i * 0.012, 0.384), c, M['rgb'])
box('gpu', (0.13, 0.28, 0.045), (PW / 2 - 0.085, -0.03, 0.2), c, M['pcb'], bevel=0.004)
box('gpushroud', (0.004, 0.27, 0.035), (PW / 2 - 0.152, -0.03, 0.2), c, M['gunmetal'])
box('gpuled', (0.002, 0.25, 0.004), (PW / 2 - 0.155, -0.03, 0.214), c, M['rgb'])
text('gpulogo', 'ALBA GAMING', 0.012, (PW / 2 - 0.156, -0.08, 0.196), (math.pi / 2, 0, -math.pi / 2), c, M['signwhite'], extrude=0.0003)
box('shroud', (PW - 0.03, 0.4, 0.1), (0.0, -0.005, 0.1), c, M['gunmetal'], bevel=0.003)
box('shroudpanel', (0.003, 0.2, 0.05), (-PW / 2 + 0.014, 0.02, 0.1), c, M['smokeglass'])
text('shroudlogo', 'ALBA', 0.032, (-PW / 2 + 0.0125, 0.02, 0.1), (math.pi / 2, 0, -math.pi / 2), c, M['rgb'], extrude=0.0008)
def fan(name, loc, rot, r=0.055):
    e = empty(name, c, loc=loc, rot=rot)
    ring = tube(name + '_ring', [(r * math.cos(a * math.pi / 24), r * math.sin(a * math.pi / 24), 0) for a in range(48)], 0.005, c, M['rgb'], parent=e)
    tube(name + '_frame', [(r * 1.12 * math.cos(a * math.pi / 24), r * 1.12 * math.sin(a * math.pi / 24), -0.004) for a in range(48)], 0.006, c, M['blackplastic'], parent=e)
    cyl(name + '_hub', 0.017, 0.012, (0, 0, 0), c, M['blackplastic'], parent=e)
    for k in range(7):
        a = k * 2 * math.pi / 7
        box(name + '_blade', (0.04, 0.016, 0.002), (0.03 * math.cos(a), 0.03 * math.sin(a), 0), c, M['smokeglass'], rot=(0.35, 0, a), parent=e)
# two fans on the board-side wall near the top (seen through the glass), one at the rear
fan('fan1', (PW / 2 - 0.03, -0.155, 0.385), (0, -math.pi / 2, 0))
fan('fan2', (PW / 2 - 0.03, 0.16, 0.27), (0, -math.pi / 2, 0))
# soft interior glow so the case lights its surroundings a little
box('innerglow', (0.004, 0.36, 0.004), (-PW / 2 + 0.03, 0.0, 0.455), c, M['rgb'])

# ---- Seat set (desk-side props; origin at desk front edge, floor level; user faces +X) ----
C_SEAT = coll_new('SeatSet', ASSETS); c = C_SEAT
SHELF_Z = 1.34   # PC shelf (top surface) above the monitors
inst('i_mon', C_MON, c, (0.47, 0, 0.75))
inst('i_kb', C_KB, c, (0.2, 0.03, 0.7545))
inst('i_ms', C_MS, c, (0.22, -0.3, 0.7545))
inst('i_pc', C_PC, c, (0.555, 0.0, SHELF_Z))
inst('i_hs', C_HS, c, (0.33, -0.28, SHELF_Z - 0.06), rotz=0.0)
box('flagpad', (0.33, 0.82, 0.004), (0.2, -0.06, 0.752), c, M['flagpad'], bevel=0.0015, seg=2)
box('hook', (0.05, 0.012, 0.05), (0.345, -0.28, SHELF_Z - 0.045), c, M['alu'])
box('cardreader', (0.08, 0.05, 0.02), (0.6, 0.3, 0.76), c, M['blackplastic'], bevel=0.004)
box('cardreaderled', (0.04, 0.03, 0.002), (0.6, 0.3, 0.771), c, M['ledwhite'])
# little glow under the case on the shelf
box('shelfglow', (0.003, 0.5, 0.004), (0.37, 0.0, SHELF_Z - 0.035), c, M['rgbsoft'])

# ---- Kiosk ----
C_KIOSK = coll_new('Kiosk', ASSETS); c = C_KIOSK
box('kbody', (0.1, 0.56, 0.42), (0, 0, 1.2), c, M['yellow'], bevel=0.025)
box('kscreen', (0.004, 0.46, 0.3), (-0.051, 0, 1.21), c, M['kioskscreen'])
text('kui', '충전하기', 0.045, (-0.054, 0, 1.25), (math.pi / 2, 0, -math.pi / 2), c, M['signwhite'], extrude=0.0005)
text('kui2', '알바PC', 0.03, (-0.054, 0, 1.15), (math.pi / 2, 0, -math.pi / 2), c, M['signwhite'], extrude=0.0005)
box('kpole', (0.06, 0.06, 1.0), (0.02, 0, 0.5), c, M['blackplastic'], bevel=0.01)
box('kfoot', (0.3, 0.4, 0.03), (0.02, 0, 0.015), c, M['blackplastic'], bevel=0.008)

# ---- Snack shelf (faces -X) ----
C_SHELF = coll_new('SnackShelf', ASSETS); c = C_SHELF
W, D, H = 0.9, 0.35, 1.9
for s in (-1, 1):
    box('side%d' % s, (D, 0.02, H), (0, s * W / 2, H / 2), c, M['shelfwhite'])
box('back', (0.01, W, H), (D / 2, 0, H / 2), c, M['shelfwhite'])
snack_cols = [(0.85, 0.6, 0.03), (0.85, 0.3, 0.03), (0.1, 0.5, 0.15), (0.7, 0.05, 0.05), (0.1, 0.2, 0.65), (0.9, 0.85, 0.7)]
snack_mats = [mat('Snack%d' % i, col, 0.35) for i, col in enumerate(snack_cols)]
for j, z in enumerate((0.05, 0.42, 0.79, 1.16, 1.53, 1.88)):
    box('shelf%d' % j, (D, W, 0.02), (0, 0, z), c, M['shelfwhite'])
    if z > 1.8: break
    y = -W / 2 + 0.03
    kind = j % 3
    while True:
        if kind == 1:
            w = 0.09; h = 0.11
            if y + w > W / 2 - 0.02: break
            for row in range(3):
                cyl('cup', 0.045, h, (-0.1 + row * 0.1, y + w / 2, z + 0.01 + h / 2), c, random.choice(snack_mats[3:5] + [snack_mats[5]]), seg=16, r2=0.035)
        else:
            w = random.uniform(0.1, 0.16); h = random.uniform(0.18, 0.3)
            if y + w > W / 2 - 0.02: break
            box('snack', (0.22, w - 0.01, h), (-0.03, y + w / 2, z + 0.01 + h / 2), c, random.choice(snack_mats), bevel=0.01, rot=(0, random.uniform(-0.05, 0.05), 0))
        y += w

# ---- TV ----
C_TV = coll_new('TV', ASSETS); c = C_TV
box('tvbody', (0.05, 1.1, 0.64), (0, 0, 0), c, M['blackplastic'], bevel=0.006)
box('tvscreen', (0.002, 1.07, 0.61), (-0.026, 0, 0), c, M['tvscreen'])

bpy.context.view_layer.layer_collection.children['ASSETS'].exclude = True

# ==================================================================
# LAYOUT v2 - follows the hand-drawn plan (north = +Y, west = x 0)
# ==================================================================
ZC = 3.5
RW = (math.pi / 2, 0, -math.pi / 2)   # text on the east wall, read from the west
OUTLINE = [(10.75, 0), (21.0, 0), (21.0, 23.8), (0, 23.8),
           (0, 9.4), (4.0, 9.4), (4.0, 4.4), (10.75, 4.4)]

def inside(x, y, poly=OUTLINE):
    c = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c

ROOM = coll_new('Room'); r = ROOM
CEIL = coll_new('CeilingStuff')
LIGHTS = coll_new('Lights')
LABELS = coll_new('PlanLabels')
FURN = coll_new('Furniture')

def ngon(name, pts, z, coll, m, flip=False):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z)) for x, y in (reversed(pts) if flip else pts)]
    bm.faces.new(vs)
    ob = bpy.data.objects.new(name, mesh_from_bm(name, bm))
    return finish(ob, coll, m)

ngon('floor', OUTLINE, 0.0, r, M['floor'])
ngon('ceiling', OUTLINE, ZC, CEIL, M['ceiling'], flip=True)

def wall(name, p, q, coll=None, m=None, gaps=(), th=0.15, h=ZC, z0=0.0):
    coll = coll or r
    p, q = Vector((*p, 0)), Vector((*q, 0))
    d = q - p; L = d.length; u = d / L
    if m is None:
        m = M['wallY'] if abs(u.x) < abs(u.y) else M['wallX']
    a = math.atan2(u.y, u.x)
    cuts = [0.0]
    for g0, g1 in sorted(gaps): cuts += [g0, g1]
    cuts.append(L)
    obs = []
    for t0, t1 in zip(cuts[0::2], cuts[1::2]):
        if t1 - t0 < 1e-3: continue
        c = p + u * (t0 + t1) / 2
        obs.append(box(name, (t1 - t0, th, h), (c.x, c.y, z0 + h / 2), coll, m, rot=(0, 0, a)))
    return obs

def seg_len(p, q): return (Vector(q) - Vector(p)).length

# outer walls, with the three openings from the plan
for i in range(len(OUTLINE)):
    p, q = OUTLINE[i], OUTLINE[(i + 1) % len(OUTLINE)]
    gaps = ()
    if p == (0, 23.8) and q == (0, 9.4):            # west wall: main entrance 입구
        gaps = ((23.8 - 12.2, 23.8 - 10.4),)
    if p == (4.0, 4.4) and q == (10.75, 4.4):        # hallway end: 외부 출입구
        gaps = ((0.0, 1.6),)
    if p == (21.0, 23.8) and q == (0, 23.8):         # north wall: back exit 외부 at the corridor
        gaps = ((21.0 - 5.6, 21.0 - 4.0),)
    wall('outer', p, q, gaps=gaps)
box('skirtE', (0.02, 23.8, 0.1), (20.915, 11.9, 0.05), r, M['blackplastic'])

def glass_door(name, p, q, z_h=2.3, opened=0.0):
    p, q = Vector((*p, 0)), Vector((*q, 0)); d = q - p; L = d.length; u = d / L
    a = math.atan2(u.y, u.x)
    for k in (0, 1):
        c = p + u * (L * (0.25 + 0.5 * k))
        box(name + '_glass', (L / 2 - 0.04, 0.02, z_h), (c.x, c.y, z_h / 2 + 0.02), r, M['acrylic'], rot=(0, 0, a))
        box(name + '_handle', (0.02, 0.06, 0.5), (c.x + u.x * (0.18 - 0.36 * k), c.y + u.y * (0.18 - 0.36 * k), 1.05), r, M['alu'], rot=(0, 0, a))
    c = (p + q) / 2
    box(name + '_head', (L, 0.16, ZC - z_h), (c.x, c.y, (ZC + z_h) / 2), r, M['darkwall'], rot=(0, 0, a))
    box(name + '_frame', (L, 0.06, 0.05), (c.x, c.y, z_h + 0.02), r, M['alu'], rot=(0, 0, a))
glass_door('mainDoor', (0, 10.4), (0, 12.2))
glass_door('exitSouth', (4.0, 4.4), (5.6, 4.4))
glass_door('exitNorth', (4.0, 23.8), (5.6, 23.8))

# ---- interior walls: hallway/kitchen, toilets
wall('kitchenW', (5.6, 4.4), (5.6, 9.4))
wall('kitchenE', (10.75, 4.4), (10.75, 9.4))
WC0, WC1 = 15.4, 18.9                            # toilets moved up (user's revised plan)
WCM = (WC0 + WC1) / 2
wall('wcS', (0, WC0), (3.4, WC0))
wall('wcN', (0, WC1), (3.4, WC1))
wall('wcMid', (0, WCM), (3.4, WCM), th=0.1)
wall('wcE', (3.4, WC0), (3.4, WC1), gaps=((0.4, 1.3), (WCM - WC0 + 0.4, WCM - WC0 + 1.3)))
for yc, label, col in ((WC0 + 0.85, '여', (1.0, 0.25, 0.35)), (WCM + 0.85, '남', (0.2, 0.5, 1.0))):
    box('wcdoor', (0.04, 0.9, 2.1), (3.4, yc, 1.05), r, M['wood'], bevel=0.005)
    box('wcknob', (0.06, 0.03, 0.03), (3.44, yc - 0.33, 1.0), r, M['alu'])
    sm = mat('WC' + label, (0, 0, 0), 0.4, emit=col, estr=5)
    cyl('wcsignbg', 0.14, 0.01, (3.43, yc, 1.65), r, M['signwhite'], rot=(0, math.pi / 2, 0), seg=40)
    text('wcsign', label, 0.16, (3.445, yc, 1.65), (math.pi / 2, 0, math.pi / 2), r, sm, extrude=0.003)
    text('wcsign2', '화장실', 0.07, (3.44, yc, 1.42), (math.pi / 2, 0, math.pi / 2), r, M['signwhite'], extrude=0.002)
    # fixtures inside (seen in plan)
    box('toilet', (0.6, 0.4, 0.42), (0.45, yc, 0.21), r, M['whiteplastic'], bevel=0.05)
    box('basin', (0.45, 0.5, 0.2), (2.6, yc + 0.35 * (1 if label == '여' else -1), 0.8), r, M['whiteplastic'], bevel=0.04)

# ---- smoking room (glass box)
# moved to the centre column, between the 2인석 rows and the snack row; door faces the hall (east)
SX0, SX1, SY0, SY1 = 5.7, 10.9, 11.85, 14.2
SCX, SCY = (SX0 + SX1) / 2, (SY0 + SY1) / 2
for nm, p, q, gaps in (('smS', (SX0, SY0), (SX1, SY0), ()), ('smN', (SX0, SY1), (SX1, SY1), ()),
                       ('smE', (SX1, SY0), (SX1, SY1), ((0.6, 1.5),)), ('smW', (SX0, SY0), (SX0, SY1), ())):
    wall(nm, p, q, m=M['smokeglass'], th=0.02, h=ZC - 0.05, gaps=gaps)
for x, y in ((SX0, SY0), (SX1, SY0), (SX0, SY1), (SX1, SY1), (SX1, SY0 + 0.6), (SX1, SY0 + 1.5)):
    box('smpost', (0.05, 0.05, ZC), (x, y, ZC / 2), r, M['alu'])
box('smdoor', (0.03, 0.88, 2.2), (SX1 + 0.35, SY0 + 1.1, 1.12), r, M['acrylic'], rot=(0, 0, 0.6))
for xa in (SCX - 1.3, SCX + 0.9):
    cyl('ashtray', 0.16, 0.95, (xa, SCY, 0.475), r, M['alu'], seg=32)
    cyl('ashtop', 0.2, 0.03, (xa, SCY, 0.96), r, M['blackplastic'], seg=32)
    box('smfan', (0.6, 0.6, 0.1), (xa, SCY, ZC - 0.06), CEIL, M['alu'])
box('smbench', (3.6, 0.4, 0.45), (SCX - 0.5, SY1 - 0.3, 0.225), r, M['blackplastic'], bevel=0.02)
for xa in (SCX - 1.4, SCX + 1.2):
    ld = bpy.data.lights.new('smokelight', 'AREA'); ld.energy = 90; ld.size = 1.2; ld.color = (1.0, 0.9, 0.8)
    ob = bpy.data.objects.new('smokelight', ld); LIGHTS.objects.link(ob); ob.location = (xa, SCY, ZC - 0.1)
text('smsign', '흡연실', 0.22, (SX1 + 0.02, SCY + 0.55, 2.3), (math.pi / 2, 0, math.pi / 2), r, M['signwhite'], extrude=0.004)
text('smsignS', '흡연실  SMOKING ROOM', 0.12, (SCX, SY0 - 0.03, 2.4), (math.pi / 2, 0, 0), r, M['signwhite'], extrude=0.003)

# ---- counter + kitchen
box('counterBody', (4.2, 0.6, 1.0), (7.9, 9.05, 0.5), r, M['shelfwhite'], bevel=0.01)
box('counterTop', (4.3, 0.72, 0.04), (7.9, 9.05, 1.02), r, M['wood'], bevel=0.005)
box('counterLED', (4.2, 0.01, 0.02), (7.9, 9.36, 0.93), r, M['ledwhite'])
text('counterTxt', 'COUNTER', 0.12, (7.9, 9.362, 0.6), (math.pi / 2, 0, math.pi), r, M['signblack'], extrude=0.003)
inst('pos', C_MON, r, (7.0, 8.95, 1.04), rotz=-math.pi / 2)
inst('pos2', C_MON, r, (8.6, 8.95, 1.04), rotz=-math.pi / 2)
box('backCounter', (4.6, 0.65, 0.9), (8.15, 4.9, 0.45), r, M['shelfwhite'], bevel=0.01)
box('backTop', (4.7, 0.7, 0.03), (8.15, 4.9, 0.915), r, M['alu'])
box('sink', (0.75, 0.45, 0.02), (6.8, 4.9, 0.932), r, M['chrome'])
box('sinkIn', (0.68, 0.38, 0.02), (6.8, 4.9, 0.935), r, M['blackplastic'])
cyl('faucet', 0.015, 0.35, (6.8, 4.65, 1.1), r, M['chrome'])
box('faucetArm', (0.03, 0.22, 0.03), (6.8, 4.75, 1.27), r, M['chrome'])
box('stove', (0.6, 0.55, 0.02), (8.3, 4.9, 0.935), r, M['blackplastic'])
for dx in (-0.15, 0.15):
    cyl('burner', 0.09, 0.01, (8.3 + dx, 4.9, 0.95), r, M['alu'], seg=24)
box('fridge', (0.8, 0.72, 1.95), (10.2, 6.2, 0.975), r, M['alu'], bevel=0.01)
box('fridgeLine', (0.01, 0.7, 1.85), (9.795, 6.2, 0.98), r, M['blackplastic'])
box('wallShelf', (3.0, 0.3, 0.03), (7.6, 4.75, 1.7), r, M['wood'])
box('microwave', (0.5, 0.38, 0.3), (9.3, 4.9, 1.08), r, M['blackplastic'], bevel=0.01)
box('prep', (0.7, 1.6, 0.9), (6.0, 7.2, 0.45), r, M['shelfwhite'], bevel=0.01)
box('prepTop', (0.74, 1.64, 0.03), (6.0, 7.2, 0.915), r, M['alu'])
# hanging FOOD sign above the counter, facing the lobby (north)
box('foodBoard', (2.2, 0.05, 0.55), (7.9, 9.2, 2.75), r, M['signblack'], bevel=0.01)
text('food', 'FOOD & DRINK', 0.2, (7.9, 9.23, 2.75), (math.pi / 2, 0, math.pi), r, M['signwhite'], extrude=0.004)
for xx in (7.1, 8.7):
    box('foodRod', (0.01, 0.01, ZC - 3.02), (xx, 9.2, (ZC + 3.02) / 2), CEIL, M['blackplastic'])

# ---- snack row under the centre 2-seat block: 음료 / PC키오스크 / 정수기 / 과자
box('rowBack', (3.8, 0.08, 1.2), (7.7, 11.76, 0.6), r, M['wood'], bevel=0.004)
box('drinkFridge', (0.8, 0.68, 1.95), (6.35, 11.38, 0.975), r, M['blackplastic'], bevel=0.01)
box('drinkGlass', (0.7, 0.01, 1.62), (6.35, 11.035, 0.98), r, M['acrylic'])
box('drinkTop', (0.78, 0.01, 0.18), (6.35, 11.035, 1.86), r, M['ledcyan'])
drink_cols = [mat('Drink%d' % i, c, 0.2) for i, c in enumerate(((0.8, 0.05, 0.05), (0.05, 0.3, 0.8), (0.9, 0.6, 0.05), (0.1, 0.6, 0.2), (0.85, 0.85, 0.85)))]
for row, z in enumerate((0.35, 0.75, 1.15, 1.55)):
    box('dshelf', (0.7, 0.55, 0.015), (6.35, 11.38, z - 0.01), r, M['alu'])
    for k in range(6):
        cyl('can', 0.032, 0.14 if row % 2 else 0.22, (6.06 + k * 0.115, 11.15, z + (0.07 if row % 2 else 0.11)), r, drink_cols[(k + row) % 5], seg=16)
box('drinkLight', (0.68, 0.02, 0.02), (6.35, 11.1, 1.75), r, M['ledwhite'])
inst('kiosk', C_KIOSK, r, (7.4, 11.4, 0), rotz=math.pi / 2)
box('purifier', (0.34, 0.42, 1.1), (8.2, 11.42, 0.55), r, M['whiteplastic'], bevel=0.02)
box('purifierPanel', (0.22, 0.01, 0.14), (8.2, 11.205, 1.0), r, M['ledcyan'])
box('purifierTray', (0.26, 0.12, 0.02), (8.2, 11.18, 0.62), r, M['chrome'])
for k in range(3):
    cyl('cupstack', 0.035, 0.2, (8.12 + k * 0.08, 11.5, 1.2), r, M['whiteplastic'], seg=16, r2=0.03)
inst('snacks', C_SHELF, r, (9.05, 11.35, 0), rotz=math.pi / 2)
for xx, lbl in ((6.35, '음료'), (7.4, 'PC 키오스크'), (8.2, '정수기'), (9.05, '과자')):
    text('rowsign', lbl, 0.09, (xx, 11.0, 2.12), (math.pi / 2, 0, 0), r, M['signwhite'], extrude=0.002)

# ---- seat blocks --------------------------------------------------
# local frame: spine along local +Y from y=0, side -1 seats face local +X, side +1 face -X.
# segs: 'S' = one seat (0.8 m, glass wall on both sides), 'P' = pillar (0.5 m)
def block(name, origin, rotz, segs, sides=(-1, 1), ends=True, pitch=0.8):
    root = empty(name, FURN, loc=(origin[0], origin[1], 0), rot=(0, 0, rotz))
    items = []; y = 0.0
    for sg in segs:
        w = pitch if sg == 'S' else 0.5
        items.append((sg, y, y + w)); y += w
    L = y; ym = L / 2
    def B(nm, size, loc, m, **kw): return box(nm, size, loc, FURN, m, parent=root, **kw)
    bounds = sorted({round(v, 3) for sg, a, b in items if sg == 'S' for v in (a, b)})
    for s in sides:
        B('desk', (0.72, L, 0.03), (s * 0.36, ym, 0.735), M['deskblack'], bevel=0.004)
        B('deskfront', (0.02, L, 0.08), (s * 0.71, ym, 0.68), M['deskblack'])
        B('pcshelf', (0.36, L, 0.03), (s * 0.18, ym, SHELF_Z - 0.015), M['deskblack'], bevel=0.003)
        fx = s * 0.361
        B('fascia', (0.004, L, 0.07), (fx, ym, SHELF_Z - 0.03), M['signblack'])
        rz = 0.0 if s < 0 else math.pi
        cr, sr = math.cos(rz), math.sin(rz)
        n = 0
        for sg, a, b in items:
            if sg != 'S': continue
            yc = (a + b) / 2; ox = s * 0.72
            inst('seat', C_SEAT, FURN, (ox, yc, 0), rotz=rz).parent = root
            jx = random.uniform(-0.12, 0.08); jy = random.uniform(-0.06, 0.06)
            lx, ly = -0.5 + jx, jy
            inst('chair', C_CHAIR, FURN, (ox + cr * lx - sr * ly, yc + sr * lx + cr * ly, 0),
                 rotz=rz + random.uniform(-0.25, 0.25)).parent = root
            t = text('spec', 'CPU 인텔 i7 · VGA RTX · RAM 32GB', 0.019, (fx + s * 0.003, yc, SHELF_Z - 0.03),
                     (math.pi / 2, 0, rz - math.pi / 2), FURN, M['signwhite'] if n % 2 else M['keyred'], extrude=0.0003)
            t.parent = root; n += 1
        for yb in bounds:   # glass wall between every seat (and at the run ends)
            B('glasswall', (0.66, 0.012, 0.57), (s * 0.37, yb, 1.04), M['acrylic'])
            B('glassedge', (0.014, 0.016, 0.57), (s * 0.705, yb, 1.04), M['alu'])
        for yb in (0.0, L):
            B('shelfpost', (0.025, 0.025, SHELF_Z - 0.75), (s * 0.34, yb, (SHELF_Z + 0.75) / 2), M['deskblack'])
    B('center', (0.06, L, 0.72), (0, ym, 0.36), M['deskblack'])
    B('spine', (0.04, L, SHELF_Z - 0.75), (0, ym, (SHELF_Z + 0.75) / 2), M['deskblack'])
    for sg, a, b in items:
        if sg != 'P': continue
        yc = (a + b) / 2
        if len(sides) == 2:
            px, dx = 0.0, 0.5
        else:                      # single row: pillar fills the desk depth, so back-to-back rows merge into one
            px, dx = sides[0] * 0.36, 0.72
        B('pillar', (dx, 0.5, ZC), (px, yc, ZC / 2), M['darkwall'])
        for s in sides:
            B('pillarled', (0.012, 0.06, 2.0), (px + s * (dx / 2 + 0.006), yc, 2.25), M['ledwhite'])
    if ends:
        w = 0.72 * len(sides) + 0.06
        xc = 0 if len(sides) == 2 else sides[0] * 0.36
        for yE, rr in ((-0.03, 0.0), (L + 0.03, math.pi)):
            if segs[0 if rr == 0 else -1] == 'P':     # row ends on a pillar: no end panel there
                continue
            dy = -0.03 if rr == 0 else 0.03
            B('endwood', (w, 0.05, 1.42), (xc, yE, 0.71), M['wood'], bevel=0.004)
            B('endpanel', (w - 0.06, 0.052, 1.36), (xc, yE + dy * 0.03, 0.71), M['signblack'])
            if w > 1.0:
                t = text('endlogo', '알바', 0.17, (xc, yE + dy, 0.95), (math.pi / 2, 0, rr), FURN, M['signwhite'], extrude=0.002); t.parent = root
                t = text('endlogo2', 'PC CAFE', 0.06, (xc, yE + dy, 0.8), (math.pi / 2, 0, rr), FURN, M['signwhite'], extrude=0.002); t.parent = root
            else:
                t = text('endlogo', '알바 PC', 0.09, (xc, yE + dy, 0.95), (math.pi / 2, 0, rr), FURN, M['signwhite'], extrude=0.002); t.parent = root
    return root

TWO = ['S', 'S', 'P', 'S', 'S']                 # 2인 | 기둥 | 2인  (each 2인 = 1인 / glass / 1인)
ONE = ['S', 'P', 'S', 'P', 'S', 'P', 'S']       # 1인 기둥 1인 기둥 ...
def seglen(segs, pitch=0.8): return sum(pitch if s == 'S' else 0.5 for s in segs)
def ew_row(name, x0, spine_y, facing, segs, pitch=0.8):
    """single-sided east-west row, segs listed west -> east. spine_y = back edge of the desk;
    facing 'N' or 'S' = the way the users look."""
    if facing == 'S':
        return block(name, (x0, spine_y), -math.pi / 2, segs, sides=(-1,), pitch=pitch)
    return block(name, (x0 + seglen(segs, pitch), spine_y), math.pi / 2, segs[::-1], sides=(-1,), pitch=pitch)

WALL_N = 23.8 - 0.075
# left zone: two rows (north wall / toilets), pillar at the corridor end
LEFT = TWO + ['P']
ew_row('Left2_N', 0.075, WALL_N, 'N', LEFT)
ew_row('Left2_S', 0.075, 19.05, 'S', LEFT)
# centre column: pillars at both ends of every row; the middle pillars line up from row to row.
# 2인석 rows get wider seats (1.05 m) so both row types are 5.7 m long and the columns align.
ONE_C = ['P'] + ONE + ['P']                     # P S P S P S P S P
TWO_C = ['P'] + TWO + ['P']                     # P S S P S S P
CX0, TWO_PITCH = 5.55, (seglen(ONE_C) - 1.5) / 4
ew_row('Center1_N', CX0, WALL_N, 'N', ONE_C)
ew_row('Center1_S', CX0, 19.05, 'S', ONE_C)
ew_row('Center2_N', CX0, 19.05, 'N', TWO_C, pitch=TWO_PITCH)
ew_row('Center2_S', CX0, 14.35, 'S', TWO_C, pitch=TWO_PITCH)
# right hall: three rows that line up across the islands, same 1.6 m aisle between rows,
# top row on the north wall; BC island centred so both long aisles are equally wide
N_BOTTOM, N_MID, N_TOP = 10, 8, 6
ROW_GAP, CAP = 1.6, 0.06
Y_TOP = WALL_N - 0.8 * N_TOP - CAP
Y_MID = Y_TOP - ROW_GAP - CAP - 0.8 * N_MID
Y_BOT = Y_MID - ROW_GAP - CAP - 0.8 * N_BOTTOM
BC_X = 15.825
block('A_bottom', (10.825, Y_BOT + 0.8 * N_BOTTOM), math.pi, ['S'] * N_BOTTOM, sides=(-1,))  # desks on the kitchen wall
for nm, y0, n in (('bottom', Y_BOT, N_BOTTOM), ('mid', Y_MID, N_MID), ('top', Y_TOP, N_TOP)):
    block('BC_' + nm, (BC_X, y0), 0.0, ['S'] * n, sides=(-1, 1))
    block('D_' + nm, (20.85, y0), 0.0, ['S'] * n, sides=(-1,))
print('ROWS', Y_BOT, Y_MID, Y_TOP, 'TWO_PITCH', TWO_PITCH)

# ---- ceiling structure, lights
for yb in (3.0, 9.0, 15.0, 21.0):
    box('beam', (21.0, 0.35, 0.4), (10.5, yb, ZC - 0.2), CEIL, M['ceiling'])
for xd, y0, y1 in ((8.0, 4.6, 23.5), (18.6, 0.3, 23.5)):
    cyl('duct', 0.17, y1 - y0, (xd, (y0 + y1) / 2, ZC - 0.45), CEIL, M['duct'], rot=(math.pi / 2, 0, 0), seg=32)

def spot(name, loc, energy=260, size=95):
    ld = bpy.data.lights.new(name, 'SPOT'); ld.energy = energy
    ld.spot_size = math.radians(size); ld.spot_blend = 0.6; ld.shadow_soft_size = 0.05
    ld.color = (1.0, 0.93, 0.84)
    ob = bpy.data.objects.new(name, ld); LIGHTS.objects.link(ob); ob.location = loc
    cyl('downlight', 0.07, 0.02, (loc[0], loc[1], ZC - 0.01), CEIL, M['blackplastic'], seg=24)
    cyl('downlens', 0.05, 0.004, (loc[0], loc[1], ZC - 0.022), CEIL, M['ledwhite'], seg=24)
    return ob
gx = [0.9 + 1.8 * i for i in range(12)]
gy = [0.9 + 1.8 * i for i in range(14)]
for xx in gx:
    for yy in gy:
        if inside(xx, yy) and not (SX0 < xx < SX1 and SY0 < yy < SY1):
            spot('spot', (xx, yy, ZC - 0.03))
for xx in range(2, 21, 4):
    for yy in range(2, 24, 4):
        if inside(xx, yy):
            ld = bpy.data.lights.new('fill', 'AREA'); ld.energy = 120; ld.size = 2.5; ld.color = (1, 0.95, 0.9)
            ob = bpy.data.objects.new('fill', ld); LIGHTS.objects.link(ob); ob.location = (xx, yy, 3.2)
            ob.visible_camera = False; ob.visible_glossy = False; ob.visible_transmission = False

# ---- wall dressing (east wall faces -X)
for yy in (2.4, 6.2, 10.0, 13.8, 17.6, 21.4):
    box('ledframe', (0.06, 0.16, 1.2), (20.89, yy, 2.45), r, M['blackplastic'], bevel=0.01)
    box('ledbar', (0.01, 0.05, 1.06), (20.855, yy, 2.45), r, M['ledwhite'])
cyl('logodisc', 0.48, 0.05, (20.89, 8.1, 2.45), r, M['signwhite'], rot=(0, math.pi / 2, 0), seg=64)
cyl('logorim', 0.5, 0.04, (20.9, 8.1, 2.45), r, M['signblack'], rot=(0, math.pi / 2, 0), seg=64)
text('logo1', '알바', 0.24, (20.85, 8.1, 2.52), RW, r, M['signblack'], extrude=0.006)
text('logo2', 'PC CAFE', 0.085, (20.85, 8.1, 2.3), RW, r, M['signblack'], extrude=0.004)
text('t24', '24', 0.5, (20.9, 15.7, 2.6), RW, r, M['signwhite'], extrude=0.02)
text('premium', 'PREMIUM PC CAFE', 0.11, (20.9, 15.7, 2.18), RW, r, M['signwhite'], extrude=0.005)
text('farlogo', '알바 PC', 0.6, (17.8, 23.72, 2.45), (math.pi / 2, 0, 0), r, M['signblack'], extrude=0.02)
for xx in (15.6, 20.0):
    box('farled', (0.05, 0.02, 1.4), (xx, 23.71, 2.3), r, M['ledwhite'])
for (xx, yy, rz) in ((4.8, 23.55, (math.pi / 2, 0, 0)), (4.8, 4.65, (math.pi / 2, 0, math.pi)), (0.2, 11.3, (math.pi / 2, 0, -math.pi / 2))):
    box('exit', (0.36, 0.04, 0.15) if abs(rz[2]) != math.pi / 2 else (0.04, 0.36, 0.15), (xx, yy, 2.6), r, M['green'], bevel=0.004)
text('welcome', '어서오세요! 알바 PC', 0.16, (0.09, 11.3, 2.75), (math.pi / 2, 0, -math.pi / 2), r, M['signblack'], extrude=0.004)

# ---- plan labels (only rendered in the top-down plan)
M['label'] = mat('Label', (0, 0, 0), 0.5, emit=(1.0, 0.85, 0.1), estr=6)
for txt, x, y, s in (('입구', -1.1, 11.3, 0.45), ('외부 출입구', 4.8, 3.6, 0.38), ('외부', 4.8, 24.5, 0.45),
                     ('화장실 여', 1.4, 16.25, 0.3), ('화장실 남', 1.4, 18.0, 0.3), ('주방 및 싱크대', 8.2, 6.6, 0.38),
                     ('카운터', 7.9, 8.2, 0.3), ('복도', 4.8, 7.0, 0.32), ('흡연실', 8.3, 13.4, 0.34),
                     ('2인석 / 기둥 / 2인석', 2.0, 24.3, 0.26), ('1인석 + 기둥', 8.2, 24.3, 0.3)):
    text('lbl', txt, s, (x, y, 3.3), (0, 0, 0), LABELS, M['label'], extrude=0.0)

# ------------------------------------------------------------------ world / camera / render
def setup_render(sc, w, h, samples):
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'GPU'
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.02
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 8
    sc.cycles.transmission_bounces = 8
    sc.cycles.glossy_bounces = 4
    sc.cycles.diffuse_bounces = 3
    sc.cycles.sample_clamp_indirect = 8.0
    sc.render.resolution_x = w; sc.render.resolution_y = h; sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    try:
        sc.view_settings.view_transform = 'AgX'
        sc.view_settings.look = 'AgX - Medium High Contrast'
    except Exception:
        try: sc.view_settings.look = 'Medium High Contrast'
        except Exception: pass

prefs = bpy.context.preferences.addons['cycles'].preferences
for t in ('CUDA', 'OPTIX'):
    try:
        prefs.compute_device_type = t
        prefs.get_devices()
        if any(d.type == t for d in prefs.devices):
            for d in prefs.devices: d.use = (d.type == t)
            print('GPU backend:', t, [d.name for d in prefs.devices if d.use])
            break
    except Exception as e:
        print('backend fail', t, e)

world = bpy.data.worlds.new('World'); scene.world = world
if world.node_tree is None: world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == 'BACKGROUND')
bg.inputs['Color'].default_value = (0.05, 0.05, 0.055, 1); bg.inputs['Strength'].default_value = 1.0

prev = MODE == 'preview'
setup_render(scene, 960 if prev else 1600, 720 if prev else 1200, 24 if prev else 200)
scene.view_settings.exposure = 0.3

def persp_cam(name, loc, tgt, lens):
    cd = bpy.data.cameras.new(name); cd.lens = lens; cd.sensor_width = 36
    co = bpy.data.objects.new(name, cd); scene.collection.objects.link(co)
    co.location = loc; co.rotation_euler = look_rot(loc, tgt)
    return co
CAMS = {
    'hall': persp_cam('CamHall', (13.2, 0.45, 1.65), (16.0, 14.0, 0.95), 20),
    'center': persp_cam('CamCenter', (4.75, 16.75, 1.7), (11.0, 19.6, 0.95), 20),
    'lobby': persp_cam('CamLobby', (0.55, 11.3, 1.65), (10.0, 10.6, 1.0), 20),
}
pd = bpy.data.cameras.new('CamPlan'); pd.type = 'ORTHO'; pd.ortho_scale = 25.6
pcam = bpy.data.objects.new('CamPlan', pd); scene.collection.objects.link(pcam)
pcam.location = (9.9, 12.2, 30.0)
sun_d = bpy.data.lights.new('PlanSun', 'SUN'); sun_d.energy = 2.2; sun_d.angle = math.radians(8)
sun = bpy.data.objects.new('PlanSun', sun_d); LABELS.objects.link(sun); sun.rotation_euler = (math.radians(12), math.radians(8), 0)

LABELS.hide_render = True
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, 'albapc_layout.blend'))
which = argv[2].split(',') if len(argv) > 2 else ['plan', 'hall', 'center', 'lobby']
for w in which:
    if w == 'plan':
        CEIL.hide_render = True; LABELS.hide_render = False
        rx, ry = scene.render.resolution_x, scene.render.resolution_y
        scene.render.resolution_x, scene.render.resolution_y = (1000, 1100) if prev else (1600, 1760)
        scene.camera = pcam
        scene.render.filepath = os.path.join(OUT, 'layout_plan_%s.png' % MODE)
        bpy.ops.render.render(write_still=True, scene=scene.name)
        scene.render.resolution_x, scene.render.resolution_y = rx, ry
        CEIL.hide_render = False; LABELS.hide_render = True
    elif w in CAMS:
        scene.camera = CAMS[w]
        scene.render.filepath = os.path.join(OUT, 'layout_%s_%s.png' % (w, MODE))
        bpy.ops.render.render(write_still=True, scene=scene.name)
print('DONE')
