"""Asset generator used by fixtures and the sandbox builder.
usage: -- <out.blend> [--name N] [--scale S] [--rig] [--loop-break] [--size S]"""
import argparse, sys

import bpy

p = argparse.ArgumentParser()
p.add_argument("out")
p.add_argument("--name", default="crate_body")
p.add_argument("--scale", type=float, default=1.0)
p.add_argument("--size", type=float, default=1.0)
p.add_argument("--rig", action="store_true")
p.add_argument("--loop-break", action="store_true")
a = p.parse_args(sys.argv[sys.argv.index("--") + 1:])

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24
col = bpy.data.collections.new("Game")
scene.collection.children.link(col)

h = a.size / 2
verts = [(x, y, z) for x in (-h, h) for y in (-h, h) for z in (0, a.size)]
faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
mesh = bpy.data.meshes.new(a.name)
mesh.from_pydata(verts, [], faces)
mat = bpy.data.materials.new("wood")
mat.diffuse_color = (0.35, 0.18, 0.06, 1)
if mat.node_tree:
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.35, 0.18, 0.06, 1)
mesh.materials.append(mat)
obj = bpy.data.objects.new(a.name, mesh)
obj.scale = (a.scale,) * 3
col.objects.link(obj)

if a.rig:
    arm = bpy.data.objects.new("crate_rig", bpy.data.armatures.new("crate_rig"))
    col.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    bone = arm.data.edit_bones.new("root")
    bone.head, bone.tail = (0, 0, 0), (0, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.vertex_groups.new(name="root").add(range(len(verts)), 1.0, "REPLACE")
    obj.parent = arm
    obj.modifiers.new("rig", "ARMATURE").object = arm
    pose = arm.pose.bones["root"]
    for frame, z in ((1, 0.0), (13, 0.25), (25, 0.25 if a.loop_break else 0.0)):
        pose.location = (0, z, 0)
        pose.keyframe_insert("location", frame=frame)
    arm.animation_data.action.name = "bob_loop"

bpy.ops.wm.save_as_mainfile(filepath=a.out, compress=False)
