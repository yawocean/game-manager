"""Trusted inspector. usage: -- <file.blend|file.glb> <out.json> [preview.png]
Loads into a clean scene and writes normalized, sorted, rounded facts."""
import json, math, sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[0], args[1]

if src.endswith(".blend"):
    bpy.ops.wm.open_mainfile(filepath=src, load_ui=False, use_scripts=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=src)
    bpy.context.scene.render.fps = 24


def r(v):
    return [round(float(x), 5) if math.isfinite(x) else str(x) for x in v]


objects, finite = {}, True
scene = bpy.context.scene
for o in sorted(scene.objects, key=lambda o: o.name):
    if o.type not in ("MESH", "ARMATURE", "EMPTY"):
        continue
    if o.type == "MESH" and any(c.name == "glTF_not_exported" for c in o.users_collection):
        continue  # glTF importer bone-shape helper
    mw = o.matrix_world
    finite &= all(math.isfinite(x) for row in mw for x in row)
    info = {"type": o.type, "collections": sorted(c.name for c in o.users_collection),
            "scale": r(o.scale), "location": r(mw.translation)}
    if o.type == "MESH":
        o.data.calc_loop_triangles()
        pts = [mw @ v.co for v in o.data.vertices]
        finite &= all(math.isfinite(x) for p in pts for x in p)
        info["triangles"] = len(o.data.loop_triangles)
        info["bbox_min"] = r([min(p[i] for p in pts) for i in range(3)])
        info["bbox_max"] = r([max(p[i] for p in pts) for i in range(3)])
        mats = [s.material for s in o.material_slots if s.material]
        info["materials"] = sorted(m.name for m in mats)
        info["missing_textures"] = sorted(
            n.image.name if n.image else f"{m.name}:empty"
            for m in mats if m.node_tree for n in m.node_tree.nodes
            if n.type == "TEX_IMAGE" and (not n.image or not n.image.has_data and not n.image.packed_file
                                          and tuple(n.image.size) == (0, 0)))
    if o.type == "ARMATURE":
        info["bones"] = sorted(b.name for b in o.data.bones)
    objects[o.name] = info

actions = {}
arms = [o for o in scene.objects if o.type == "ARMATURE"]
for a in sorted(bpy.data.actions, key=lambda a: a.name):
    start, end = (int(round(v)) for v in a.frame_range)
    info = {"frames": end - start}
    if arms:
        arm = arms[0]
        ad = arm.animation_data or arm.animation_data_create()
        ad.action = a
        if getattr(a, "slots", None):
            ad.action_slot = a.slots[0]
        poses = []
        for frame in (start, end):
            scene.frame_set(frame)
            vals = [x for b in sorted(arm.pose.bones, key=lambda b: b.name)
                    for row in b.matrix_basis for x in row]
            finite &= all(math.isfinite(x) for x in vals)
            poses.append(r(vals))
        info["loop_error"] = round(max((abs(x - y) for x, y in zip(*poses)), default=0.0), 5)
    actions[a.name] = info

data = {"blender": bpy.app.version_string, "objects": objects, "actions": actions, "finite": finite}
with open(out, "w") as f:
    json.dump(data, f, sort_keys=True, indent=1)

if len(args) > 2:  # preview proves what it shows, nothing more
    from mathutils import Vector
    meshes = [o for o in scene.objects if o.type == "MESH"]
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    if pts:
        center = sum(pts, Vector()) / len(pts)
        radius = max((p - center).length for p in pts) or 1
        cam = bpy.data.objects.new("gm_cam", bpy.data.cameras.new("gm_cam"))
        sun = bpy.data.objects.new("gm_sun", bpy.data.lights.new("gm_sun", "SUN"))
        sun.data.energy, sun.rotation_euler = 3, (0.7, 0.2, 0.5)
        direction = Vector((1.6, -2.2, 1.4)).normalized()
        cam.location = center + direction * radius * 3.6
        cam.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
        for o in (cam, sun):
            scene.collection.objects.link(o)
        scene.camera = cam
        scene.render.engine = "CYCLES"
        scene.cycles.device, scene.cycles.samples, scene.cycles.seed = "CPU", 8, 0
        scene.render.resolution_x = scene.render.resolution_y = 256
        scene.render.filepath = args[2]
        bpy.ops.render.render(write_still=True)
