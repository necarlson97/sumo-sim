extends RefCounted
## Incense threads (incense_smoke.gdshader), shared by every part that burns
## incense: the jōkōro (parts/jokoro.gd) and the graves' cups (parts/hinadan.gd).
##
##   threads(tips, color, opts)   a MultiMesh of camera-facing quads, one per tip
##                                (points in the part's frame), drawing the threads
##   plan(thuds, win, lo, hi)     the replay's thuds as startles [t, strength]
##   clock(mat, t, startles)      the material on the replay clock
##
## opts: any of the shader's settings by jokoro.gd's names (smoke_height,
## smoke_alpha, rise, laminar, wave, spread, erode, startle, thin, lean,
## smoke_scale; strands, twist, twist_pitch, twist_spin, twist_grow for a
## twisted pair, quad_w, base_fade) and `size` (the part's own scale, for the bounds).

const SmokeShader = preload("res://venues/incense_smoke.gdshader")
const MAX_THUDS := 8            # keep in step with the shader
const FOOT_SHARE := 0.35


static func threads(tips: Array, color: Color, opts: Dictionary) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = QuadMesh.new()
	mm.instance_count = tips.size()
	var lo := Vector3(1e9, 1e9, 1e9)
	var hi := -lo
	for i in tips.size():
		var p: Vector3 = tips[i]
		mm.set_instance_transform(i, Transform3D(Basis(), p))
		lo = lo.min(p)
		hi = hi.max(p)
	var m := ShaderMaterial.new()
	m.shader = SmokeShader
	m.render_priority = 1
	m.set_shader_parameter("color", color)
	var scale := float(opts.get("smoke_scale", 1.0))
	var height := float(opts.get("smoke_height", 1.5))
	for key in ["smoke_height", "smoke_alpha", "rise", "laminar", "wave", "spread", "erode", "startle", "thin", "lean",
			"strands", "twist", "twist_pitch", "twist_spin", "twist_grow", "quad_w", "base_fade"]:
		if opts.has(key):
			m.set_shader_parameter(key, opts[key])
	m.set_shader_parameter("scale", scale)
	var mi := MultiMeshInstance3D.new()
	mi.name = "IncenseSmoke"
	mi.multimesh = mm
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var reach := maxf(1.5, float(opts.get("quad_w", 0.7)) * 0.5 + 0.2) * scale
	if tips.is_empty():
		lo = Vector3.ZERO
		hi = Vector3.ZERO
	mi.custom_aabb = AABB(lo - Vector3(reach, 0.2, reach), hi - lo + Vector3(2.0 * reach, height * scale + 1.5, 2.0 * reach))
	return mi


## The replay's thuds (a foot's at FOOT_SHARE) and the bout-ending touch as
## startles [t, strength 0..1], by t: strength from `lo` N to `hi` N.
static func plan(thuds: Array, win: Dictionary, lo: float, hi: float) -> Array:
	var out: Array = []
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		var s := clampf((smack - lo) / maxf(hi - lo, 1.0), 0.0, 1.0)
		if s > 0.0:
			out.append([float(th["t"]), s])
	if not win.is_empty():
		out.append([float(win["t"]), 1.0])
	out.sort_custom(func(a, b): return a[0] < b[0])
	return out


static func clock(m: ShaderMaterial, t: float, startles: Array) -> void:
	if m == null:
		return
	m.set_shader_parameter("now", t)
	var list: Array = []
	for th in startles:
		if th[0] > t:
			break
		if t - th[0] < 8.0:
			list.append(Vector4(th[0], th[1], 0.0, 0.0))
	if list.size() > MAX_THUDS:
		list = list.slice(list.size() - MAX_THUDS)
	var n := list.size()
	while list.size() < MAX_THUDS:
		list.append(Vector4(-1e6, 0.0, 0.0, 0.0))
	m.set_shader_parameter("thuds", list)
	m.set_shader_parameter("thud_n", n)
