extends "res://announcer_figure.gd"
## A spectator: the announcer's kinematic figure (announcer_figure.gd: the
## gyoji's shapes on its rig) in their own colours, with no face by default
## (`with_face`, set before adding; `face_info` picks the art) and no desk.
## Posed from spectator_poses.gd. Used live by the pose library's "Spectators"
## tab, for simulated (knocked-over) spectators and the crowd's --crowd-bake=0;
## the crowd (crowd.gd) otherwise draws them as MultiMeshes of crowd_mesh() (a
## seat's parts, each vertex tagged with its part, posed in the vertex shader:
## crowd.gdshaderinc, spectator_instances.gd), so a full house costs a few draws.
##
## Shimpan (judges) are spectators in a grey robe (Style-wise, `shimpan_robe`:
## the given colour's lightness, no hue), kneeling.

const SpectatorPoses = preload("res://spectator_poses.gd")

const ROBES := ["6b7fd7", "e07a5f", "81b29a", "f2cc8f", "9d7bd8", "5fa8d3", "d16b9d", "8a9a5b",
	"c96f53", "4f6d7a", "e9a6a6", "7e6b8f"]
const SKINS := ["#f6d5c0", "#efc3a4", "#e2a98a", "#c98d6b", "#a8714f", "#f3c9b8", "#d9a07e"]
const SHIMPAN_ROBE := Color("3a3b46")

static var _poses := {}     # pose name -> full points (Rig.load_all)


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


## How much a vertex of part b (crowd_mesh's order) at height y rises with a
## breath (crowd.gdshaderinc crowd_idle): arms, hands and head all of it, the
## legs and feet none, the torso more the higher it is between hips and shoulders.
static func _breath_weight(b: int, y: float, hip_y: float, sh_y: float) -> float:
	if b < 4 or b == 9 or b == 11 or b == HEAD_PART:
		return 1.0
	if b < HEAD_PART:
		return 0.0
	return clampf((y - hip_y) / maxf(sh_y - hip_y, 0.01), 0.0, 1.0)


## The parts in pose `n` (a name) as one mesh, each vertex's part (bone,
## announcer_figure.gd part_xforms() order) in UV2.x, its
## breath weight (_breath_weight) in UV2.y: surface 0 skin, 1 robe,
## low poly. The crowd's shader poses the parts (crowd.gdshaderinc). Built by
## a throwaway figure, a new mesh each call. `flipped` reverses the triangles'
## winding, for instances drawn mirrored.
static func crowd_mesh(n: String, host: Node, flipped := false) -> ArrayMesh:
	var fig = load("res://spectator.gd").new()
	fig.low_poly = true
	host.add_child(fig)
	var e := blended(n)
	fig.set_pose(e["p"], e["look"])
	var skin_parts: Array = fig.feet + fig.hands + [fig.head]
	var parts: Array = fig.limbs + [fig.feet[0], fig.hands[0], fig.feet[1], fig.hands[1], fig.head] + fig.torso
	var pts: PackedVector3Array = e["p"]
	var hip_y := (pts[Rig.HIP_L].y + pts[Rig.HIP_R].y) * 0.5
	var sh_y := (pts[Rig.SH_L].y + pts[Rig.SH_R].y) * 0.5
	var mesh := ArrayMesh.new()
	for k in 2:
		var verts := PackedVector3Array()
		var norms := PackedVector3Array()
		var uv2 := PackedVector2Array()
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
					var at := xf * vs[q]
					verts.append(at)
					norms.append((xf.basis * ns[q]).normalized())
					uv2.append(Vector2(b, _breath_weight(b, at.y, hip_y, sh_y)))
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
		a[Mesh.ARRAY_TEX_UV2] = uv2
		if flipped:
			for q in range(0, index.size(), 3):
				var tmp := index[q + 1]
				index[q + 1] = index[q + 2]
				index[q + 2] = tmp
		a[Mesh.ARRAY_INDEX] = index
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
	host.remove_child(fig)
	fig.free()
	return mesh
