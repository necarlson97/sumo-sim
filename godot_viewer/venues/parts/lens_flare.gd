@tool
extends "res://venues/venue_part.gd"
## A lens flare from the venue's sun (lens_flare.gdshader; Cyclone Hall): crisp
## octagonal ghosts, near-white with faint tints, along the line from the sun
## through the screen's centre, shown while the sun is on screen and not hidden
## behind anything. The sun is the venue's (venue.gd `sun_dir()`), so it sits
## on the sky's disc. `-- --flare=0` leaves it out.

const FlareShader = preload("res://venues/lens_flare.gdshader")

## per ghost: position along sun -> centre (0 the sun, 1 the centre), radius
## (screen heights), ring width (0: filled), opacity
@export var ghosts := [
	Vector4(0.18, 0.022, 0.0, 0.10),
	Vector4(0.34, 0.05, 0.0, 0.06),
	Vector4(0.47, 0.012, 0.0, 0.16),
	Vector4(0.62, 0.075, 0.004, 0.10),
	Vector4(0.78, 0.03, 0.0, 0.09),
	Vector4(1.12, 0.045, 0.0, 0.07),
	Vector4(1.34, 0.016, 0.0, 0.14),
	Vector4(1.6, 0.09, 0.005, 0.07),
	Vector4(1.9, 0.035, 0.0, 0.08),
]:
	set(v):
		ghosts = v
		changed()
## OK-HSL [hue shift off the stable's, saturation] per ghost, cycled: near-whites
@export var tints := [[0.0, 0.0], [0.08, 0.35], [-0.12, 0.3], [0.0, 0.0], [0.5, 0.25], [0.0, 0.0], [0.15, 0.3]]:
	set(v):
		tints = v
		changed()
@export var lightness := 0.97
@export var strength := 1.0
@export var turn := 12.0                       # degrees the octagons are turned

var _mat: ShaderMaterial


func _make(v: Node) -> void:
	_mat = null
	if not Engine.is_editor_hint() and "--flare=0" in OS.get_cmdline_user_args():
		return
	var m := ShaderMaterial.new()
	m.shader = FlareShader
	m.render_priority = 127
	var g: Array = []
	var c: Array = []
	var h: float = v.hue() if v else 0.5
	for i in 10:
		g.append(ghosts[i] if i < ghosts.size() else Vector4.ZERO)
		var t: Array = tints[i % tints.size()]
		var col := Color.from_ok_hsl(fposmod(h + float(t[0]), 1.0), float(t[1]), lightness).srgb_to_linear()
		c.append(Vector3(col.r, col.g, col.b))
	m.set_shader_parameter("ghosts", g)
	m.set_shader_parameter("tints", c)
	m.set_shader_parameter("ghost_n", mini(ghosts.size(), 10))
	m.set_shader_parameter("strength", strength)
	m.set_shader_parameter("turn", deg_to_rad(turn))
	m.set_shader_parameter("sun_dir", v.sun_dir() if v and v.has_method("sun_dir") else Vector3(0, 0.3, -1))
	var q := QuadMesh.new()
	var mi := MeshInstance3D.new()
	mi.name = "LensFlare"
	mi.mesh = q
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.custom_aabb = AABB(Vector3(-1e5, -1e5, -1e5), Vector3(2e5, 2e5, 2e5))
	put(mi)
	_mat = m
