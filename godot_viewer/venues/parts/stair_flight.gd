@tool
extends "res://venues/venue_part.gd"
## A straight flight of solid concrete stairs (reusable): from `top` down to
## the floor at `bottom` (both in this node's frame; y of `bottom` is the
## floor's), `width` wide, every step its own block down to the floor, with a
## handrail down the middle (posts, a round rail at `rail_height` over the
## nosings, bent down at both ends). With `dome` set (geodesic_dome.gd), the
## top is the dome's landing (its door()), and `bottom` only gives how far in
## the flight ends: `reach` m from the middle, on the door's bearing.

@export var dome: NodePath:
	set(v):
		dome = v
		changed()
@export var top := Vector3(0, 4, 14):
	set(v):
		top = v
		changed()
@export var bottom := Vector3(0, 0, 6.5):
	set(v):
		bottom = v
		changed()
@export var reach := 6.4:                 # m from the middle to the foot of the flight (with `dome`)
	set(v):
		reach = v
		changed()
@export var width := 2.6:
	set(v):
		width = v
		changed()
@export var riser := 0.18:                # m, about (a whole number fits the rise)
	set(v):
		riser = v
		changed()
@export var rail_height := 0.9
@export var post_every := 1.6             # m along the flight
@export var step_role := "paper"
@export var nose_round := 0.04           # m: each step's edges rounded to this (0: sharp)
@export var nosing_role := "tint"         # a thin strip on each nosing: the stair reads as steps from afar
@export var rail_role := "shade"


func _ends() -> Array:
	var t := top
	var b := bottom
	if not dome.is_empty() and has_node(dome):
		var dn := get_node(dome)
		var d: Dictionary = dn.door()
		if not d.is_empty():
			var xf: Transform3D = global_transform.affine_inverse() * dn.global_transform
			t = xf * (d["inner"] as Vector3)
			var o: Vector3 = xf.basis * (d["out"] as Vector3)
			b = Vector3(o.x, 0, o.z).normalized() * reach
			b.y = 0.0
	return [t, b]


func _make(v: Node) -> void:
	var e := _ends()
	var t: Vector3 = e[0]
	var b: Vector3 = e[1]
	var flat := Vector3(t.x - b.x, 0, t.z - b.z)
	var run := flat.length()
	if run < 0.5:
		return
	var out := flat / run                # up the flight
	var side := Vector3.UP.cross(out)
	var rise := t.y - b.y
	var n := maxi(int(round(rise / riser)), 1)
	var r := rise / n
	var g := run / n
	var bs := Basis(side, Vector3.UP, out)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var nose := SurfaceTool.new()
	nose.begin(Mesh.PRIMITIVE_TRIANGLES)
	var hw := width * 0.5
	for k in n:
		# step k: its tread from k*g to (k+1)*g along the run, its top (k+1)*r
		var h := (k + 1) * r
		var rr := minf(nose_round, minf(g, r) * 0.4)
		if rr > 0.0:
			# a rounded block, running on under the next step and down under the floor so only
			# its front and side edges show rounded
			var d := g + (rr if k < n - 1 else 0.0)
			var hh := h + rr
			var c2 := b + out * (g * k + d * 0.5) + Vector3(0, h - hh * 0.5, 0)
			put_box(v, Vector3(width, hh, d), step_role, Transform3D(bs, c2), rr, 0.01)
		else:
			var c := b + out * (g * (k + 0.5)) + Vector3(0, h * 0.5, 0)
			VenueMesh.box_into(st, c, side * hw, Vector3(0, h * 0.5, 0), out * g * 0.5)
		var nc := b + out * (g * k + 0.04 + rr) + Vector3(0, h + 0.004, 0)
		VenueMesh.box_into(nose, nc, side * (hw - 0.02), Vector3(0, 0.006, 0), out * 0.04)
	if nose_round <= 0.0:
		put_mesh(st.commit(), _toon(v, step_role, 0.0), Transform3D.IDENTITY, 0.01, v)
	put_mesh(nose.commit(), _toon(v, nosing_role, 0.0))
	# the handrail down the middle: posts, the rail, bent down at the ends
	var rail := SurfaceTool.new()
	rail.begin(Mesh.PRIMITIVE_TRIANGLES)
	var p0 := b + out * (g * 0.5) + Vector3(0, r, 0)          # the first nosing's middle
	var p1 := b + out * (run - g * 0.5) + Vector3(0, rise, 0)
	var up := Vector3(0, rail_height, 0)
	var posts := maxi(int(ceil((p1 - p0).length() / post_every)), 1)
	for k in posts + 1:
		var q := p0.lerp(p1, float(k) / posts)
		var stepped := Vector3(q.x, b.y + ceil((q - b).dot(out) / g) * r, q.z)
		VenueMesh.tube_into(rail, stepped, q + up, 0.025, 8)
	VenueMesh.tube_into(rail, p0 + up, p1 + up, 0.035, 10)
	VenueMesh.tube_into(rail, p0 + up, p0 + up - out * 0.3 + Vector3(0, -0.25, 0), 0.035, 10)
	VenueMesh.tube_into(rail, p1 + up, p1 + up + out * 0.3, 0.035, 10)
	put_mesh(rail.commit(), _toon(v, rail_role, 0.0), Transform3D.IDENTITY, 0.008, v)
