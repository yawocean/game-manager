"""Models the yak in Blender and renders its pictures: `python -m gm.pet_build` (needs bpy, takes about half an
hour on four cores). Only needed after changing the character or a movement here. `--still FILE [CLIP SHARE]`
draws one large picture to look at. The look: a few bold, simple shapes in soft clay."""
import math, struct, sys, zlib
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import pet

PARTS = {}


def srgb(code):
    return [(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
            for v in (int(code[i:i + 2], 16) / 255 for i in (1, 3, 5))]


def clay(name, color, low=None, rough=0.55, metal=0.0):
    """Matte vinyl. low: the colour it deepens to towards the ground."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    b = nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*srgb(color), 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Specular IOR Level"].default_value = 0.5 if metal else 0.3
    b.inputs["Sheen Weight"].default_value = 0 if metal else 0.04
    b.inputs["Sheen Roughness"].default_value = 0.5
    if not metal:
        b.inputs["Subsurface Weight"].default_value = 0.12
        b.inputs["Subsurface Radius"].default_value = (0.25, 0.1, 0.06)
        b.inputs["Subsurface Scale"].default_value = 0.35
    if low:
        place, split, ramp = (nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "SeparateXYZ", "ValToRGB"))
        links.new(place.outputs["Generated"], split.inputs[0])
        links.new(split.outputs["Z"], ramp.inputs[0])
        links.new(ramp.outputs[0], b.inputs["Base Color"])
        ramp.color_ramp.interpolation = "EASE"
        ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*srgb(low), 1), (*srgb(color), 1)
        ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.0, 0.75
    return m


def add(name, verts, faces, material, parent=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.shade_smooth()
    mesh.materials.append(material)
    o = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(o)
    o.parent = parent
    PARTS[name] = o
    return o


def empty(name, at, parent=None):
    """A joint. Children keep their world places while the joint is at rest."""
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.location = at
    o.parent = parent
    PARTS[name] = o
    return o


def ball(rows=64, columns=96):
    """Unit directions and faces of a closed sphere grid."""
    a = np.linspace(0, math.pi, rows)
    b = np.linspace(0, 2 * math.pi, columns, endpoint=False)
    aa, bb = np.meshgrid(a, b, indexing="ij")
    v = np.stack([np.sin(aa) * np.cos(bb), np.sin(aa) * np.sin(bb), np.cos(aa)], -1).reshape(-1, 3)
    f = [(i * columns + j, (i + 1) * columns + j, (i + 1) * columns + (j + 1) % columns, i * columns + (j + 1) % columns)
         for i in range(rows - 1) for j in range(columns)]
    return v, f


def blob(d):
    """The one form that is both head and body: a soft gumdrop. d: unit directions."""
    n = 2.45
    r = (np.abs(d) ** n).sum(-1, keepdims=True) ** (-1 / n)
    p = d * r * (1.2, 0.95, 1.24)
    taper = 1 - 0.19 * p[:, 2:] - 0.04 * p[:, 2:] ** 2
    return np.concatenate([p[:, :2] * taper, p[:, 2:]], 1) + (0, 0, 1.24)


def tube(points, radii, sides=20):
    """A smooth tube with round ends through the points."""
    points = [Vector(p) for p in points]
    verts, up = [], Vector((0, 1, 0.01))
    ring = []
    n = len(points)
    for i, p in enumerate(points):
        ahead = (points[min(i + 1, n - 1)] - points[max(i - 1, 0)]).normalized()
        ring.append((p, ahead, radii[i]))
    cap = [math.pi / 2 * k / 6 for k in range(1, 7)]
    first, last = ring[0], ring[-1]
    ring = [(first[0] - first[1] * first[2] * math.sin(a), first[1], first[2] * math.cos(a)) for a in reversed(cap)] + ring
    ring += [(last[0] + last[1] * last[2] * math.sin(a), last[1], last[2] * math.cos(a)) for a in cap]
    for p, ahead, r in ring:
        side = ahead.cross(up).normalized()
        top = side.cross(ahead)
        verts += [p + (side * math.cos(t) + top * math.sin(t)) * max(r, 1e-4)
                  for t in (2 * math.pi * k / sides for k in range(sides))]
    faces = [(i * sides + k, i * sides + (k + 1) % sides, (i + 1) * sides + (k + 1) % sides, (i + 1) * sides + k)
             for i in range(len(ring) - 1) for k in range(sides)]
    return verts, faces


def curve(a, b, c, d, n=28):
    a, b, c, d = map(Vector, (a, b, c, d))
    return [a * (1 - t) ** 3 + b * 3 * t * (1 - t) ** 2 + c * 3 * t * t * (1 - t) + d * t ** 3
            for t in (i / (n - 1) for i in range(n))]


def fringe(d):
    """The hair: one soft cap over the top whose front edge is a row of round scallops."""
    p = blob(d)
    e = 1e-3
    side = np.cross(d, (0.013, 0.021, 1.0))
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    along = np.cross(d, side)
    step = lambda k: blob((d + k * e) / np.linalg.norm(d + k * e, axis=1, keepdims=True)) - p
    normal = np.cross(step(side), step(along))
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    normal *= np.sign((normal * (p - (0, 0, 1.24))).sum(1, keepdims=True))
    around = np.arctan2(p[:, 0], -p[:, 1])  # 0 at the front, left negative
    height = p[:, 2]
    thick = np.full(len(p), -0.03)
    lobes = [(-0.10, 1.90, 0.36), (-0.80, 1.87, 0.37), (0.62, 1.88, 0.37), (-1.5, 1.80, 0.38), (1.34, 1.80, 0.37),
             (-2.25, 1.75, 0.38), (2.1, 1.75, 0.38), (3.0, 1.75, 0.45), (-3.0, 1.75, 0.45)]
    for at, z, r in lobes:
        sideways = (around - at) * 0.8 * np.hypot(p[:, 0], p[:, 1]).clip(0.2)
        inside = r - np.hypot(sideways, np.minimum(height - z, 0))  # round below, runs on up to the crown
        k = np.clip(inside / 0.2, 0, 1)
        thick = np.maximum(thick, np.where(inside > 0, 0.14 * np.sqrt(1 - (1 - k) ** 2), -0.03))
    crown = np.clip((height - 2.12) / 0.2, 0, 1)
    crown = crown * crown * (3 - 2 * crown)
    return p + normal * (thick * (1 - crown) + np.maximum(thick, 0.14) * crown)[:, None]


def skirt(columns=600, rows=60):
    """The long belly hair: one soft band round the body whose hem is a row of round scallops."""
    around = np.linspace(-math.pi, math.pi, columns, endpoint=False)
    ring = np.stack([np.sin(around), -np.cos(around), np.zeros(columns)], 1)
    level = blob(np.stack([ring[:, 0], ring[:, 1], np.full(columns, -0.72)], 1)
                 / np.sqrt(1 + 0.72 ** 2))
    wide = np.hypot(level[:, 0], level[:, 1])
    share = around * 11 / (2 * math.pi)
    across = (share - np.floor(share)) * 2 - 1  # -1 to 1 over each scallop
    puff = np.sqrt(1 - 0.93 * across ** 2)
    verts = []
    for k in range(rows):
        a = math.pi * k / (rows - 1)  # from the top edge, over the outside, round the hem and in again
        out = math.sin(a) ** 0.38
        height = 0.72 + (0.27 - 0.26 * puff - 0.72) * (0.5 - 0.5 * math.cos(a)) ** 0.8
        far = wide - 0.10 + (0.165 + 0.08 * puff * min(1, k / rows * 1.6)) * out
        verts.append(np.stack([np.sin(around) * far, -np.cos(around) * far * 0.99, height], 1))
    faces = [(i * columns + j, i * columns + (j + 1) % columns, (i + 1) * columns + (j + 1) % columns, (i + 1) * columns + j)
             for i in range(rows - 1) for j in range(columns)]
    return np.concatenate(verts), faces


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    PARTS.clear()
    fur = clay("fur", "#b24222", "#7c2130")
    hair = clay("hair", "#66152a")
    cream = clay("cream", "#f3cfa6")
    ivory = clay("ivory", "#ffe9c9", rough=0.42)
    dark = clay("dark", "#2b0d1b", rough=0.4)
    glossy = clay("glossy", "#1f0a16", rough=0.12)
    gold = clay("gold", "#f0a92e", rough=0.3, metal=0.55)

    turn = empty("turn", (0, 0, 0))
    body = empty("body", (0, 0, 0), turn)
    d, f = ball(96, 144)
    shape = blob(d)
    add("blob", shape, f, fur, body)
    tree = BVHTree.FromPolygons([tuple(v) for v in shape], f)

    def on(x, z, lift=0.0):
        """The point on the front of the blob at x, z."""
        hit, normal, *_ = tree.ray_cast(Vector((x, -5, z)), Vector((0, 1, 0)))
        return hit + normal * lift

    d, f = ball(420, 640)
    add("hair", fringe(d), f, hair, body)
    add("skirt", *skirt(), hair, body)
    small, faces = ball(48, 64)

    def lump(name, at, size, material, parent, lean=(0, 0, 0)):
        o = add(name, small * size, faces, material, parent)
        o.location, o.rotation_euler = at, lean
        return o

    for x, y in ((-0.45, -0.52), (0.45, -0.52), (-0.5, 0.4), (0.5, 0.4)):
        lump(f"foot{x}{y}", (x, y, -0.02), (0.25, 0.27, 0.20), dark, turn)

    for s, name in ((-1, "L"), (1, "R")):
        horn = curve((s * 0.52, 0.05, 2.06), (s * 1.02, 0.02, 2.10), (s * 1.30, -0.02, 2.34), (s * 1.08, -0.04, 2.80))
        add("horn" + name, *tube(horn, [0.215 - 0.105 * (i / 27) ** 1.3 for i in range(28)], 32), ivory, body)
        ear = empty("ear" + name, (s * 1.02, -0.05, 1.50), body)
        lump("earlobe" + name, (s * 0.20, 0, -0.03), (0.32, 0.12, 0.18), fur, ear, (0, s * 0.35, 0))
        lump("earpink" + name, (s * 0.22, -0.08, -0.035), (0.2, 0.06, 0.1), cream, ear, (0, s * 0.35, 0))

    x, z = 0, 1.02
    snout = empty("snout", on(x, z), body)
    lump("muzzle", (0, 0.05, 0), (0.56, 0.27, 0.31), cream, snout)
    for s in (-1, 1):
        lump(f"nostril{s}", (s * 0.23, -0.185, 0.085), (0.042, 0.03, 0.05), dark, snout, (0.25, 0, s * 0.3))

    smile = [Vector((0.13 * math.cos(a), -0.208 + 0.03 * abs(math.cos(a)), -0.06 - 0.075 * math.sin(a)))
             for a in (math.pi * k / 24 for k in range(25))]
    add("smile", *tube(smile, [0.021] * 25), dark, snout)
    frown = [Vector((v.x * 0.85, v.y, -0.245 - v.z)) for v in smile]
    add("frown", *tube(frown, [0.021] * 25), dark, snout)
    mouth = empty("mouth", (0, -0.185, -0.055), snout)
    lump("mouthhole", (0, 0, -0.07), (0.115, 0.045, 0.085), clay("mouth", "#3d0d1f"), mouth)
    lump("tongue", (0, -0.018, -0.108), (0.07, 0.035, 0.04), clay("tongue", "#e8707a"), mouth)

    top = small[:, 2] > -1e-6
    cover = [face for face in faces if all(top[v] for v in face)]
    for s, name in ((-1, "L"), (1, "R")):
        eye = empty("eye" + name, on(s * 0.49, 1.41, -0.045), body)
        eye.rotation_euler, eye.scale = (math.radians(-4), 0, math.radians(s * 14)), (0.15, 0.115, 0.195)
        look = empty("look" + name, (0, 0, 0), eye)
        add("ball" + name, small, faces, glossy, look)
        lump("glint" + name, (-0.30, -0.90, 0.10), (0.24, 0.16, 0.19), ivory, look)
        lump("spark" + name, (0.30, -0.86, -0.38), (0.10, 0.10, 0.08), ivory, look)
        lid = empty("lid" + name, (0, 0, 0), eye)
        add("lidshell" + name, small * 1.07, cover, clay("lid" + name, "#a63c21"), lid)
        edge = [(1.07 * math.sin(a), -1.07 * math.cos(a), 0) for a in (math.pi / 2 * k / 16 for k in range(-16, 17))]
        add("lash" + name, *tube(edge, [0.10 - 0.05 * abs(k / 16) for k in range(-16, 17)]), dark, lid)

    bell = empty("bell", on(0, 0.72, 0.06), body)
    lump("bellball", (0, -0.10, -0.13), (0.17, 0.17, 0.165), gold, bell)
    slot = [Vector((0.175 * math.sin(a), -0.10 - 0.175 * math.cos(a), -0.155)) for a in (k * 0.08 for k in range(-9, 10))]
    add("bellslot", *tube(slot, [0.016] * 19), dark, bell)
    signs(ivory, gold)
    studio()


def signs(ivory, gold):
    """Simple shapes that say the mood at a glance. They face the camera, so they do not turn with the yak."""
    round_, faces = ball(32, 48)
    for i in range(3):
        add(f"dotball{i}", round_ * 0.135, faces, ivory, empty(f"dot{i}", (-0.42 + 0.42 * i, 0, 3.02)))
    for i, (r, size) in enumerate(((0.28, 0.045), (0.50, 0.05))):
        arc = [Vector((-r * math.cos(a), 0, r * math.sin(a))) for a in (k * 0.07 for k in range(-10, 11))]
        add(f"wavearc{i}", *tube(arc, [size] * 21), ivory, empty(f"wave{i}", (-1.36, -0.3, 1.66)))
    hey = empty("hey", (0, 0, 2.62))
    add("heybar", *tube([(0, 0, 0.27 + 0.05 * k) for k in range(9)], [0.062 + 0.006 * k for k in range(9)], 32), gold, hey)
    add("heydot", round_ * 0.075 + (0, 0, 0.09), faces, gold, hey)
    line = curve((-0.24, 0, 0.26), (-0.18, 0, 0.18), (-0.12, 0, 0.10), (-0.07, 0, 0.09), 10)
    line += curve((-0.03, 0, 0.11), (0.06, 0, 0.22), (0.18, 0, 0.42), (0.28, 0, 0.55), 16)
    add("tickline", *tube(line, [0.07] * len(line), 32), gold, empty("tick", (0, 0, 2.62)))
    high = np.clip(round_[:, 2:], 0, 1)
    drop = np.concatenate([round_[:, :2] * 0.13 * (1 - 0.75 * high ** 1.3), round_[:, 2:] * 0.13 + 0.14 * high ** 2], 1)
    add("dropball", drop, faces, clay("water", "#8fd3e8", rough=0.25), empty("drop", (1.02, -1.0, 1.95)))


def studio():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.samples, c.use_denoising, c.max_bounces = 64, True, 6
    scene.render.film_transparent = True
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "Standard"
    world = scene.world = bpy.data.worlds.new("studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (*srgb("#ffeee6"), 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.55
    for name, at, size, power, color in (("key", (-3.2, -4.2, 5.6), 3.6, 330, "#fff3e4"), ("fill", (4.5, -4, 2), 5, 110, "#ffe2d6"),
                                         ("rim", (3.2, 3.6, 3.6), 2.6, 170, "#ff9c74")):
        light = bpy.data.lights.new(name, "AREA")
        light.size, light.energy, light.color = size, power, srgb(color)
        o = bpy.data.objects.new(name, light)
        o.location = at
        o.rotation_euler = (Vector((0, 0, 1.1)) - o.location).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(o)
    shade = bpy.data.materials.new("shadow")  # a soft patch on the ground, the same under any light
    shade.use_nodes = True
    nodes, links = shade.node_tree.nodes, shade.node_tree.links
    nodes.clear()
    place, round_, ramp, clear, dark, mix, out = (nodes.new(f"ShaderNode{k}") for k in (
        "TexCoord", "TexGradient", "ValToRGB", "BsdfTransparent", "Emission", "MixShader", "OutputMaterial"))
    round_.gradient_type = "SPHERICAL"
    dark.inputs[0].default_value = (*srgb("#2a0a18"), 1)
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (0, 0, 0, 1), (0.6, 0.6, 0.6, 1)
    ramp.color_ramp.elements[1].position = 0.5
    for a, b in ((place.outputs["Object"], round_.inputs[0]), (round_.outputs[0], ramp.inputs[0]),
                 (ramp.outputs[0], mix.inputs[0]), (clear.outputs[0], mix.inputs[1]),
                 (dark.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        links.new(a, b)
    ground = add("shadow", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)], shade)
    ground.location = (0, 0, -0.2)
    for ray in ("diffuse", "glossy", "transmission", "shadow"):
        setattr(ground, f"visible_{ray}", False)
    cam = bpy.data.cameras.new("cam")
    cam.type, cam.ortho_scale = "ORTHO", 3.9
    o = bpy.data.objects.new("cam", cam)
    lift = math.radians(16)
    o.location = (0, -10 * math.cos(lift), 1.45 + 10 * math.sin(lift))
    o.rotation_euler = (math.pi / 2 - lift, 0, 0)
    scene.collection.objects.link(o)
    scene.camera = o


def wave(u, turns=1, shift=0.0):
    return math.sin(2 * math.pi * (u * turns + shift))


def hold(u, start, end, edge=0.12):
    """0, then 1 from start to end, then 0, with soft edges."""
    k = max(0, min(1, (u - start) / edge, (end - u) / edge))
    return k * k * (3 - 2 * k)


def pose(clip, u):
    """How the yak holds itself a share u (0 to 1) of the way through a clip. Turns are in degrees.
    lid: how high the eyelids stand; 30 is its usual half-shut look, 80 wide open, -48 shut."""
    if clip.endswith("-in"):
        rest, goal, k = pose("rest", 0), pose(clip[:-3], 0), 1 - (1 - (u * 4 + 1) / 5) ** 2
        soft = {key: rest.get(key, 0) + (goal.get(key, 0) - rest.get(key, 0)) * k
                for key in rest | goal if key not in ("sign", "frown")}
        return {**goal, **soft, "size": k}
    p = {"breath": wave(u), "roll": 0.9 * wave(u, 1, 0.2), "bell": 5 * wave(u, 1, 0.6), "left": 2 * wave(u, 1, 0.4),
         "right": 2 * wave(u, 1, 0.5), "lid": 30, "wink": 0, "look": 0, "gaze": 0}
    blink = lambda at, long=0.13: 78 * hold(u, at, at + long, 0.055)
    if clip == "rest":
        p["lid"] -= blink(0.55, 0.17)
    elif clip == "peek":  # an ear flicks and it glances that way
        p["right"] += 24 * abs(wave(u, 5)) * hold(u, 0.1, 0.5)
        p.update(turn=8 * hold(u, 0.2, 0.85, 0.2), look=0.2 * hold(u, 0.12, 0.8), lid=30 + 25 * hold(u, 0.12, 0.7) - blink(0.8))
    elif clip == "chew":
        p.update(chew=wave(u, 2), left=3 * wave(u, 2), right=-3 * wave(u, 2), lid=24)
    elif clip == "yawn":
        wide = hold(u, 0.08, 0.85, 0.3)
        p.update(mouth=1.35 * wide, pitch=-9 * wide, left=-16 * wide, right=-16 * wide, squash=-0.035 * wide,
                 lid=30 - 78 * hold(u, 0.08, 0.92, 0.22))
    elif clip == "listening":
        p.update(lid=78, roll=-6 + wave(u), turn=4, left=24 + 3 * wave(u, 2), right=16, sign="wave", beat=u)
    elif clip == "thinking":
        p.update(lid=62, look=0.22, gaze=0.2, roll=4 + wave(u), turn=8, sign="dot", beat=u, chew=0.35 * wave(u))
    elif clip == "talking":
        p.update(mouth=max(0.12, 0.5 + 0.38 * wave(u, 5) + 0.24 * wave(u, 3, 0.2)), pitch=2 * wave(u, 2), roll=2 * wave(u),
                 lid=50 - 98 * hold(u, 0.55, 0.7, 0.06))
    elif clip == "ok":
        p.update(lid=78, hop=0.10 * abs(wave(u)), squash=0.03 * wave(u, 2, 0.75), sign="hey", beat=u, bell=16 * wave(u, 2),
                 mouth=0.55 + 0.35 * wave(u, 3), left=14, right=14)
    elif clip == "done":  # a hop and a wink
        jump = abs(wave(u))
        p.update(lid=70, wink=118 * hold(u, 0.3, 0.8, 0.1), hop=0.17 * jump, squash=0.05 * (1 - 2.4 * jump), sign="tick", beat=u,
                 bell=20 * wave(u, 2), roll=3 * wave(u), left=22 * jump, right=22 * jump, mouth=0.75)
    elif clip == "snag":
        p.update(lid=66, frown=1, left=-20, right=-20, roll=2 * wave(u), pitch=4, gaze=-0.08, sign="drop", beat=u,
                 breath=0.4 * wave(u, 2))
    return p


def hold_pose(p):
    g = p.get
    squash, mouth, chew = g("squash", 0) - 0.014 * g("breath", 0), g("mouth", 0), g("chew", 0)
    tilt = lambda name, x=0.0, y=0.0, z=0.0: setattr(PARTS[name], "rotation_euler", [math.radians(v) for v in (x, y, z)])
    tilt("turn", z=-16 + g("turn", 0))
    PARTS["turn"].location = (0, 0, g("hop", 0))
    PARTS["body"].scale = (1 + squash * 0.7, 1 + squash * 0.7, 1 - squash)
    tilt("body", g("pitch", 0), g("roll", 0))
    tilt("earL", y=g("left", 0))
    tilt("earR", y=-g("right", 0))
    tilt("bell", y=g("bell", 0))
    PARTS["snout"].scale = (1 + 0.02 * abs(chew), 1, 1 - 0.03 * abs(chew) + 0.06 * mouth)
    tilt("snout", y=-4 * chew)
    PARTS["mouth"].scale = (0.8 + 0.25 * mouth, 1, max(0.15, mouth))
    talk = mouth > 0.1
    show = {"mouthhole": talk, "tongue": mouth > 0.35, "smile": not talk and not g("frown"), "frown": not talk and g("frown")}
    for name, side in (("L", -1), ("R", 1)):
        lid = g("lid", 30) - (g("wink", 0) if name == "R" else 0)
        worry = 10 if g("frown") else 0
        tilt("lid" + name, -lid, side * (9 + worry))
        PARTS["look" + name].location = (g("look", 0), 0, g("gaze", 0))
        show["ball" + name] = lid > -40
        show["glint" + name] = lid > 5
        show["spark" + name] = lid > -10
    sign, beat, size = g("sign"), g("beat", 0), g("size", 1)
    grow = lambda name, k: setattr(PARTS[name], "scale", (max(k * size, 0.001),) * 3)
    for i in range(3):  # a thought: three dots rising in turn
        show[f"dotball{i}"] = sign == "dot"
        up = max(0, wave(beat, 1, -0.16 * i))
        grow(f"dot{i}", 0.72 + 0.36 * up)
        PARTS[f"dot{i}"].location.z = 2.92 + 0.13 * up
    for i in range(2):
        show[f"wavearc{i}"] = sign == "wave"
        grow(f"wave{i}", 0.86 + 0.16 * wave(beat, 2, -0.2 * i))
    for name, pieces in (("hey", ("heybar", "heydot")), ("tick", ("tickline",)), ("drop", ("dropball",))):
        show.update({piece: sign == name for piece in pieces})
        grow(name, 1)
    tilt("hey", y=9 * wave(beat, 2))
    tilt("tick", y=6 * wave(beat))
    PARTS["tick"].location.z = PARTS["hey"].location.z = 2.56 + g("hop", 0) * 0.6
    PARTS["drop"].location.z = 1.95 - 0.16 * beat
    for name, on in show.items():
        PARTS[name].hide_render = not on
    near = 1 - 1.4 * g("hop", 0)  # the shadow draws in as it leaves the ground
    PARTS["shadow"].scale = (1.45 * near, 1.35 * near, 1)


def render(path, width, height, samples=64):
    """One picture as RGBA. The camera sees pet.WIDTH by pet.HEIGHT at 72 pixels to a unit, at any size."""
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.camera.data.ortho_scale = max(pet.WIDTH, pet.HEIGHT) / 72
    scene.cycles.samples = samples
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    picture = bpy.data.images.load(str(path))
    picture.alpha_mode = "CHANNEL_PACKED"  # keep the numbers as they are in the file
    pixels = np.empty(width * height * 4, np.float32)
    picture.pixels.foreach_get(pixels)
    bpy.data.images.remove(picture)
    return (pixels.reshape(height, width, 4)[::-1] * 255 + 0.5).astype(np.uint8)


def reduce(pixels, count=256):
    """The best `count` colours for some RGBA pixels, and which one each pixel uses. Colour 0 is empty."""
    flat = pixels.reshape(-1, 4).astype(np.float32)
    flat = np.concatenate([flat[:, :3] * flat[:, 3:] / 255, flat[:, 3:]], 1)  # what the eye gets: colour times cover
    key, back, weight = np.unique((flat / 2).round().astype(np.int64) @ (1, 1 << 8, 1 << 16, 1 << 24),
                                  return_inverse=True, return_counts=True)
    seen = np.stack([key >> shift & 255 for shift in (0, 8, 16, 24)], 1).astype(np.float32) * 2
    weight = np.sqrt(weight)
    weight[(seen == 0).all(1)] = 0
    near = lambda c: np.concatenate([((part[:, None] - c[None]) ** 2).sum(-1).argmin(1)
                                     for part in np.array_split(seen, len(seen) // 4000 + 1)])
    centre = seen[np.random.default_rng(1).choice(len(seen), count - 1, replace=False, p=weight / weight.sum())]
    for _ in range(14):
        pick = near(centre)
        total = np.bincount(pick, weight, count - 1)
        for k in range(4):
            mean = np.bincount(pick, weight * seen[:, k], count - 1) / total.clip(1e-6)
            centre[:, k] = np.where(total > 0, mean, centre[:, k])
    centre = np.concatenate([np.zeros((1, 4), np.float32), centre])
    palette = np.concatenate([centre[:, :3] * 255 / centre[:, 3:].clip(1), centre[:, 3:]], 1).clip(0, 255).round()
    return palette.astype(np.uint8), near(centre)[back.reshape(-1)].astype(np.uint8).reshape(pixels.shape[:-1])


def save(path, pixels):
    """A PNG with 256 colours and no row filters, which is what pet.load reads."""
    palette, index = reduce(pixels)
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + row.tobytes() for row in index)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", *index.shape[::-1], 8, 3, 0, 0, 0))
                     + chunk(b"PLTE", palette[:, :3].tobytes()) + chunk(b"tRNS", palette[:, 3].tobytes())
                     + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
    print(path.name, path.stat().st_size, flush=True)


def main(args):
    build()
    if args[:1] == ["--still"]:
        hold_pose(pose(args[2] if len(args) > 2 else "rest", float(args[3]) if len(args) > 3 else 0))
        return render(Path(args[1]).resolve(), pet.WIDTH * 3, pet.HEIGHT * 3)
    pet.FRAMES.mkdir(exist_ok=True)
    spare = pet.FRAMES / "part.png"
    if not args:  # the picture the app shows, without its shadow and cut close
        hold_pose(pose("rest", 0))
        PARTS["shadow"].hide_render = True
        whole = render(spare, pet.WIDTH * 2, pet.HEIGHT * 2, 160)
        rows, columns = (np.flatnonzero((whole[:, :, 3] > 8).any(axis)) for axis in (1, 0))
        save(pet.FRAMES.parent / "web" / "yak.png", whole[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1])
        PARTS["shadow"].hide_render = False
    for clip in args or pet.CLIPS:
        count, frames = pet.CLIPS[clip], []
        for i in range(count):
            hold_pose(pose(clip, i / count))
            frames.append(render(spare, pet.WIDTH, pet.HEIGHT))
        save(pet.FRAMES / f"{clip}.png", np.concatenate(frames))
    spare.unlink()


if __name__ == "__main__":
    main(sys.argv[1:])
