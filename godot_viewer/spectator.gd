extends "res://announcer_figure.gd"
## A spectator: the announcer's kinematic figure (announcer_figure.gd: the
## gyoji's shapes on its rig) in their own colours, with no face by default
## (`with_face`, set before adding; `face_info` picks the art) and no desk.
## Posed from spectator_poses.gd. Used live by the pose library's "Spectators"
## tab; the crowd (crowd.gd) instead bakes each pose once (bake()) into one
## two-surface mesh (skin, robe) that every spectator in that pose shares, each
## with its own colours as surface overrides, so a full house costs a few draw
## calls per head instead of ~34.
##
## Moving (spectator_clips.gd: the cheer), a spectator swaps to its seat's
## skinned mesh (rig_mesh(): one bone per part, rigid, the same two surfaces)
## and an AnimationPlayer plays the clip on its own Skeleton3D (bone tracks
## from part_xforms()), so the C++ side does the per-frame work.
##
## Shimpan (judges) are spectators in a grey robe (Style-wise, `shimpan_robe`:
## the given colour's lightness, no hue), kneeling.

const SpectatorPoses = preload("res://spectator_poses.gd")

const ROBES := ["6b7fd7", "e07a5f", "81b29a", "f2cc8f", "9d7bd8", "5fa8d3", "d16b9d", "8a9a5b",
	"c96f53", "4f6d7a", "e9a6a6", "7e6b8f"]
const SKINS := ["#f6d5c0", "#efc3a4", "#e2a98a", "#c98d6b", "#a8714f", "#f3c9b8", "#d9a07e"]
const SHIMPAN_ROBE := Color("3a3b46")

static var _bakes := {}     # pose name -> ArrayMesh (surface 0 skin, 1 robe)
static var _poses := {}     # pose name -> full points (Rig.load_all)
static var _rigs := {}      # pose name -> {"mesh": skinned ArrayMesh, "skin": Skin, "bones": int}


func _init() -> void:
	with_face = false
	with_desk = false
	robe = Color(ROBES[0])
	skin = Color(SKINS[0])


static func shimpan_robe(c: Color) -> Color:
	var l := c.get_luminance()
	return Color(l, l, l)


## Every spectator pose in full (16 points each).
static func poses() -> Dictionary:
	if _poses.is_empty():
		_poses = Rig.load_all(SpectatorPoses.POSES)
	return _poses


func set_named_pose(n: String) -> void:
	var e := blended(n)
	set_pose(e["p"], e["look"])


## A pose by name, or a blend between two: "a>b@k" is k (0..1) of the way from
## a to b, every point lerped (bones stretch a little midway, unseen at speed);
## the look goes over at halfway.
static func blended(n: String) -> Dictionary:
	if not ">" in n:
		return poses()[n]
	var a: String = n.get_slice(">", 0)
	var rest: String = n.get_slice(">", 1)
	var b: String = rest.get_slice("@", 0)
	var k := float(rest.get_slice("@", 1))
	var pa: PackedVector3Array = poses()[a]["p"]
	var pb: PackedVector3Array = poses()[b]["p"]
	var p := PackedVector3Array()
	p.resize(pa.size())
	for i in pa.size():
		p[i] = pa[i].lerp(pb[i], k)
	return {"p": p, "look": poses()[b if k >= 0.5 else a]["look"]}


## Pose `n` (a name, or a blend: blended()) as one mesh: every part's triangles moved into the spectator's frame,
## skin parts in surface 0, robe parts in surface 1. Built once per pose by a
## throwaway figure; shared by every spectator in that pose.
static func bake(n: String, host: Node) -> ArrayMesh:
	if _bakes.has(n):
		return _bakes[n]
	var fig = load("res://spectator.gd").new()
	fig.skin = Color(1, 0, 0)        # only to tell the parts apart
	fig.robe = Color(0, 0, 1)
	host.add_child(fig)
	fig.set_named_pose(n)
	var tools := [SurfaceTool.new(), SurfaceTool.new()]
	for st in tools:
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for c in fig.get_children():
		if not (c is MeshInstance3D and c.visible):
			continue
		var mi := c as MeshInstance3D
		var col: Color = (mi.material_override as ShaderMaterial).get_shader_parameter("albedo")
		var k := 0 if col.r > col.b else 1
		for s in mi.mesh.get_surface_count():
			tools[k].append_from(mi.mesh, s, mi.transform)
	var out := ArrayMesh.new()
	for st in tools:
		st.index()
		st.commit(out)
	host.remove_child(fig)
	fig.free()
	_bakes[n] = out
	return out


## The parts in pose `n` (a name) as one skinned mesh, each part a bone of its
## own, rigid (weight 1): surface 0 skin, 1 robe, as bake(). Any pose of the same
## parts (every pose) can then be shown by setting the bones to part_xforms()
## (announcer_figure.gd). Built once per pose by a throwaway figure.
static func rig_mesh(n: String, host: Node) -> Dictionary:
	if _rigs.has(n):
		return _rigs[n]
	var fig = load("res://spectator.gd").new()
	host.add_child(fig)
	var e := blended(n)
	fig.set_pose(e["p"], e["look"])
	var skin_parts: Array = fig.feet + fig.hands + [fig.head]
	var parts: Array = fig.limbs + [fig.feet[0], fig.hands[0], fig.feet[1], fig.hands[1], fig.head] + fig.torso
	var skin := Skin.new()
	for b in parts.size():
		skin.add_bind(b, (parts[b] as Node3D).transform.affine_inverse())
	var mesh := ArrayMesh.new()
	for k in 2:
		var verts := PackedVector3Array()
		var norms := PackedVector3Array()
		var bones := PackedInt32Array()
		var weights := PackedFloat32Array()
		var index := PackedInt32Array()
		for b in parts.size():
			var mi: MeshInstance3D = parts[b]
			if (mi in skin_parts) != (k == 0):
				continue
			var xf := mi.transform
			for s in mi.mesh.get_surface_count():
				var arr: Array = mi.mesh.surface_get_arrays(s)
				var vs: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
				var ns: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
				var off := verts.size()
				for q in vs.size():
					verts.append(xf * vs[q])
					norms.append((xf.basis * ns[q]).normalized())
					bones.append_array([b, 0, 0, 0])
					weights.append_array([1.0, 0.0, 0.0, 0.0])
				var idx = arr[Mesh.ARRAY_INDEX]
				if idx == null or (idx as PackedInt32Array).is_empty():
					for q in vs.size():
						index.append(off + q)
				else:
					for q in (idx as PackedInt32Array):
						index.append(off + q)
		var a := []
		a.resize(Mesh.ARRAY_MAX)
		a[Mesh.ARRAY_VERTEX] = verts
		a[Mesh.ARRAY_NORMAL] = norms
		a[Mesh.ARRAY_BONES] = bones
		a[Mesh.ARRAY_WEIGHTS] = weights
		a[Mesh.ARRAY_INDEX] = index
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
	host.remove_child(fig)
	fig.free()
	_rigs[n] = {"mesh": mesh, "skin": skin, "bones": parts.size()}
	return _rigs[n]


## A Skeleton3D with rig_mesh()'s bones ("b0", "b1", ...), all roots.
static func skeleton() -> Skeleton3D:
	var sk := Skeleton3D.new()
	sk.name = "Skel"
	for b in PARTS:
		sk.add_bone("b%d" % b)
	return sk
