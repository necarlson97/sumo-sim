@tool
extends "res://venues/venue_part.gd"
## A smoggy sunset sky for a venue open to it (sunset_sky.gdshader): the venue
## calls sky(environment) and this swaps the flat background for it. Every
## colour is OK-HSL from the stable's hue (`hue_shift`s turn it a little, so
## the sky stays the stable's colour with a gentle shift: gold low toward the
## sun, mauve high and away). The clouds drift on the replay clock (update).
## `-- --sky=0` keeps the venue's flat background.

const SkyShader = preload("res://venues/sunset_sky.gdshader")

## Gradient stops, horizon up: [elevation in degrees, lightness, saturation, hue shift]
@export var toward := [
	[0.0, 0.88, 0.95, 0.10],
	[3.0, 0.82, 0.90, 0.07],
	[10.0, 0.74, 0.80, 0.03],
	[24.0, 0.66, 0.62, 0.0],
	[50.0, 0.58, 0.42, -0.04],
	[90.0, 0.50, 0.30, -0.09],
]
@export var away := [
	[0.0, 0.76, 0.45, 0.04],
	[3.0, 0.72, 0.42, 0.02],
	[10.0, 0.68, 0.38, 0.0],
	[24.0, 0.62, 0.34, -0.03],
	[50.0, 0.56, 0.30, -0.07],
	[90.0, 0.50, 0.28, -0.09],
]
@export var azimuth_power := 1.6
@export var below := [0.62, 0.28, 0.0]     # under the horizon, past the floor: [lightness, saturation, hue shift]
@export_group("Sun")
# (where it is is the venue's: venue.gd sun_time / sun_date, from the dohyo's compass)
@export var sun_size := 2.6                # degrees, radius
@export var ring_step := 0.55
@export var sun_flat := 0.85               # height over width: squashed by the low air (1: round, a high day sun)
@export_group("Smog")
@export var smog_top := 9.0                # degrees
@export var smog_amount := 0.55
@export_group("Volcano")
@export var volcano_azimuth := 22.7        # degrees, compass (0 north, -Z; 90 east, +X): Caldera's nearest active cone on the world map (data/world, `volcanoes`), 9 km NNE on its own island
@export var volcano_width := 40.0          # degrees: half its base (the cone's massif, seen from 9 km, spans ~90 degrees)
@export var volcano_height := 31.0         # degrees above the horizon: the true angle of the 5.1 km cone 9 km off (world map heights, far_islands.py scales)
@export var volcano_strength := 0.35       # how far it stands out of the haze (0: none)
@export var volcano_rim := Vector3(0.3, 0.8, 0.0)    # rim light: width (deg), opacity on the sun's flank, share of that on the other (0: none)
@export var volcano_aura := Vector3(0.1, 2.5, 2.0)   # aura: opacity at the edge, reach (deg), falloff (0: none)
@export var plume_height := 14.0           # degrees above the crater
@export var plume_lean := 0.6              # degrees across per degree up (+ toward higher azimuth)
@export var plume_rise := 0.12             # degrees a second
@export var plume_strength := 0.25
@export var plume_base := 1.6              # opacity at the crater, times plume_strength (it thins to nothing at the top)
@export var crater_glow := 0.5
@export_group("Clouds")
@export var cloud_scale := 0.3            # sky units (the plane's height) per cloud unit
@export var cloud_wind := Vector2(0.004, 0.0015)
@export var coverage := 0.55
@export var puffiness := 0.55
@export var rim_width := 0.09
@export var shade_reach := 0.35
@export var dot_scale := 18.0
@export var seed := 0
@export var cloud_light := 0.0             # OK-HSL lightness added to the clouds' body, shade and rim (a day sky's whiter clouds)
@export var fog_affect := 0.1              # how much the venue's fog covers the sky

var _mat: ShaderMaterial
var _driven := false


func _hsl(v: Node, l: float, s: float, dh: float) -> Color:
	var h: float = v.hue() if v else 0.07
	return Color.from_ok_hsl(fposmod(h + dh, 1.0), s, l)


func _stops(v: Node, list: Array) -> Array:
	var out: Array = []
	for s in list:
		var c := _hsl(v, s[1], s[2], s[3]).srgb_to_linear()     # (arrays skip source_color's conversion)
		out.append(Vector4(c.r, c.g, c.b, sin(deg_to_rad(float(s[0])))))
	while out.size() < 8:
		out.append(out[-1])
	return out


func _make(v: Node) -> void:
	var m := ShaderMaterial.new()
	m.shader = SkyShader
	m.set_shader_parameter("toward", _stops(v, toward))
	m.set_shader_parameter("away", _stops(v, away))
	m.set_shader_parameter("stops", mini(toward.size(), away.size()))
	m.set_shader_parameter("azimuth_power", azimuth_power)
	m.set_shader_parameter("below", _hsl(v, below[0], below[1], below[2]))     # the land (or sea) under the horizon, past the floor
	m.set_shader_parameter("sun_dir", v.sun_dir() if v and v.has_method("sun_dir") else Vector3(0, 0.5, 0.866))
	m.set_shader_parameter("sun_size", deg_to_rad(sun_size))
	m.set_shader_parameter("sun_color", _hsl(v, 0.97, 1.0, 0.16))
	m.set_shader_parameter("rings", [
		_c4(_hsl(v, 0.93, 1.0, 0.13), 0.9),
		_c4(_hsl(v, 0.89, 0.95, 0.11), 0.7),
		_c4(_hsl(v, 0.85, 0.9, 0.09), 0.5)])
	m.set_shader_parameter("ring_step", ring_step)
	m.set_shader_parameter("smog", _hsl(v, 0.6, 0.3, 0.0))
	m.set_shader_parameter("smog_lit", _hsl(v, 0.84, 0.8, 0.08))
	m.set_shader_parameter("smog_top", sin(deg_to_rad(smog_top)))
	m.set_shader_parameter("smog_amount", smog_amount)
	m.set_shader_parameter("volcano", Vector3(volcano_azimuth / 360.0, volcano_width, volcano_height))
	m.set_shader_parameter("volcano_lit", _hsl(v, 0.74, 0.36, 0.0))
	m.set_shader_parameter("volcano_shade", _hsl(v, 0.62, 0.26, -0.06))
	m.set_shader_parameter("volcano_mix", volcano_strength)
	m.set_shader_parameter("volcano_rim", _hsl(v, 0.92, 0.95, 0.11))     # the clouds' rim
	m.set_shader_parameter("volcano_rim_shape", volcano_rim)
	m.set_shader_parameter("volcano_aura", Color.from_ok_hsl(0.25, 0.55, 0.975))   # far_islands.gd's cream
	m.set_shader_parameter("volcano_aura_shape", volcano_aura)
	m.set_shader_parameter("plume", _hsl(v, 0.475, 0.24, -0.05))     # (10% then 20% darker than 0.66)
	m.set_shader_parameter("plume_mix", plume_strength)
	m.set_shader_parameter("plume_tip", _hsl(v, 0.446, 0.55, 0.0))  # (10% then 20% darker than 0.62)     # the stable's red, richer than the base's grey mauve
	m.set_shader_parameter("plume_base", plume_base)
	m.set_shader_parameter("plume_shape", Vector3(plume_height, plume_lean, plume_rise))
	m.set_shader_parameter("crater_glow", _hsl(v, 0.80, 0.95, 0.06))
	m.set_shader_parameter("glow_mix", crater_glow)
	for k in ["cloud_scale", "cloud_wind", "coverage", "puffiness", "rim_width", "shade_reach", "dot_scale"]:
		m.set_shader_parameter(k, get(k))
	m.set_shader_parameter("seed", float(seed) * 0.137)
	var cl := cloud_light
	m.set_shader_parameter("sun_flat", sun_flat)
	m.set_shader_parameter("rim", _hsl(v, minf(0.92 + cl * 0.5, 0.99), 0.95, 0.11))
	m.set_shader_parameter("body_toward", _hsl(v, minf(0.79 + cl, 0.99), 0.46, 0.0))     # a shade under body_away: backlit
	m.set_shader_parameter("body_away", _hsl(v, minf(0.84 + cl, 0.99), 0.49, 0.02))      # #edc9bc on the volcanics' red
	m.set_shader_parameter("cloud_shade", _hsl(v, minf(0.70 + cl, 0.99), 0.31, -0.038))   # #b48382, a quarter of the way to white
	m.set_shader_parameter("ink", _hsl(v, 0.96, 0.75, 0.16))     # the clouds' outline: sun-coloured, #fcf4dd on the volcanics' red
	_mat = m


func _c4(c: Color, a: float) -> Vector4:
	c = c.srgb_to_linear()
	return Vector4(c.r, c.g, c.b, a)


## The venue's environment, with this sky behind everything.
func sky(e: Environment) -> void:
	if _mat == null or (not Engine.is_editor_hint() and "--sky=0" in OS.get_cmdline_user_args()):
		return
	var s := Sky.new()
	s.sky_material = _mat
	s.radiance_size = Sky.RADIANCE_SIZE_32
	e.sky = s
	e.background_mode = Environment.BG_SKY
	e.fog_sky_affect = fog_affect


func update(t: float) -> void:
	_driven = true
	if _mat:
		_mat.set_shader_parameter("now", t)


func _process(_delta: float) -> void:
	if not _driven and _mat:
		_mat.set_shader_parameter("now", Time.get_ticks_msec() / 1000.0)
