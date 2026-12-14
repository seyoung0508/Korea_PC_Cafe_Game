# Render the Blender map from its preview cameras (reference images for the Unity look)
# usage: blender -b Tools~/blender/out/albapc_layout.blend -P Tools~/blender/render_refs.py -- <outdir> [samples]
import bpy, sys, os
argv = sys.argv[sys.argv.index('--') + 1:]
OUT = argv[0]; SAMPLES = int(argv[1]) if len(argv) > 1 else 64
sc = bpy.context.scene
sc.render.engine = 'CYCLES'; sc.cycles.samples = SAMPLES; sc.cycles.use_denoising = True; sc.cycles.device = 'GPU'
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'CUDA'; prefs.get_devices()
    for d in prefs.devices: d.use = True
except Exception: pass
sc.render.resolution_x = 1600; sc.render.resolution_y = 1200; sc.render.resolution_percentage = 100
pl = bpy.data.collections.get('PlanLabels')
if pl:
    for lc in bpy.context.view_layer.layer_collection.children:
        if lc.name == 'PlanLabels': lc.exclude = True
for name in ('CamCenter', 'CamHall', 'CamLobby'):
    sc.camera = bpy.data.objects[name]
    sc.render.filepath = os.path.join(OUT, 'blender_%s.png' % name)
    bpy.ops.render.render(write_still=True)
print('DONE')
