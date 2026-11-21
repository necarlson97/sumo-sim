@tool
extends "res://venues/venue_part.gd"
## Fireflies (reusable; Lantern Hall): `count` small glowing spheres in the
## stable's hue meandering over the ground within `extent` m of this node (on
## the floor, unturned), each brightening and dimming on a slow rhythm of its
## own, a crisp disc with a small bloom (fireflies.gdshader). Never higher than
## `max_height` over the floor, never over the ring (inside `keep_out`), and
## they keep clear of obstacles: once the venue is built, a ray is cast down
## onto the camera colliders (every part's collide()) at every `cell` m, and
## each cell keeps the height of what stands there (graves, plots, lanterns;
## seats count as `seat_height`), dilated and smoothed so the fireflies rise
## over things ahead of them; what is too tall to fly over (walls, trunks:
## higher than max_height - `clear`) pushes them off instead (`push_reach` m).
## Each trails `trail_dots` small dots out to `trail_len` behind it. Their
## paths are closed form in the replay clock, so scrubbing just works.
## `-- --fireflies=0` leaves them out.

const Shader_ = preload("res://venues/fireflies.gdshader")

@export var count := 90:
	set(v):
		count = v
		changed()
@export var extent := 15.2:
	set(v):
		extent = v
		changed()
@export var keep_out := 5.0                  # m: half the square over the ring they stay out of
@export var max_height := 3.0
@export var clear := 0.5                     # m they keep over anything they fly over
@export var lift := Vector2(0.4, 1.7)        # m each likes to fly over the ground
@export var seat_height := 1.25
@export var cell := 0.33
@export var push_reach := 1.0
@export var wander := 1.4
@export var radius := 0.022
@export var bloom := 0.35
@export var pulse := 0.55
@export var trail_dots := 3                # a dotted trail behind each
@export var trail_len := 0.04              # m from its middle to the trail's last dot
@export var seed := 5

var _mat: ShaderMaterial = null
var _driven := false
var _serial := 0


func _make(v: Node) -> void:
	_mat = null
	if not Engine.is_editor_hint() and "--fireflies=0" in OS.get_cmdline_user_args():
		return
	_serial += 1
	_late.call_deferred(v, _serial)


func _late(v: Node, serial: int) -> void:
	if not is_inside_tree():
		return
	# the colliders are in the physics space after a physics frame
	await get_tree().physics_frame
	await get_tree().physics_frame
	if serial != _serial or not is_inside_tree():
		return
	var n := int(ceil(2.0 * extent / cell))
	var tops := _tops(v, n)
	var blocked := PackedByteArray()
	blocked.resize(n * n)
	for i in n * n:
		blocked[i] = 1 if tops[i] > max_height - clear else 0
	var smooth := _smooth(tops, blocked, n)
	var push := _push(blocked, n)
	var img := Image.create(n, n, false, Image.FORMAT_RGBAF)
	for j in n:
		for i in n:
			var k := j * n + i
			img.set_pixel(i, j, Color(smooth[k], push[k * 2], push[k * 2 + 1], 0.0))
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 7121 + 3
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = QuadMesh.new()
	var per := 1 + maxi(trail_dots, 0)
	mm.instance_count = count * per
	var placed := 0
	var tries := 0
	while placed < count and tries < count * 200:
		tries += 1
		var p := Vector2(rng.randf_range(-extent + 1.0, extent - 1.0), rng.randf_range(-extent + 1.0, extent - 1.0))
		if maxf(absf(p.x), absf(p.y)) < keep_out + 1.0:
			continue
		var gi := clampi(int((p.x + extent) / cell), 0, n - 1)
		var gj := clampi(int((p.y + extent) / cell), 0, n - 1)
		if blocked[gj * n + gi] == 1:
			continue
		var sd := rng.randf() * 0.999
		var lf := rng.randf_range(lift.x, lift.y)
		for k in per:          # the firefly, then its trail's dots (k in the seed's whole part)
			mm.set_instance_transform(placed * per + k, Transform3D.IDENTITY)
			mm.set_instance_custom_data(placed * per + k, Color(p.x, p.y, sd + k, lf))
		placed += 1
	mm.visible_instance_count = placed * per
	var m := ShaderMaterial.new()
	m.shader = Shader_
	m.render_priority = 2
	m.set_shader_parameter("field", ImageTexture.create_from_image(img))
	m.set_shader_parameter("extent", extent)
	m.set_shader_parameter("max_height", max_height)
	m.set_shader_parameter("keep_out", keep_out)
	for k in ["wander", "radius", "bloom", "pulse", "trail_dots", "trail_len"]:
		m.set_shader_parameter(k, get(k))
	var h: float = v.hue() if v else 0.26
	m.set_shader_parameter("color", Color.from_ok_hsl(h, 0.85, 0.84))
	m.set_shader_parameter("core", Color.from_ok_hsl(h, 0.7, 0.97))
	var mi := MultiMeshInstance3D.new()
	mi.name = "Fireflies"
	mi.multimesh = mm
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.custom_aabb = AABB(Vector3(-extent - 2, -1, -extent - 2), Vector3(2 * extent + 4, max_height + 3, 2 * extent + 4))
	put(mi)
	_mat = m


## Per cell: the height (over this node) of the camera colliders' top there,
## and seat_height round every seat.
func _tops(v: Node, n: int) -> PackedFloat32Array:
	var tops := PackedFloat32Array()
	tops.resize(n * n)
	var space := get_world_3d().direct_space_state if not Engine.is_editor_hint() else null
	var o := global_position
	if space:
		var q := PhysicsRayQueryParameters3D.new()
		q.collision_mask = CameraCollide.LAYER
		for j in n:
			for i in n:
				var x := o.x - extent + (i + 0.5) * cell
				var z := o.z - extent + (j + 0.5) * cell
				q.from = Vector3(x, o.y + max_height + 2.0, z)
				q.to = Vector3(x, o.y - 0.05, z)
				var hit := space.intersect_ray(q)
				if not hit.is_empty():
					tops[j * n + i] = maxf((hit["position"] as Vector3).y - o.y, 0.0)
	if v and v.has_method("seats"):
		var r := int(ceil(0.35 / cell))
		for pl in v.seats(o.y)["pillows"]:
			var at: Vector3 = pl["at"]
			var ci := int((at.x - o.x + extent) / cell)
			var cj := int((at.z - o.z + extent) / cell)
			for dj in range(-r, r + 1):
				for di in range(-r, r + 1):
					var a := ci + di
					var b := cj + dj
					if a >= 0 and b >= 0 and a < n and b < n:
						tops[b * n + a] = maxf(tops[b * n + a], at.y - o.y + seat_height)
	return tops


## The heights they fly over: what can be flown over, dilated by two cells and
## smoothed (blocked cells count as the free ground round them).
func _smooth(tops: PackedFloat32Array, blocked: PackedByteArray, n: int) -> PackedFloat32Array:
	var a := PackedFloat32Array()
	a.resize(n * n)
	for j in n:
		for i in n:
			var m := 0.0
			for dj in range(-2, 3):
				for di in range(-2, 3):
					var x := i + di
					var y := j + dj
					if x >= 0 and y >= 0 and x < n and y < n and blocked[y * n + x] == 0:
						m = maxf(m, tops[y * n + x])
			a[j * n + i] = m
	for _pass in 2:
		var b := PackedFloat32Array()
		b.resize(n * n)
		for j in n:
			for i in n:
				var s := 0.0
				var c := 0
				for dj in range(-1, 2):
					for di in range(-1, 2):
						var x := i + di
						var y := j + dj
						if x >= 0 and y >= 0 and x < n and y < n:
							s += a[y * n + x]
							c += 1
				b[j * n + i] = maxf(s / c, a[j * n + i] * 0.85)
		a = b
	return a


## Per cell (x, z pairs, m): a push away from blocked cells within push_reach,
## and out of a blocked cell to the nearest free one.
func _push(blocked: PackedByteArray, n: int) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	out.resize(n * n * 2)
	var r := int(ceil(push_reach / cell))
	var rb := r + 3
	for j in n:
		for i in n:
			var k := j * n + i
			var acc := Vector2.ZERO
			if blocked[k] == 0:
				for dj in range(-r, r + 1):
					for di in range(-r, r + 1):
						var x := i + di
						var y := j + dj
						if x < 0 or y < 0 or x >= n or y >= n or blocked[y * n + x] == 0:
							continue
						var d := Vector2(-di, -dj) * cell
						var L := d.length()
						if L < 1e-4 or L > push_reach:
							continue
						acc += d / L * (push_reach - L)
				acc = acc.limit_length(push_reach)
			else:
				var best := Vector2.ZERO
				var bl := 1e9
				for dj in range(-rb, rb + 1):
					for di in range(-rb, rb + 1):
						var x := i + di
						var y := j + dj
						if x < 0 or y < 0 or x >= n or y >= n or blocked[y * n + x] == 1:
							continue
						var L := Vector2(di, dj).length()
						if L < bl:
							bl = L
							best = Vector2(di, dj)
				if bl < 1e8:
					acc = best.normalized() * (bl * cell + push_reach * 0.6)
			out[k * 2] = acc.x
			out[k * 2 + 1] = acc.y
	return out


func update(t: float) -> void:
	_driven = true
	if _mat:
		_mat.set_shader_parameter("now", t)


func _process(_delta: float) -> void:
	if not _driven and _mat:
		_mat.set_shader_parameter("now", Time.get_ticks_msec() / 1000.0)
