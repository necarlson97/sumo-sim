@tool
extends "res://venues/venue_part.gd"
## A clear night sky for an outdoor venue (night_sky.gdshader; Lantern Hall):
## the venue calls sky(environment) and this swaps the flat background for it.
## A gradient by elevation in OK-HSL off the stable's hue (by default turned to
## its complement, `hue_shift` 0.5: a warm stable's night is a cool blue-violet),
## lighter and hazier at the horizon; small crisp round stars in three
## off-white shades with a little bloom; shooting stars now and then, each lane
## one per `period` s at a hashed moment, fast (`duration`). Closed form in the
## replay clock (update). `-- --sky=0` keeps the venue's flat background.
## The stars are `sky_stars.gdshaderinc`, shared with summit_sky.gd (which
## extends this script: its own shader, `_shader()`, the stars set here).

const SkyShader = preload("res://venues/night_sky.gdshader")
const Catalogue = preload("res://venues/sky_catalogue.gd")

## Gradient stops, horizon up: [elevation in degrees, lightness, saturation]
@export var stops := [
	[0.0, 0.74, 0.10],
	[5.0, 0.6, 0.16],
	[16.0, 0.44, 0.24],
	[40.0, 0.33, 0.3],
	[90.0, 0.27, 0.34],
]
@export var hue_shift := 0.5              # turns off the stable's hue (0.5: its complement)
@export var below := [0.72, 0.08]          # under the horizon: [lightness, saturation]
@export_group("Stars")
@export var star_cells := 70.0
@export var star_share := 0.045
@export var star_size := Vector2(0.0009, 0.0024)
@export var bloom := 0.22
@export var twinkle := 0.12
@export var star_strength := 1.0          # how much of the stars shows (a pale day sky: faint)
## The real sky's stars (data/stars.json, sky_catalogue.gd), turned for the venue's sun
## time / date / latitude (venue.gd sky_frame()); off: hashed ones (star_cells,
## star_share). `-- --stars=hash` (or `real`) overrides it.
@export var real_stars := true
@export var star_mags := Vector3(5.5, -1.0, 1.3)   # faintest shown, brightest, size power
@export var real_size := Vector2(0.0008, 0.0048)   # rad: the faintest .. the brightest real star (star_size is the hashed ones')
@export var faint_alpha := 0.8            # the faintest stars' opacity
@export_group("Shooting stars")
## per lane: period (s), duration (s), length (rad)
@export var lanes := [Vector3(9.0, 0.55, 0.38), Vector3(14.0, 0.7, 0.5)]
@export var seed := 0
@export var fog_affect := 0.0              # how much the venue's fog covers the sky

var _mat: ShaderMaterial
var _driven := false


func _hsl(v: Node, l: float, s: float) -> Color:
	var h: float = v.hue() if v else 0.26
	return Color.from_ok_hsl(fposmod(h + hue_shift, 1.0), s, l)


## The sky's colour at the horizon (for the venue's fog and background to match).
func horizon(v: Node) -> Color:
	return _hsl(v, float(stops[0][1]), float(stops[0][2]))


func _shader() -> Shader:
	return SkyShader


func _make(v: Node) -> void:
	var m := ShaderMaterial.new()
	m.shader = _shader()
	var arr: Array = []
	for s in stops:
		var c := _hsl(v, float(s[1]), float(s[2])).srgb_to_linear()      # (arrays skip source_color's conversion)
		arr.append(Vector4(c.r, c.g, c.b, sin(deg_to_rad(float(s[0])))))
	while arr.size() < 8:
		arr.append(arr[-1])
	m.set_shader_parameter("stops", arr)
	m.set_shader_parameter("stop_n", stops.size())
	m.set_shader_parameter("below", _hsl(v, float(below[0]), float(below[1])))
	for k in ["star_cells", "star_share", "star_size", "bloom", "twinkle", "star_strength"]:
		m.set_shader_parameter(k, get(k))
	var real := real_stars
	for a in ([] if Engine.is_editor_hint() else OS.get_cmdline_user_args()):
		if a.begins_with("--stars="):
			real = a.substr(8) != "hash"
	var tex: Array = Catalogue.textures() if real else []
	m.set_shader_parameter("real_stars", not tex.is_empty())
	if not tex.is_empty():
		m.set_shader_parameter("star_index", tex[0])
		m.set_shader_parameter("star_data", tex[1])
		m.set_shader_parameter("star_mags", star_mags)
		m.set_shader_parameter("faint_alpha", faint_alpha)
		m.set_shader_parameter("star_size", real_size)
		m.set_shader_parameter("sky_frame", v.sky_frame() if v and v.has_method("sky_frame") else Basis())
	# three off-whites: a warm cream toward the stable's hue, a cool one toward the sky's, a pale one between
	var h: float = v.hue() if v else 0.26
	m.set_shader_parameter("star_a", Color.from_ok_hsl(h, 0.5, 0.97))
	m.set_shader_parameter("star_b", Color.from_ok_hsl(fposmod(h + hue_shift, 1.0), 0.45, 0.96))
	m.set_shader_parameter("star_c", Color.from_ok_hsl(h, 0.25, 0.99))
	m.set_shader_parameter("meteor", Color.from_ok_hsl(h, 0.4, 0.985))
	var la: Array = []
	for i in 4:
		var l: Vector3 = lanes[i] if i < lanes.size() else Vector3(10, 0.5, 0.3)
		la.append(Vector4(l.x, l.y, l.z, 3.7 * i + 1.3))
	m.set_shader_parameter("lanes", la)
	m.set_shader_parameter("lane_n", mini(lanes.size(), 4))
	m.set_shader_parameter("seed", float(seed) * 0.173)
	_mat = m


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
