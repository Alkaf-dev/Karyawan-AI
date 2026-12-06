"""Blender (4.5) batch script: Hunyuan3D shape + library PNG -> coloured, rigged, animated GLB.

blender -b -P rig_character_blender.py -- shape.glb front.png back.png ual.glb out.glb [preview_dir] [voxel]

Called by convert_character.py; also takes textured GLBs (their UVs and texture are kept).

- colours: vertex colours projected from the front PNG and a guessed back view, with a
  visibility test so hidden surfaces take the colour of their nearest visible neighbour;
- rig: the CC0 Universal Animation Library skeleton, its joints moved to chibi proportions;
- weights: distance-based over spine/head/legs only. Arms ride on the chest, so whatever the
  character carries (tablet, phone, coffee) stays in its hands exactly as drawn.
"""
import math
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1 :]
SHAPE, FRONT, BACK, UAL, OUT = argv[:5]
PREVIEW = argv[5] if len(argv) > 5 else ""
TARGET_FACES = 24000
VOXEL = float(argv[6]) if len(argv) > 6 else 0.005

# chibi landmarks as a fraction of total height (from the library sheet's proportions)
CHIBI = {"ankle": 0.035, "knee": 0.13, "hip": 0.27, "chest": 0.43, "neck": 0.50, "chin": 0.53, "top": 1.0}
LEG_X = 0.058
KEEP_ACTIONS = [
    "Idle_Loop",
    "Idle_Talking_Loop",
    "Walk_Loop",
    "Walk_Formal_Loop",
    "Sitting_Enter",
    "Sitting_Idle_Loop",
    "Sitting_Talking_Loop",
    "Sitting_Exit",
    "Interact",
]
DEFORM = [
    "DEF-hips",
    "DEF-spine.001",
    "DEF-spine.002",
    "DEF-spine.003",
    "DEF-neck",
    "DEF-head",
    "DEF-thigh.L",
    "DEF-shin.L",
    "DEF-foot.L",
    "DEF-toe.L",
    "DEF-thigh.R",
    "DEF-shin.R",
    "DEF-foot.R",
    "DEF-toe.R",
]

bpy.ops.wm.read_factory_settings(use_empty=True)


def load_image(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1]  # top row first
    return px


def bbox(alpha):
    ys, xs = np.nonzero(alpha > 0.5)
    return xs.min(), xs.max(), ys.min(), ys.max()


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


# ------------------------------------------------------------------ shape
bpy.ops.import_scene.gltf(filepath=SHAPE)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
mesh = meshes[0]
bpy.context.view_layer.objects.active = mesh
if len(meshes) > 1:
    bpy.ops.object.join()
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
# textured input (e.g. Meshy): keep its UVs and texture; untextured (Hunyuan): remesh and paint from the PNG
TEXTURED = bool(mesh.data.uv_layers) and any(
    node.type == "TEX_IMAGE" for m in mesh.data.materials if m and m.use_nodes for node in m.node_tree.nodes
)
print("textured", TEXTURED)

# drop floating crumbs (tiny loose pieces) so they do not skew the bounds
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.separate(type="LOOSE")
bpy.ops.object.mode_set(mode="OBJECT")
parts = [o for o in bpy.context.scene.objects if o.type == "MESH"]
largest = max(len(o.data.vertices) for o in parts)
keep = [o for o in parts if len(o.data.vertices) >= largest * 0.01]
for o in parts:
    if o not in keep:
        bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.object.select_all(action="DESELECT")
for o in keep:
    o.select_set(True)
mesh = max(keep, key=lambda o: len(o.data.vertices))
bpy.context.view_layer.objects.active = mesh
if len(keep) > 1:
    bpy.ops.object.join()

front = load_image(FRONT)
back = load_image(BACK)
fx0, fx1, fy0, fy1 = bbox(front[..., 3])


def silhouette_score(verts, flip):
    """IoU between the mesh's front projection and the PNG alpha (flip = mesh faces +Y)."""
    xs = verts[:, 0] * (-1 if flip else 1)
    zs = verts[:, 2]
    u = (xs - xs.min()) / (xs.max() - xs.min())
    v = 1 - (zs - zs.min()) / (zs.max() - zs.min())
    grid = np.zeros((64, 64), bool)
    grid[np.clip((v * 63).astype(int), 0, 63), np.clip((u * 63).astype(int), 0, 63)] = True
    crop = front[fy0 : fy1 + 1, fx0 : fx1 + 1, 3] > 0.5
    ys = np.linspace(0, crop.shape[0] - 1, 64).astype(int)
    xs_ = np.linspace(0, crop.shape[1] - 1, 64).astype(int)
    ref = crop[np.ix_(ys, xs_)]
    return (grid & ref).sum() / max(1, (grid | ref).sum())


verts = np.array([v.co[:] for v in mesh.data.vertices])
# the PNG is drawn with a slight 3/4 turn; pick the facing whose silhouette matches better
if silhouette_score(verts, True) > silhouette_score(verts, False):
    mesh.rotation_euler[2] = math.pi
    bpy.ops.object.transform_apply(rotation=True)
    print("rotated 180 to face -Y")

# normalise: height 1, feet on the ground, centred
verts = np.array([v.co[:] for v in mesh.data.vertices])
lo, hi = verts.min(0), verts.max(0)
scale = 1.0 / (hi[2] - lo[2])
mesh.location = (-(lo[0] + hi[0]) / 2 * scale, -(lo[1] + hi[1]) / 2 * scale, -lo[2] * scale)
mesh.scale = (scale, scale, scale)
bpy.ops.object.transform_apply(location=True, scale=True)

if not TEXTURED:
    # rebuild as a clean manifold (the voxel soup is not a valid mesh), then smooth the stair-steps
    remesh = mesh.modifiers.new("remesh", "REMESH")
    remesh.mode = "VOXEL"
    remesh.voxel_size = VOXEL
    remesh.use_smooth_shade = True
    bpy.ops.object.modifier_apply(modifier=remesh.name)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.separate(type="LOOSE")
    bpy.ops.object.mode_set(mode="OBJECT")
    parts = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    mesh = max(parts, key=lambda o: len(o.data.vertices))
    for o in parts:
        if o is not mesh:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.view_layer.objects.active = mesh
    mesh.select_set(True)
    smooth = mesh.modifiers.new("smooth", "CORRECTIVE_SMOOTH")
    smooth.factor = 0.8
    smooth.iterations = 6
    smooth.use_only_smooth = True
    bpy.ops.object.modifier_apply(modifier=smooth.name)

# decimate
faces = len(mesh.data.polygons)
if faces > TARGET_FACES:
    mod = mesh.modifiers.new("dec", "DECIMATE")
    mod.ratio = TARGET_FACES / faces
    bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.ops.object.shade_smooth()
print("faces", faces, "->", len(mesh.data.polygons))
me = mesh.data
n = len(me.vertices)
co = np.array([v.co[:] for v in me.vertices])

# ------------------------------------------------------------------ colours
if TEXTURED:
    # keep the texture light: 1024 px is plenty for an office figure
    for img in bpy.data.images:
        if img.size[0] > 1024:
            img.scale(1024, 1024)
else:
    nor = np.array([v.normal[:] for v in me.vertices])
    xmin, xmax = co[:, 0].min(), co[:, 0].max()
    bvh = BVHTree.FromObject(mesh, bpy.context.evaluated_depsgraph_get())


    def sample(img, x0, x1, y0, y1, u, v):
        """u, v in 0..1 over the alpha bbox; returns rgb (n,3)."""
        px = np.clip((x0 + u * (x1 - x0)).astype(int), 0, img.shape[1] - 1)
        py = np.clip((y0 + v * (y1 - y0)).astype(int), 0, img.shape[0] - 1)
        rgba = img[py, px]
        return rgba[:, :3], rgba[:, 3]


    u = (co[:, 0] - xmin) / (xmax - xmin)
    v = 1 - co[:, 2]  # height is 1 after normalising
    bx0, bx1, by0, by1 = bbox(back[..., 3])
    front_rgb, front_a = sample(front, fx0, fx1, fy0, fy1, u, v)
    back_rgb, back_a = sample(back, bx0, bx1, by0, by1, 1 - u, v)


    def visible(direction):
        d = Vector(direction)
        out = np.zeros(n, bool)
        for i in range(n):
            origin = Vector(co[i]) + d * 0.004
            hit = bvh.ray_cast(origin, d, 5.0)
            out[i] = hit[0] is None
        return out


    vis_f = visible((0, -1, 0))
    vis_b = visible((0, 1, 0))
    wf = np.where(vis_f, np.clip(-nor[:, 1], 0, 1) + 0.05, 0) * (front_a > 0.2)
    wb = np.where(vis_b, np.clip(nor[:, 1], 0, 1) + 0.05, 0) * (back_a > 0.2)
    wsum = wf + wb
    color = np.where(
        wsum[:, None] > 1e-4,
        (front_rgb * wf[:, None] + back_rgb * wb[:, None]) / np.maximum(wsum, 1e-4)[:, None],
        0,
    )
    known = wsum > 1e-4
    # flood unknown vertices from their mesh neighbours
    edges = np.array([e.vertices[:] for e in me.edges])
    for _ in range(200):
        if known.all():
            break
        a, b = edges[:, 0], edges[:, 1]
        acc = np.zeros((n, 3))
        cnt = np.zeros(n)
        m1 = known[b] & ~known[a]
        np.add.at(acc, a[m1], color[b[m1]])
        np.add.at(cnt, a[m1], 1)
        m2 = known[a] & ~known[b]
        np.add.at(acc, b[m2], color[a[m2]])
        np.add.at(cnt, b[m2], 1)
        new = cnt > 0
        color[new] = acc[new] / cnt[new, None]
        known |= new
    print("coloured", int(known.sum()), "/", n)
    # soften projection speckle: a few rounds of neighbour averaging
    for _ in range(3):
        acc = color.copy()
        cnt = np.ones(n)
        np.add.at(acc, edges[:, 0], color[edges[:, 1]])
        np.add.at(cnt, edges[:, 0], 1)
        np.add.at(acc, edges[:, 1], color[edges[:, 0]])
        np.add.at(cnt, edges[:, 1], 1)
        color = acc / cnt[:, None]

    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    lin = srgb_to_linear(np.clip(color, 0, 1))
    attr.data.foreach_set("color", np.hstack([lin, np.ones((n, 1))]).astype(np.float32).ravel())
    me.color_attributes.active_color = attr

    mat = bpy.data.materials.new("Character")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
    me.materials.clear()
    me.materials.append(mat)

# ------------------------------------------------------------------ rig
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=UAL)
imported = [o for o in bpy.data.objects if o not in before]
rig = [o for o in imported if o.type == "ARMATURE"][0]
for o in imported:
    if o.type == "MESH":
        bpy.data.objects.remove(o, do_unlink=True)
rig.name = "Rig"
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

bones = rig.data.bones
mw = rig.matrix_world


def wz(name, tail=False):
    b = bones[name]
    return (mw @ (b.tail_local if tail else b.head_local)).z


src_marks = [
    0.0,
    wz("DEF-foot.L"),
    wz("DEF-shin.L"),
    wz("DEF-thigh.L"),
    wz("DEF-spine.003"),
    wz("DEF-neck"),
    wz("DEF-head"),
    wz("DEF-head", tail=True),
]
dst_marks = [0.0, CHIBI["ankle"], CHIBI["knee"], CHIBI["hip"], CHIBI["chest"], CHIBI["neck"], CHIBI["chin"], CHIBI["top"]]
print("ual marks", [round(m, 3) for m in src_marks])
src_height = wz("DEF-head", tail=True)
hip_scale = CHIBI["hip"] / wz("DEF-thigh.L")
body_scale = (CHIBI["neck"] - CHIBI["hip"]) / (wz("DEF-neck") - wz("DEF-thigh.L"))


def map_z(z):
    return float(np.interp(z, src_marks, dst_marks, right=dst_marks[-1] + (z - src_marks[-1]) * 0.5))


leg_half = abs((mw @ bones["DEF-thigh.L"].head_local).x)
bpy.ops.object.mode_set(mode="EDIT")
for eb in rig.data.edit_bones:
    for end in ("head", "tail"):
        p = getattr(eb, end).copy()
        q = Vector((p.x, p.y, map_z(p.z)))
        is_leg = any(k in eb.name for k in ("thigh", "shin", "foot", "toe"))
        if is_leg:
            side = 1 if p.x >= 0 else -1
            q.x = side * LEG_X + (p.x - side * leg_half) * hip_scale
            q.y = p.y * hip_scale
        else:
            q.x = p.x * body_scale * 1.4
            q.y = p.y * body_scale
        setattr(eb, end, q)
bpy.ops.object.mode_set(mode="OBJECT")

# root/hips translation keys were authored for a 1.8 m mannequin
for action in list(bpy.data.actions):
    if action.name not in KEEP_ACTIONS:
        bpy.data.actions.remove(action)
        continue
    for fc in action.fcurves:
        if fc.data_path.endswith(".location") or fc.data_path == "location":
            for kp in fc.keyframe_points:
                kp.co.y *= hip_scale
                kp.handle_left.y *= hip_scale
                kp.handle_right.y *= hip_scale
        # arms keep the drawn pose: drop arm, hand and finger animation
        if any(k in fc.data_path for k in ("shoulder", "upper_arm", "forearm", "hand", "f_", "thumb")):
            action.fcurves.remove(fc)
print("actions", [a.name for a in bpy.data.actions])

# ------------------------------------------------------------------ weights
segs = []
for name in DEFORM:
    b = rig.data.bones[name]
    segs.append((name, np.array((mw @ b.head_local)[:]), np.array((mw @ b.tail_local)[:])))


def seg_dist(p, a, b):
    ab = b - a
    t = np.clip(((p - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
    return np.linalg.norm(p - (a + t[:, None] * ab), axis=1)


D = np.stack([seg_dist(co, a, b) for _, a, b in segs], axis=1)
W = 1.0 / (D**4 + 1e-7)
hip_z = CHIBI["hip"]
for j, (name, _, _) in enumerate(segs):
    if any(k in name for k in ("thigh", "shin", "foot", "toe")):
        # legs only move what is below the hips
        W[:, j] *= np.clip((hip_z + 0.01 - co[:, 2]) / 0.05, 0, 1)
    if name == "DEF-head":
        W[:, j] *= np.clip((co[:, 2] - CHIBI["neck"]) / 0.03, 0, 1) * 4
# keep the 3 strongest
order = np.argsort(-W, axis=1)
mask = np.zeros_like(W, bool)
np.put_along_axis(mask, order[:, :3], True, axis=1)
W = np.where(mask, W, 0)
W /= W.sum(1, keepdims=True)

for b in rig.data.bones:
    b.use_deform = b.name in DEFORM
for j, (name, _, _) in enumerate(segs):
    vg = mesh.vertex_groups.new(name=name)
    for i in np.nonzero(W[:, j] > 0.001)[0]:
        vg.add([int(i)], float(W[i, j]), "REPLACE")
mesh.parent = rig
arm_mod = mesh.modifiers.new("Armature", "ARMATURE")
arm_mod.object = rig

# ------------------------------------------------------------------ export
rig.animation_data_create()
for action in bpy.data.actions:
    track = rig.animation_data.nla_tracks.new()
    track.name = action.name
    track.strips.new(action.name, int(action.frame_range[0]), action)
    track.mute = True

bpy.ops.object.select_all(action="DESELECT")
mesh.select_set(True)
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.export_scene.gltf(
    filepath=OUT,
    export_format="GLB",
    use_selection=True,
    export_animations=True,
    export_animation_mode="ACTIONS",
    export_vertex_color="ACTIVE",
    export_all_vertex_colors=False,
    export_skins=True,
    export_morph=False,
    export_apply=False,
    export_yup=True,
    export_image_format="JPEG" if TEXTURED else "AUTO",
    export_jpeg_quality=88,
)
print("exported", OUT)

# ------------------------------------------------------------------ preview renders
if PREVIEW:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE" if TEXTURED else "VERTEX"
    scene.render.resolution_x = 360
    scene.render.resolution_y = 480
    scene.render.film_transparent = True
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 1.25
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    shots = [("Idle_Loop", 0, 0), ("Idle_Loop", 0, 180), ("Idle_Loop", 0, 45), ("Walk_Loop", 8, 45), ("Walk_Loop", 24, 45), ("Sitting_Idle_Loop", 0, 45), ("Sitting_Idle_Loop", 0, 90)]
    for action_name, frame, yaw in shots:
        rig.animation_data.action = bpy.data.actions[action_name]
        scene.frame_set(int(bpy.data.actions[action_name].frame_range[0]) + frame)
        a = math.radians(yaw)
        cam.location = (math.sin(a) * 4, -math.cos(a) * 4, 0.5)
        cam.rotation_euler = (math.radians(90), 0, a)
        scene.render.filepath = f"{PREVIEW}/{action_name}-{frame}-{yaw}.png"
        bpy.ops.render.render(write_still=True)
    print("previews", PREVIEW)
