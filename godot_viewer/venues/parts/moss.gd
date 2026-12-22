@tool
extends "res://venues/venue_part.gd"
## Moss carpets (reusable): flat mats of moss of an even thickness over the
## stone, their edges straight lines, bending down over the stone's edges
## rather than sticking out into the air. Every mesh another part marked
## "mossy" (set_meta("mossy", true): tiers, paving, walls, ruins, tōrō) whose
## material is stone.gdshader gets a stack of `layers` shells (moss_shell.gdshader):
## copies of it with normals averaged by position (so the shell stays closed
## round hard edges), pushed out `lift` to `lift` + `thick`. A 3D Voronoi of
## `cell` m decides where the moss is, a whole cell at a time, from patch
## noise at the cell's point plus the stone's own `moss_amount` (a little more
## near the floor), past `threshold`: mossy neighbours join into one carpet.
## The top shell is the carpet (`line_w` > 0: an ink line along its outer
## edge), the lower ones its side. The stone's own painted moss (stone.gdshader) is turned off
## under it, but for the mortar's (`moss_side`), which stays. Still: moss
## doesn't sway. Put it after the parts it covers (the venue builds in order).
## `root` (set from code) keeps it to the meshes under one node, its shells under
## this node (a training room's wall, so they cut away with it), and a mesh marked
## "moss_any" is covered whatever its material (room_clay.gdshader's earth),
## the moss settings the stone's material would carry at their defaults.

const Kit = preload("res://venues/forest_kit.gd")
const StoneShader = preload("res://venues/stone.gdshader")
const ShellShader = preload("res://venues/moss_shell.gdshader")

@export var cell := 0.36:
	set(v):
		cell = v
		changed()
@export var thick := 0.036:
	set(v):
		thick = v
		changed()
@export var lift := 0.004:                   # m the lowest shell stands off the stone
	set(v):
		lift = v
		changed()
@export var layers := 5:
	set(v):
		layers = maxi(v, 1)
		changed()
@export var threshold := 1.2:                # noise + the stone's moss_amount must pass this
	set(v):
		threshold = v
		changed()
@export var creep_bonus := 0.3:              # added within moss_creep of the floor
	set(v):
		creep_bonus = v
		changed()
@export var line_w := 0.0:                  # m: an ink line along the carpet's outer edge (0: none)
	set(v):
		line_w = v
		changed()
@export var role := "moss_light"
@export var side_role := "moss"

var root: Node = null       # only the meshes under this node (null: the whole venue)


func _make(v: Node) -> void:
	if v == null:
		return
	var meshes: Array = []
	_mossy(root if root else v, meshes)
	var shells := {}            # source material -> the shell material chain
	var cache := {}             # source mesh -> its shell mesh
	var inv := global_transform.affine_inverse()
	for mi in meshes:
		var src: ShaderMaterial = mi.material_override
		if _param(src, "moss_side", 0.0) > 0.0:
			continue            # (the mortar keeps its painted moss)
		if src.shader == StoneShader:
			src.set_shader_parameter("moss_paint", 0.0)
		if not shells.has(src):
			shells[src] = _chain(v, src)
		if not cache.has(mi.mesh):
			cache[mi.mesh] = _shell(mi.mesh)
		var sh := MeshInstance3D.new()
		sh.mesh = cache[mi.mesh]
		sh.material_override = shells[src]
		sh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		put(sh, inv * mi.global_transform)


## The layers as one material and its next passes, bottom to top.
func _chain(v: Node, src: ShaderMaterial) -> ShaderMaterial:
	var first: ShaderMaterial = null
	var last: ShaderMaterial = null
	for i in layers:
		var m := ShaderMaterial.new()
		m.shader = ShellShader
		m.set_shader_parameter("layer", float(i + 1) / layers)
		for k in ["cell", "thick", "lift", "threshold", "creep_bonus", "line_w"]:
			m.set_shader_parameter(k, get(k))
		m.set_shader_parameter("amount", _param(src, "moss_amount", 0.5))
		m.set_shader_parameter("scale", _param(src, "moss_scale", 1.4))
		m.set_shader_parameter("creep", _param(src, "moss_creep", 0.3))
		m.set_shader_parameter("floor_y", _param(src, "moss_floor", -0.5))
		m.set_shader_parameter("top_color", v.tone(role))
		m.set_shader_parameter("side_color", v.tone(side_role))
		m.set_shader_parameter("line_color", Kit.line_color(v, v.tone(side_role)))
		m.set_shader_parameter("shade", Style.SHADE)
		if last:
			last.next_pass = m
		else:
			first = m
		last = m
	return first


static func _param(m: ShaderMaterial, k: String, dflt: float) -> float:
	var x = m.get_shader_parameter(k)
	return float(x) if x != null else dflt


## `mesh` with every vertex's normal averaged over all vertices at its
## position (as VenueMesh.hull_outline's), so pushing it out keeps it closed.
static func _shell(mesh: Mesh) -> ArrayMesh:
	var sums := {}
	var verts: Array = []
	for s in mesh.get_surface_count():
		var arr := mesh.surface_get_arrays(s)
		var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var nor: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
		var idx = arr[Mesh.ARRAY_INDEX]
		var order: Array = Array(idx) if idx is PackedInt32Array and idx.size() > 0 else range(pos.size())
		for i in order:
			var key := Vector3i(roundi(pos[i].x * 1000.0), roundi(pos[i].y * 1000.0), roundi(pos[i].z * 1000.0))
			sums[key] = sums.get(key, Vector3.ZERO) + nor[i]
			verts.append([pos[i], key])
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for e in verts:
		st.set_normal((sums[e[1]] as Vector3).normalized())
		st.add_vertex(e[0])
	return st.commit()


func _mossy(n: Node, out: Array) -> void:
	for c in n.get_children():
		if c == self:
			continue
		if c is MeshInstance3D and c.has_meta("mossy"):
			var m = c.material_override
			if m is ShaderMaterial and ((m as ShaderMaterial).shader == StoneShader or c.has_meta("moss_any")):
				out.append(c)
		_mossy(c, out)
