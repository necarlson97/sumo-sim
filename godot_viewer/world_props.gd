extends Node3D
## The live world map's little things (world_map.gd), from world.json "props"
## (sumo/worldprops.py): lollipop trees, pines, palms and bushes swaying in the
## breeze, a cluster of pastel houses round each stable, a torii on each main
## island's shore, a stone portal at each subway tunnel mouth (`portals`, from
## world_map_overlay.gd), and boats sailing to and fro (they slow, swing round and
## head back at each end). All toon-flat (world_prop.gdshader), one MultiMesh
## per mesh part. Boat states are read by world_map_overlay.gd for the wakes.

const Style = preload("res://style.gd")

const LIFT := 0.03          # world_terrain.gdshader `lift`
const SCALE := 1.8          # every prop's size (meshes are built ~1 unit tall; the map is 100 across)
const BOAT_SCALE := 0.66
const BOAT_PACE := 0.3     # speed share of the exported one (small boats go slowly)

const GREENS := [Color(0.42, 0.77, 0.58), Color(0.36, 0.71, 0.56), Color(0.5, 0.8, 0.55)]
const PINE := Color(0.3, 0.62, 0.62)
const PALM := Color(0.55, 0.82, 0.5)
const BUSH := Color(0.7, 0.78, 0.48)
const TRUNK := Color(0.78, 0.6, 0.52)
const HOUSES := [Color("ffc2ad"), Color("ffe08a"), Color("a9c9ff"), Color("cfb8ea"), Color("9fe0c4"), Color("fbf8f3")]
const ROOFS := [Color("ff8a6b"), Color("e86f6f"), Color("6f8fd8"), Color("8f74c8")]
const TORII := Color(0.95, 0.38, 0.3)
const PORTAL := Color(0.72, 0.72, 0.75)        # a tunnel portal's stone
const PORTAL_MOUTH := Color(0.16, 0.16, 0.22)  # its dark inside
const PORTAL_SIZE := 1.4                       # times SCALE (the meshes are ~1 unit across)

var world                   # world_map.gd
var boats := []             # {a: Vector3, b: Vector3, length, speed, node} ; state: pos, dir, pace
var _mats := []             # every material, for t


func build(w) -> void:
	world = w
	var props: Dictionary = w.data.get("props", {})
	_trees(props.get("trees", []))
	_houses(props.get("houses", []))
	_torii(props.get("torii", []))
	_boats(props.get("boats", []))


func _mat(sway := 0.0, height := 1.0, albedo := Color.WHITE) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://world_prop.gdshader")
	m.set_shader_parameter("sway", sway)
	m.set_shader_parameter("sway_height", height)
	m.set_shader_parameter("albedo", albedo)
	_mats.append(m)
	return m


## One MultiMesh of `mesh`, its instances' transforms and colours.
func _multi(mesh: Mesh, xforms: Array, colours: Array, mat: Material) -> void:
	if xforms.is_empty():
		return
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.mesh = mesh
	mm.instance_count = xforms.size()
	for i in xforms.size():
		mm.set_instance_transform(i, xforms[i])
		mm.set_instance_color(i, colours[i])
	var mi := MultiMeshInstance3D.new()
	mi.multimesh = mm
	mi.material_override = mat
	add_child(mi)


func _base(x: float, y: float, turn: float, s: float) -> Transform3D:
	var p: Vector3 = world.ground(x, y, LIFT)
	return Transform3D(Basis(Vector3.UP, turn).scaled(Vector3.ONE * s * SCALE), p)


func _sphere(r: float, h: float) -> SphereMesh:
	var m := SphereMesh.new()
	m.radius = r
	m.height = h
	m.radial_segments = 14
	m.rings = 7
	return m


func _cyl(top: float, bottom: float, h: float, seg := 10) -> CylinderMesh:
	var m := CylinderMesh.new()
	m.top_radius = top
	m.bottom_radius = bottom
	m.height = h
	m.radial_segments = seg
	m.rings = 1
	return m


func _trees(trees: Array) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 4242
	var trunk_x := []
	var trunk_c := []
	var parts := {"round": [[], []], "pine": [[], []], "palm": [[], []], "bush": [[], []]}
	for tr in trees:
		var kind: String = tr[2]
		var s: float = tr[3]
		var b := _base(tr[0], tr[1], rng.randf() * TAU, s)
		match kind:
			"round":
				trunk_x.append(b * Transform3D(Basis(), Vector3(0, 0.22, 0)))
				trunk_c.append(TRUNK)
				parts["round"][0].append(b * Transform3D(Basis(), Vector3(0, 0.62, 0)))
				parts["round"][1].append(GREENS[rng.randi() % GREENS.size()])
			"pine":
				trunk_x.append(b * Transform3D(Basis().scaled(Vector3(0.8, 0.6, 0.8)), Vector3(0, 0.13, 0)))
				trunk_c.append(TRUNK)
				parts["pine"][0].append(b * Transform3D(Basis(), Vector3(0, 0.6, 0)))
				parts["pine"][1].append(PINE.lerp(Color.WHITE, rng.randf() * 0.12))
			"palm":
				var lean := Basis(Vector3.RIGHT, 0.25)
				trunk_x.append(b * Transform3D(lean.scaled(Vector3(0.7, 1.7, 0.7)), Vector3(0, 0.36, 0)))
				trunk_c.append(TRUNK.lerp(Color.WHITE, 0.15))
				parts["palm"][0].append(b * Transform3D(Basis(), Vector3(0, 0.82, 0.2)))
				parts["palm"][1].append(PALM)
			"bush":
				parts["bush"][0].append(b * Transform3D(Basis(), Vector3(0, 0.12, 0)))
				parts["bush"][1].append(BUSH.lerp(PALM, rng.randf() * 0.3))
	_multi(_cyl(0.05, 0.07, 0.44, 6), trunk_x, trunk_c, _mat(0.05, 0.5))
	_multi(_sphere(0.36, 0.62), parts["round"][0], parts["round"][1], _mat(0.06, 1.0))
	_multi(_cyl(0.0, 0.32, 0.95, 10), parts["pine"][0], parts["pine"][1], _mat(0.05, 1.1))
	_multi(_sphere(0.34, 0.16), parts["palm"][0], parts["palm"][1], _mat(0.08, 1.0))
	_multi(_sphere(0.24, 0.26), parts["bush"][0], parts["bush"][1], _mat())


func _houses(houses: Array) -> void:
	var walls_x := []
	var walls_c := []
	var roof_x := []
	var roof_c := []
	for hs in houses:
		var b := _base(hs[0], hs[1], hs[2], hs[3])
		walls_x.append(b * Transform3D(Basis(), Vector3(0, 0.17, 0)))
		walls_c.append(HOUSES[int(hs[4]) % HOUSES.size()])
		roof_x.append(b * Transform3D(Basis(), Vector3(0, 0.44, 0)))
		roof_c.append(ROOFS[int(hs[4]) % ROOFS.size()])
	var box := BoxMesh.new()
	box.size = Vector3(0.5, 0.34, 0.4)
	var roof := PrismMesh.new()
	roof.size = Vector3(0.6, 0.22, 0.46)
	_multi(box, walls_x, walls_c, _mat())
	_multi(roof, roof_x, roof_c, _mat())


func _torii(gates: Array) -> void:
	var red := _mat(0.0, 1.0, TORII)
	var black := _mat(0.0, 1.0, Style.INK.lerp(Color.WHITE, 0.15))
	for g in gates:
		var root := Node3D.new()
		root.transform = _base(g[0], g[1], -float(g[2]) + PI * 0.5, 1.0)
		add_child(root)
		for side in [-1.0, 1.0]:
			var post := MeshInstance3D.new()
			post.mesh = _cyl(0.05, 0.06, 1.0, 8)
			post.position = Vector3(side * 0.42, 0.5, 0)
			post.material_override = red
			root.add_child(post)
		var nuki := MeshInstance3D.new()
		var nb := BoxMesh.new()
		nb.size = Vector3(1.05, 0.08, 0.08)
		nuki.mesh = nb
		nuki.position = Vector3(0, 0.78, 0)
		nuki.material_override = red
		root.add_child(nuki)
		var kasagi := MeshInstance3D.new()
		var kb := BoxMesh.new()
		kb.size = Vector3(1.35, 0.1, 0.14)
		kasagi.mesh = kb
		kasagi.position = Vector3(0, 1.0, 0)
		kasagi.material_override = black
		root.add_child(kasagi)


## A stone portal at each subway tunnel mouth (world_map_overlay.gd finds them):
## {p: Vector3 on the ground, dir: Vector3 into the tunnel}. A grey face with a
## ledge and an arched ring standing out of it; the dark opening sits only just
## proud of the face, so from above a portal is a grey shape and the dark shows
## as the camera comes round in front of it.
func portals(mouths: Array) -> void:
	var stone := _mat(0.0, 1.0, PORTAL)
	var dark := _mat(0.0, 1.0, PORTAL_MOUTH)
	dark.set_shader_parameter("shade_alpha", 0.0)
	for m in mouths:
		var z: Vector3 = m["dir"]
		z.y = 0.0
		if z.length() < 1e-6:
			continue
		z = z.normalized()
		var x := Vector3.UP.cross(z)
		var root := Node3D.new()
		root.transform = Transform3D(Basis(x, Vector3.UP, z).scaled(Vector3.ONE * SCALE * PORTAL_SIZE),
			m["p"] + Vector3(0, LIFT, 0))
		root.name = "TunnelPortal"
		add_child(root)
		# the face, sunk a little so slopes don't open a gap under it
		_part(root, _box(Vector3(1.0, 0.85, 0.3)), Vector3(0, 0.3, 0.15), stone)
		_part(root, _box(Vector3(1.12, 0.09, 0.4)), Vector3(0, 0.76, 0.12), stone)
		# the arched ring, standing out of the face along the track
		var ring := _cyl(0.33, 0.33, 0.22, 16)
		_part(root, ring, Vector3(0, 0.26, -0.08), stone, Basis(Vector3.RIGHT, PI * 0.5))
		_part(root, _box(Vector3(0.66, 0.26, 0.22)), Vector3(0, 0.0, -0.08), stone)
		# the dark opening: a hair in front of the ring, a cylinder over a box
		var hole := _cyl(0.23, 0.23, 0.04, 16)
		_part(root, hole, Vector3(0, 0.26, -0.2), dark, Basis(Vector3.RIGHT, PI * 0.5))
		_part(root, _box(Vector3(0.46, 0.3, 0.04)), Vector3(0, 0.08, -0.2), dark)


func _part(root: Node3D, mesh: Mesh, at: Vector3, mat: Material, basis := Basis()) -> void:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.transform = Transform3D(basis, at)
	mi.material_override = mat
	root.add_child(mi)


func _box(s: Vector3) -> BoxMesh:
	var b := BoxMesh.new()
	b.size = s
	return b


func _boats(list: Array) -> void:
	var hull_m := _mat(0.0, 1.0, Color("ff8a6b"))
	var sail_m := _mat(0.0, 1.0, Style.PAPER)
	for bd in list:
		var a: Vector3 = world.ground(bd["a"][0], bd["a"][1])
		var b: Vector3 = world.ground(bd["b"][0], bd["b"][1])
		a.y = 0.05
		b.y = 0.05
		var node := Node3D.new()
		node.scale = Vector3.ONE * BOAT_SCALE
		add_child(node)
		var hull := MeshInstance3D.new()
		var hb := PrismMesh.new()
		hb.size = Vector3(0.36, 0.2, 1.1)
		hull.mesh = hb
		hull.rotation = Vector3(0, 0, PI)          # keel down
		hull.position = Vector3(0, 0.1, 0)
		hull.material_override = hull_m
		node.add_child(hull)
		var sail := MeshInstance3D.new()
		var sb := PrismMesh.new()
		sb.size = Vector3(0.6, 0.8, 0.04)
		sb.left_to_right = 0.0
		sail.mesh = sb
		sail.rotation = Vector3(0, PI * 0.5, 0)    # the triangle along the hull
		sail.position = Vector3(0, 0.6, 0.05)
		sail.material_override = sail_m
		node.add_child(sail)
		var length := a.distance_to(b)
		boats.append({"a": a, "b": b, "length": length,
			"speed": float(bd.get("speed", 0.01)) * world.MAP_SIZE * BOAT_PACE, "node": node,
			"pos": a, "dir": (b - a).normalized(), "pace": 0.0})


func _process(_delta: float) -> void:
	if world == null:
		return
	var t: float = world.t
	for m in _mats:
		m.set_shader_parameter("t", t)
	for k in boats.size():
		var bt: Dictionary = boats[k]
		var phase := fmod(t * bt["speed"] / bt["length"] + k * 0.37, 2.0)
		var going := phase < 1.0
		var local := phase if going else phase - 1.0
		var u := 0.5 - 0.5 * cos(PI * local)            # slows at each end
		var from: Vector3 = bt["a"] if going else bt["b"]
		var to: Vector3 = bt["b"] if going else bt["a"]
		var pos := from.lerp(to, u)
		var dir := (to - from).normalized()
		# swing round over the last stretch of each leg
		var swing := smoothstep(0.9, 1.0, local)
		var yaw := atan2(dir.x, dir.z) + PI * swing
		var node: Node3D = bt["node"]
		node.position = pos + Vector3.UP * 0.04 * sin(t * 2.0 + k)
		node.rotation = Vector3(0.0, yaw, 0.06 * sin(t * 1.6 + k * 2.0))
		node.scale = Vector3.ONE * BOAT_SCALE
		bt["pos"] = pos
		bt["dir"] = Vector3(sin(yaw), 0.0, cos(yaw))
		bt["pace"] = sin(PI * local)
