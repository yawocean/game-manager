"""Standard prop export. usage: -- <in.blend> <out.glb>"""
import sys

import bpy

src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=src, load_ui=False, use_scripts=False)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_cameras=False, export_lights=False)
