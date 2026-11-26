@tool
extends "res://venues/venue_part.gd"
## A thick carpet of grass (reusable): single blades, gently tapered with a
## rounded tip (grass_blade.gdshader), scattered `density` per m² over the
## ground within `outer` m of this node (and past `inner`), everywhere nothing
## else stands on it. Colour from the shadowed ground at the root to a slightly
## yellower sunlit tip; a breeze of drifting noise pushes the blades over
## downwind in rolling bands (lighter where pushed), and thuds' rings flatten
## them outward; closed form in the replay clock. Blades cast no shadows.
##
## What stands on the ground is found, not declared: every mesh in the venue
## whose bounds cross a plane `slice` m over this node is cut by that plane,
## and its cross-sections are filled into a mask of `cell` m (each mesh even-odd
## on its own, then together), so trunks, walls, stones, lanterns, the mound and
## the paving all keep the grass off; a blade also keeps `margin` m clear of
## them. The build waits until the rest of the venue is built (deferred).
##
## Drawing: one MultiMesh per `chunk` m square (culled whole off screen), its
## instances in random order, so trimming a chunk's visible count by its
## distance from the camera (`lod`: full within x m, down to a share z by y m)
## thins it evenly; the shader widens far blades to keep the cover.
##
## A patch: with `rect` (x, z, width, depth in this node's frame) the grass
## fills that rectangle only (no ring, no bare square; `outer` is set to reach
## its corners): a small lawn on a raised plot (hinadan.gd makes one per plot).
## Any part with grass_holes() (closed world xz outlines: hinadan.gd's seats)
## cuts the mask too, for what stands there but isn't a venue mesh.
## `-- --grass-set=key=value;...` tries settings (values as GDScript, e.g.
## `base_shade=0.3;base_ground=0.2`); `-- --grass=0` leaves it out; `-- --grass-bench=S` toggles it every second
## for S seconds and prints the GPU frame time with and without, then quits;
## `-- --grass-log` prints each grass node's blade count and build time.

const Kit = preload("res://venues/forest_kit.gd")
const BladeShader = preload("res://venues/grass_blade.gdshader")
const DohyoShape = preload("res://dohyo_shape.gd")
const GroundShader = preload("res://venues/grass_ground.gdshader")

@export var outer := 22.0:
	set(v):
		outer = v
		changed()
@export var inner := 0.0:
	set(v):
		inner = v
		changed()
@export var density := 70.0:              # clumps per m², near the camera (each `per_clump` blades)
	set(v):
		density = v
		changed()
@export var height := Vector2(0.24, 0.4):      # m
	set(v):
		height = v
		changed()
@export var width := Vector2(0.034, 0.05):    # m at the root
	set(v):
		width = v
		changed()
@export var tall_patches := 0.35:         # low noise makes patches this much taller / shorter
	set(v):
		tall_patches = v
		changed()
@export var lean := 0.3:                  # rad a blade leans its own way at most
	set(v):
		lean = v
		changed()
@export var per_clump := 3:                # blades to an instance (each from its own root)
	set(v):
		per_clump = v
		changed()
@export var clump_spread := 0.07:          # m: their roots scatter this far round the instance's
	set(v):
		clump_spread = v
		changed()
@export var rect := Rect2():                # a patch: only this rectangle (no area: the ring inner..outer)
	set(v):
		rect = v
		if v.has_area():         # (here, not in the build: outer's setter rebuilds)
			outer = maxf(maxf(v.position.length(), v.end.length()), maxf(Vector2(v.position.x, v.end.y).length(),
				Vector2(v.end.x, v.position.y).length())) + 0.05
		changed()
@export var keep_square := -1.0            # m: half-width of a square round this node kept bare (< 0: the mound's foot)
@export var ground := true                 # lay a sheet of the root colour under the carpet
@export var sheet_outer := 0.0             # m: the sheet runs on past the blades to here (0: to `outer`): a far lawn (Prism Hall)
@export var seed := 7:
	set(v):
		seed = v
		changed()
@export_group("Ground")
@export var cell := 0.08                  # m: the mask cells
@export var slice := 0.012                # m over this node: where meshes are cut
@export var margin := 0.06                # m blades keep from what stands there
@export var chunk := 4.0                  # m
@export var lod := Vector3(7.0, 22.0, 0.22)
@export_group("Colour")
@export var base_role := "moss"            # the root: the body's colour this far toward this role ...
@export var base_ground := 0.15
@export var base_shade := 0.2              # ... and this far into shade (Style.SHADE)
@export var body_role := "grass"
@export var tip_role := "grass_light"
@export var tip_yellow := 0.18            # the tip turned this far toward the venue's gold
@export var sheen := 0.35
@export_group("Breeze")
@export var rest := 0.12
@export var push_strength := 0.9
@export var push_scale := 0.22
@export var push_speed := 1.2
@export var sway := 0.05
@export var stir_push := 0.06             # m (forest.gdshaderinc), turned into bend by the shader

var _mat: ShaderMaterial = null
var _chunks: Array = []        # [MultiMeshInstance3D, centre (world xz), count]
var _stirs: Array = []
var _driven := false
var _serial := 0
var _blades := 0
var _bench := {}
var _bits := PackedByteArray()     # the mask, while building


func _make(v: Node) -> void:
	_mat = null
	_chunks.clear()
	if not Engine.is_editor_hint() and "--grass=0" in OS.get_cmdline_user_args():
		return
	if not Engine.is_editor_hint():
		for arg in OS.get_cmdline_user_args():       # --grass-set=key=value;... (values as GDScript)
			if arg.begins_with("--grass-set="):
				for kv in arg.trim_prefix("--grass-set=").split(";", false):
					var eq := kv.find("=")
					if eq > 0:
						set(kv.substr(0, eq).strip_edges(), str_to_var(kv.substr(eq + 1)))
	_serial += 1
	_late.call_deferred(v, _serial)


func _late(v: Node, serial: int) -> void:
	if serial != _serial or not is_inside_tree():
		return
	var t0 := Time.get_ticks_usec()
	var mask := _mask(v)
	var t1 := Time.get_ticks_usec()
	_mat = ShaderMaterial.new()
	_mat.shader = BladeShader
	var base_c: Color = (v.tone(body_role) as Color).lerp(v.tone(base_role), base_ground)
	base_c = base_c * Color(1, 1, 1).lerp(Style.SHADE, base_shade)
	_mat.set_shader_parameter("base", base_c)
	_mat.set_shader_parameter("body", v.tone(body_role))
	_mat.set_shader_parameter("tip", (v.tone(tip_role) as Color).lerp(v.tone("gold"), tip_yellow))
	_mat.set_shader_parameter("tall_patches", tall_patches)
	_mat.set_shader_parameter("sheen_color", (v.tone(tip_role) as Color).lerp(Color(1, 1, 1), 0.45).lerp(v.tone("gold"), tip_yellow))
	_mat.set_shader_parameter("sheen", sheen)
	_mat.set_shader_parameter("shade", Style.SHADE)
	var w: Vector2 = v.wind if "wind" in v else Vector2.ZERO
	_mat.set_shader_parameter("wind_dir", w.normalized() if w.length() > 1e-4 else Vector2(1, 0))
	for k in ["rest", "push_strength", "push_scale", "push_speed", "stir_push", "lod"]:
		_mat.set_shader_parameter(k, get(k))
	_mat.set_shader_parameter("sway_amp", sway)
	_mat.set_shader_parameter("gust", 0.0)
	_mat.set_shader_parameter("gust_swing", 0.0)
	_mat.set_shader_parameter("flutter", 0.0)
	_place(mask)
	if ground:
		_ground_sheet(mask, base_c)
	if "--grass-log" in OS.get_cmdline_user_args():     # (the build's cost, per grass node)
		print("grass: %d blades in %d chunks; mask %.0f ms, placing %.0f ms" % [_blades, _chunks.size(),
			(t1 - t0) / 1000.0, (Time.get_ticks_usec() - t1) / 1000.0])
	if not Engine.is_editor_hint():
		for a in OS.get_cmdline_user_args():
			if a.begins_with("--grass-bench"):
				_bench = {"until": float(a.get_slice("=", 1)) if "=" in a else 10.0, "t": 0.0, "on": [], "off": []}


# ------------------------------------------------------------------ the mask

## A byte per `cell` over the square of half-width `outer` round this node:
## 1 where something stands on the ground.
func _mask(v: Node) -> Dictionary:
	var n := int(ceil(2.0 * outer / cell))
	_bits = PackedByteArray()
	_bits.resize(n * n)
	var h := global_position.y + slice
	var o := global_position
	var meshes: Array = []
	_meshes(v, meshes)
	var cache := {}
	for mi in meshes:
		var xf: Transform3D = mi.global_transform
		var box: AABB = xf * mi.get_aabb()
		if box.position.y > h or box.end.y < h:
			continue
		if box.end.x < o.x - outer or box.position.x > o.x + outer or box.end.z < o.z - outer or box.position.z > o.z + outer:
			continue
		var segs: PackedVector2Array
		var upright := xf.basis.y.normalized().dot(Vector3.UP) > 0.995
		if upright:
			var lh := (xf.affine_inverse() * Vector3(xf.origin.x, h, xf.origin.z)).y
			var key := "%d/%.3f" % [mi.mesh.get_rid().get_id(), lh]
			if not cache.has(key):
				cache[key] = _slice(mi.mesh, Transform3D.IDENTITY, lh)
			segs = PackedVector2Array()
			for p in (cache[key] as PackedVector2Array):
				var w: Vector3 = xf * Vector3(p.x, lh, p.y)
				segs.append(Vector2(w.x, w.z))
		else:
			segs = _slice(mi.mesh, xf, h)
		_fill(n, segs)
	if v and "_part_list" in v:
		for p in v._part_list:
			if p.has_method("grass_holes"):
				for poly in p.grass_holes():
					var ring := PackedVector2Array()
					var pl: PackedVector2Array = poly
					for i in pl.size():
						ring.append(pl[i])
						ring.append(pl[(i + 1) % pl.size()])
					_fill(n, ring)
	return {"bits": _bits, "n": n}


func _meshes(n: Node, out: Array) -> void:
	for c in n.get_children():
		if c == self:
			continue
		# (ArrayMeshes only: the venue's solids are built ones; primitive meshes are effects, the fog's box, glow quads)
		if c is MeshInstance3D and c.mesh is ArrayMesh and c.name != "Outline" and not c.has_meta("no_ground"):
			out.append(c)
		_meshes(c, out)


## `mesh` (under `xf`) cut by the plane y = h: segments (pairs of xz points).
static func _slice(mesh: Mesh, xf: Transform3D, h: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	for s in mesh.get_surface_count():
		if mesh.surface_get_primitive_type(s) != Mesh.PRIMITIVE_TRIANGLES:
			continue
		var arr := mesh.surface_get_arrays(s)
		var pos: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		if xf != Transform3D.IDENTITY:
			pos = xf * pos
		var idx = arr[Mesh.ARRAY_INDEX]
		var has_idx: bool = idx is PackedInt32Array and (idx as PackedInt32Array).size() > 0
		var ys := PackedFloat32Array()
		ys.resize(pos.size())
		for i in pos.size():
			ys[i] = pos[i].y - h
		var count: int = (idx as PackedInt32Array).size() if has_idx else pos.size()
		for k in range(0, count, 3):
			var i0: int = idx[k] if has_idx else k
			var i1: int = idx[k + 1] if has_idx else k + 1
			var i2: int = idx[k + 2] if has_idx else k + 2
			var s0 := ys[i0]
			var s1 := ys[i1]
			var s2 := ys[i2]
			if (s0 > 0.0 and s1 > 0.0 and s2 > 0.0) or (s0 <= 0.0 and s1 <= 0.0 and s2 <= 0.0):
				continue
			var got := 0
			for e in [[i0, i1, s0, s1], [i1, i2, s1, s2], [i2, i0, s2, s0]]:
				var sa: float = e[2]
				var sb: float = e[3]
				if (sa > 0.0) != (sb > 0.0):
					var p: Vector3 = pos[e[0]].lerp(pos[e[1]], sa / (sa - sb))
					out.append(Vector2(p.x, p.z))
					got += 1
			if got == 1:
				out.resize(out.size() - 1)
	return out


## Fill the closed outlines `segs` (world xz pairs) into the mask, even-odd, OR'd in.
## (Into the member: a packed array handed to a function is a copy once written.)
func _fill(n: int, segs: PackedVector2Array) -> void:
	if segs.size() < 2:
		return
	var o := Vector2(global_position.x - outer, global_position.z - outer)
	var rows := {}
	for k in range(0, segs.size() - 1, 2):
		var a := (segs[k] - o) / cell
		var b := (segs[k + 1] - o) / cell
		if absf(a.y - b.y) < 1e-6:
			continue
		var r0 := maxi(int(ceil(minf(a.y, b.y) - 0.5)), 0)
		var r1 := mini(int(floor(maxf(a.y, b.y) - 0.5)), n - 1)
		for r in range(r0, r1 + 1):
			var zc := r + 0.5
			if zc < minf(a.y, b.y) or zc >= maxf(a.y, b.y):
				continue
			var x := a.x + (b.x - a.x) * (zc - a.y) / (b.y - a.y)
			if not rows.has(r):
				rows[r] = []
			(rows[r] as Array).append(x)
	for r in rows:
		var xs: Array = rows[r]
		xs.sort()
		for k in range(0, xs.size() - 1, 2):
			var c0 := maxi(int(ceil(float(xs[k]) - 0.5)), 0)
			var c1 := mini(int(floor(float(xs[k + 1]) - 0.5)), n - 1)
			var row: int = r * n
			for c in range(c0, c1 + 1):
				_bits[row + c] = 1


# --------------------------------------------------------------- the blades

func _place(mask: Dictionary) -> void:
	var bits: PackedByteArray = mask["bits"]
	var n: int = mask["n"]
	var rng := RandomNumberGenerator.new()
	rng.seed = seed * 48271 + 3
	var mesh := _clump(rng)
	var cn := int(ceil(2.0 * outer / chunk))
	var reach := int(ceil((margin + clump_spread) / cell))
	var bare := _bare()
	var patch := rect.has_area()
	_blades = 0
	for ci in cn:
		for cj in cn:
			var x0 := -outer + ci * chunk
			var z0 := -outer + cj * chunk
			var want := int(chunk * chunk * density)
			var buf := PackedFloat32Array()
			buf.resize(want * 16)
			var k := 0
			for _i in want:
				var x := x0 + rng.randf() * chunk
				var z := z0 + rng.randf() * chunk
				var rr := x * x + z * z
				if patch:
					if not rect.has_point(Vector2(x, z)):
						continue
				elif rr > outer * outer or rr < inner * inner or maxf(absf(x), absf(z)) < bare + clump_spread:
					continue
				var gx := int((x + outer) / cell)
				var gz := int((z + outer) / cell)
				if _hit(bits, n, gx, gz) or _hit(bits, n, gx + reach, gz) or _hit(bits, n, gx - reach, gz) \
						or _hit(bits, n, gx, gz + reach) or _hit(bits, n, gx, gz - reach):
					continue
				var hh := rng.randf_range(height.x, height.y)
				var ww := rng.randf_range(width.x, width.y)
				var a := rng.randf() * TAU
				var c := cos(a)
				var s := sin(a)
				var j := k * 16
				buf[j] = c * ww; buf[j + 1] = 0.0; buf[j + 2] = s; buf[j + 3] = x
				buf[j + 4] = 0.0; buf[j + 5] = hh; buf[j + 6] = 0.0; buf[j + 7] = 0.0
				buf[j + 8] = -s * ww; buf[j + 9] = 0.0; buf[j + 10] = c; buf[j + 11] = z
				buf[j + 12] = rng.randf(); buf[j + 13] = rng.randf() * lean; buf[j + 14] = rng.randf(); buf[j + 15] = rng.randf()
				k += 1
			if k == 0:
				continue
			buf.resize(k * 16)
			var mm := MultiMesh.new()
			mm.transform_format = MultiMesh.TRANSFORM_3D
			mm.use_custom_data = true
			mm.mesh = mesh
			mm.instance_count = k
			mm.buffer = buf
			var mmi := MultiMeshInstance3D.new()
			mmi.multimesh = mm
			mmi.material_override = _mat
			mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mmi.custom_aabb = AABB(Vector3(x0 - 0.6, -0.05, z0 - 0.6), Vector3(chunk + 1.2, height.y * 1.6 + 0.1, chunk + 1.2))
			put(mmi)
			_chunks.append([mmi, global_transform * Vector3(x0 + chunk * 0.5, 0.0, z0 + chunk * 0.5), k])
			_blades += k * per_clump


func _bare() -> float:
	return keep_square if keep_square >= 0.0 else DohyoShape.value("clay_base_half") + 0.05


## The dark ground under the carpet (grass_ground.gdshader), cut by the mask.
func _ground_sheet(mask: Dictionary, c: Color) -> void:
	var n: int = mask["n"]
	var img := Image.create_from_data(n, n, false, Image.FORMAT_L8, mask["bits"])
	var m := ShaderMaterial.new()
	m.shader = GroundShader
	m.set_shader_parameter("mask", ImageTexture.create_from_image(img))
	m.set_shader_parameter("color", c)
	m.set_shader_parameter("shade", Style.SHADE)
	m.set_shader_parameter("outer", outer)
	var far := outer if rect.has_area() else maxf(sheet_outer, outer)
	m.set_shader_parameter("inner", 0.0 if rect.has_area() else inner)
	m.set_shader_parameter("sheet_outer", far)
	m.set_shader_parameter("bare", -1.0 if rect.has_area() else _bare())
	if rect.has_area():
		m.set_shader_parameter("rect", Vector4(rect.position.x, rect.position.y, rect.end.x, rect.end.y))
	var pm := PlaneMesh.new()
	pm.size = Vector2(2.0 * far, 2.0 * far)
	pm.subdivide_width = 8
	pm.subdivide_depth = 8
	var mi := MeshInstance3D.new()
	mi.mesh = pm
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.set_meta("no_ground", true)
	put(mi, Transform3D(Basis(), Vector3(0, 0.004, 0)))


static func _hit(bits: PackedByteArray, n: int, gx: int, gz: int) -> bool:
	if gx < 0 or gz < 0 or gx >= n or gz >= n:
		return false
	return bits[gz * n + gx] != 0


## A clump of `per_clump` blades, each 1 tall at most: four gently tapering
## sections, then a rounded tip (a fan). UV.x: across (in widths, taper
## baked in), UV.y: up the blade (0 .. 1); UV2: the blade's root (the clump's x,
## z); COLOR: height share, heading (turns), phase, lean share.
func _clump(rng: RandomNumberGenerator) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var ts := [0.0, 0.22, 0.44, 0.64, 0.82]
	var hw := func(t: float) -> float:
		return 0.5 * (1.0 - 0.38 * t)
	for b in per_clump:
		var ang := rng.randf() * TAU
		var root := Vector2(cos(ang), sin(ang)) * clump_spread * sqrt(rng.randf()) if b > 0 else Vector2.ZERO
		var col := Color(rng.randf_range(0.7, 1.0), rng.randf(), rng.randf(), rng.randf_range(0.3, 1.0))
		var add := func(p: Vector2) -> void:
			st.set_uv(p)
			st.set_uv2(root)
			st.set_color(col)
			st.set_normal(Vector3.UP)
			st.add_vertex(Vector3(root.x + p.x * 0.05, p.y, root.y))     # (the shader places it; this only bounds it)
		var ring: Array = []
		for t in ts:
			var w: float = hw.call(t)
			ring.append([Vector2(-w, t), Vector2(w, t)])
		for i in ts.size() - 1:
			var ra: Array = ring[i]
			var rb: Array = ring[i + 1]
			for p in [ra[0], rb[0], rb[1], ra[0], rb[1], ra[1]]:
				add.call(p)
		var t_end: float = ts[-1]
		var r: float = hw.call(t_end)
		var c := Vector2(0.0, t_end)
		var arc: Array = []
		for k in 7:
			var a2 := PI * k / 6.0
			arc.append(Vector2(r * cos(a2), t_end + (1.0 - t_end) * sin(a2)))
		for k in 6:
			for p in [c, arc[k], arc[k + 1]]:
				add.call(p)
	return st.commit()


# ----------------------------------------------------------------- the clock

func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_stirs = Kit.plan_stirs(thuds, win)


func update(t: float) -> void:
	_driven = true
	if _mat:
		Kit.clock([_mat], t, Kit.stirs_at(_stirs, t))


func _process(delta: float) -> void:
	if not _driven and _mat:
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
	if _chunks.is_empty():
		return
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp else null
	if cam and not Engine.is_editor_hint():
		var cp := cam.global_position
		for ch in _chunks:
			var c: Vector3 = ch[1]
			var d := Vector2(c.x - cp.x, c.z - cp.z).length() - chunk * 0.5
			var share := lerpf(1.0, lod.z, smoothstep(lod.x, lod.y, d))
			(ch[0] as MultiMeshInstance3D).multimesh.visible_instance_count = maxi(int(float(ch[2]) * share), 1)
	if not _bench.is_empty():
		_bench_step(delta)


## --grass-bench: every second show / hide the grass, read the GPU's frame time.
func _bench_step(delta: float) -> void:
	var vp := get_viewport()
	RenderingServer.viewport_set_measure_render_time(vp.get_viewport_rid(), true)
	_bench["t"] += delta
	var t: float = _bench["t"]
	var on := int(t) % 2 == 0
	var gpu := RenderingServer.viewport_get_measured_render_time_gpu(vp.get_viewport_rid())
	if t > 2.0 and fmod(t, 1.0) > 0.3:      # (skip the first moments, and each second's first frames)
		(_bench["on" if on else "off"] as Array).append(gpu)
	for ch in _chunks:
		(ch[0] as Node3D).visible = on
	if t >= float(_bench["until"]):
		var mean := func(a: Array) -> float:
			var s := 0.0
			for x in a:
				s += x
			return s / maxf(a.size(), 1)
		var shown := 0
		for ch in _chunks:
			shown += (ch[0] as MultiMeshInstance3D).multimesh.visible_instance_count
		print("grass bench: GPU %.2f ms with, %.2f ms without (%d / %d samples); %d blades, %d drawn from here" % [
			mean.call(_bench["on"]), mean.call(_bench["off"]), (_bench["on"] as Array).size(), (_bench["off"] as Array).size(), _blades, shown * per_clump])
		_bench = {}
		get_tree().quit()
