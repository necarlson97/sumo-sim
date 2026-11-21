@tool
extends Node3D
## A stable's arena round the dohyo (docs/venues.md). The replay viewer loads
## one in place of the bare dohyo (dohyo.tscn) when the replay names a venue
## (meta "venue") or `--venue=ID` asks for one; it is then the viewer's
## `ground`, so it does what the dohyo does (setup(radius), the floor, the
## camera's colliders) and more:
##
##   - **Colour from the stable's hue.** tone(role) is the venue's palette, from
##     its stable's `hue` (data/stables/<stable_id>.json; `hue_override` tries
##     another, `--venue-hue=H`). Props never name a colour, only a role
##     (paper, tint, base, shade, deep, wood, wood_light, gold, ...), so the
##     whole hall recolours from the hue.
##   - **Props are parts**: any descendant with build(venue) is built by it,
##     after the venue is ready (so in the editor too: parts are @tool), and
##     rebuilt when its settings change (`rebuild(part)`).
##   - **Its own light**: environment() (sky or background, ambient, fog) and
##     key_light() replace the viewer's default sky and sun.
##   - **Its own seats**: seats(floor_y) gathers the cushions of every SeatRow
##     part (seat_row.gd) for the crowd, plus the five shimpan, and
##     crowd_opts() colours the crowd; `crowd_mode` is how full it starts.
##   - **Reactions** in the replay clock: plan(data, win, thuds) once per
##     replay, update(t) every frame, both handed on to every part that has
##     them. Closed form in t, so scrubbing and slowmo just work.
##
## The physics' geometry (the mound, bales, floor height) is the Dohyo child,
## dohyo.tscn, untouched; venues keep their props out of the keep-out zone
## round it (KEEP_OUT past the mound's foot) but for spectators on the floor.

const DohyoShape = preload("res://dohyo_shape.gd")
const Pillows = preload("res://spectator_pillows.gd")
const Style = preload("res://style.gd")

const KEEP_OUT := 1.5          # m past the mound's foot kept clear of props

static var hue_override := -1.0     # --venue-hue
static var fog_override := Vector3(-1, -1, -1)     # --venue-fog=BEGIN,END,AMOUNT (m, m, 0..1)

@export var stable_id := "royal_bloods":
	set(v):
		stable_id = v
		_hue = -1.0
		_rebuild_all()
@export var crowd_mode := "50%"          # crowd.gd's mode when the command line names none
@export var shimpan_pillow_role := ""     # a role for the shimpan's cushions (none: crowd.gd's grey)
@export var band := Vector2(0.70, 0.92):  # OK-HSL lightness of the darkest and lightest roles (see ROLES)
	set(v):
		band = v
		_rebuild_all()
@export var wind := Vector2.ZERO          # m/s over the floor (x, z): the hall's air; ash, flames and embers drift and lean with it (local_wind())
@export var roles := {}:                 # this venue's own take on some roles: role -> as ROLES' entries
	set(v):
		roles = v
		_rebuild_all()
@export_group("Light")
@export var background := "haze"        # a role: the colour behind everything
@export var ambient_role := "tint"
@export var ambient_energy := 0.30
@export var key_pitch := -62.0           # degrees
@export var key_yaw := 30.0
@export var key_energy := 0.85
@export var key_warmth := 0.06           # how far the key light leans to the gold
@export_group("Fog")
@export var fog_role := "haze"
@export var fog_begin := 4.0             # m from the camera
@export var fog_end := 16.0
@export var fog_amount := 0.8            # how much of the fog colour at fog_end
@export_group("Floor")
@export var floor_role := "floor"
@export var floor_fade := Vector2(200.0, 300.0)   # m: the floor fades out to the sky between these (walls, not the sky, end it)
@export var floor_hidden := false        # no floor plane at all (a venue whose own deck or ground replaces it: Tide Hall); the camera can go below the floor's height then
@export var pitch_max := 0.3             # rad the orbit camera may look up (from below its target: Tide Hall's goes under the sea)

var _hue := -1.0
var _built := false
var _part_list: Array = []     # every part, as of the last build
var _key: DirectionalLight3D = null
var _env: Environment = null


func _ready() -> void:
	_rebuild_all()


# ------------------------------------------------------------------ palette

## The stable's hue as an OK-HSL hue (0..1). The stable files' `hue` is an
## HSV hue (as the world map and cards use it); this is the same colour's hue
## in OK-HSL, where the palette is worked out so its lightness steps are even.
func hue() -> float:
	if hue_override >= 0.0 and not Engine.is_editor_hint():
		return Color.from_hsv(hue_override, 0.62, 0.93).ok_hsl_h
	if _hue < 0.0:
		var h := 0.0
		var path := ProjectSettings.globalize_path("res://").path_join("../data/stables/%s.json" % stable_id).simplify_path()
		if FileAccess.file_exists(path):
			var d = JSON.parse_string(FileAccess.get_file_as_string(path))
			if d is Dictionary:
				h = float(d.get("hue", 0.0))
		_hue = Color.from_hsv(h, 0.62, 0.93).ok_hsl_h
	return _hue


## The palette, by role. A venue must sit at the bare dohyo's value
## (scripts/venue_value.py measures it), so every role is a step within one
## thin, light band of OK-HSL lightness, `band` (x the darkest role, y the
## lightest), rather than a lightness of its own: ROLES gives each its place
## in the band (0 darkest .. 1 lightest), its saturation, and its hue (the
## stable's, or turned toward another: wood a little warm, gold its own).
const ROLES := {
	# role: [place in the band, saturation, hue: null = the stable's, [toward, share], or a fixed hue]
	"paper": [1.0, 0.22, null],
	"haze": [0.92, 0.20, null],        # the background and fog
	"tint": [0.86, 0.30, null],
	"skin": [0.86, 0.25, [0.08, 0.6]],
	"floor": [0.78, 0.16, null],
	"light": [0.72, 0.34, null],
	"base": [0.58, 0.40, null],
	"wood_light": [0.55, 0.20, [0.08, 0.45]],
	"strong": [0.45, 0.50, null],
	"shade": [0.42, 0.28, null],
	"wood": [0.25, 0.18, [0.08, 0.45]],
	"deep": [0.18, 0.26, null],
	"gold": [0.78, 0.60, 0.24],
	"gold_deep": [0.52, 0.45, 0.21],
	"complement": [0.65, 0.35, "complement"],
}


func tone(role: String) -> Color:
	if not ROLES.has(role) and not roles.has(role):
		push_warning("venue: no role %s" % role)
		return Color.MAGENTA
	var r: Array = roles.get(role, ROLES.get(role))
	var h := hue()
	var rh = r[2]
	if rh is Array:
		h = _toward(h, rh[0], rh[1])
	elif rh is String:
		h = fposmod(h + 0.5, 1.0)
	elif rh != null:
		h = float(rh)
	return Color.from_ok_hsl(h, float(r[1]), lerpf(band.x, band.y, float(r[0])))


## Hue `h` turned a share `k` of the short way toward `to`.
static func _toward(h: float, to: float, k: float) -> float:
	var d := fposmod(to - h + 0.5, 1.0) - 0.5
	return fposmod(h + d * k, 1.0)


## A toon material in `role`'s colour, ink-outlined (outline width in metres).
func mat(role: String, outline := 0.012) -> ShaderMaterial:
	return Style.toon(tone(role), outline)


## An unshaded, glowing flat colour (lanterns, the lit side of paper).
func glow_mat(role: String, energy := 1.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = tone(role) * energy
	m.disable_fog = false
	return m


func ink() -> Color:
	return tone("deep").lerp(Style.INK, 0.3).darkened(0.2)


# ------------------------------------------------------------------- parts

func _parts(n: Node, out: Array) -> Array:
	for c in n.get_children():
		if c.has_method("build"):
			out.append(c)
		_parts(c, out)
	return out


func _rebuild_all() -> void:
	if not is_inside_tree():
		return
	_part_list = _parts(self, [])
	# skies first: other parts read environment() while they build (the fog's
	# haze), which caches it, and it has to have the sky in it by then
	for p in _part_list:
		if p.has_method("sky"):
			p.build(self)
	for p in _part_list:
		if not p.has_method("sky"):
			p.build(self)
	_built = true


## Called by a part whose settings changed (in the editor).
func rebuild(part: Node) -> void:
	if _built and is_inside_tree():
		part.build(self)


## The venue a part belongs to (its nearest ancestor that is one).
static func of(n: Node) -> Node:
	var p := n.get_parent()
	while p and not p.has_method("tone"):
		p = p.get_parent()
	return p


# --------------------------------------------------------- the viewer's API

## As dohyo.gd's: build the dohyo (the physics' shape) for a ring of `radius`.
func setup(radius: float) -> void:
	var d := get_node_or_null("Dohyo")
	if d:
		d.setup(radius)
		var fm: ShaderMaterial = d.get("floor_material")
		if fm:
			var f := tone(floor_role)
			fm.set_shader_parameter("clay", f)
			fm.set_shader_parameter("clay_dark", f.darkened(0.04))
			fm.set_shader_parameter("fade", floor_fade)
			if floor_hidden:
				for c in d.get_children():
					if c is MeshInstance3D and c.material_override == fm:
						c.visible = false
					if c is StaticBody3D:     # the camera's floor goes too (the mound's hull stays)
						for cs in c.get_children():
							if cs is CollisionShape3D and cs.shape is WorldBoundaryShape3D:
								cs.disabled = true


func floor_y() -> float:
	return -DohyoShape.value("clay_height")


func environment() -> Environment:
	if _env:
		return _env
	if fog_override.x >= 0.0:
		fog_begin = fog_override.x
		fog_end = fog_override.y
		fog_amount = fog_override.z
	var e := Environment.new()
	e.background_mode = Environment.BG_COLOR
	e.background_color = tone(background)
	e.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	e.ambient_light_color = tone(ambient_role)
	e.ambient_light_energy = ambient_energy
	e.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	e.fog_enabled = fog_amount > 0.0
	e.fog_mode = Environment.FOG_MODE_DEPTH
	e.fog_light_color = tone(fog_role)
	e.fog_light_energy = 1.0
	e.fog_density = fog_amount
	e.fog_depth_begin = fog_begin
	e.fog_depth_end = fog_end
	e.fog_depth_curve = 1.0
	e.fog_sky_affect = 1.0
	e.fog_sun_scatter = 0.0
	if _part_list.is_empty():
		_part_list = _parts(self, [])
	for p in _part_list:
		if p.has_method("sky"):
			p.sky(e)       # a part with a sky of its own (sunset_sky.gd) puts it behind everything
	_env = e
	return e


## The venue's sun (made once, added under the venue).
func key_light() -> DirectionalLight3D:
	if _key:
		return _key
	var s := Style.sun(key_pitch, key_yaw)
	s.light_color = Color(1, 1, 1).lerp(tone("gold"), key_warmth * 4.0)
	s.light_energy = key_energy
	s.directional_shadow_max_distance = 40.0     # (the far b-roll cameras see the whole hall)
	s.name = "KeyLight"
	add_child(s)
	_key = s
	return s


## Every SeatRow's cushions and the five shimpan, as spectator_pillows.gd's.
func seats(floor_y: float) -> Dictionary:
	var pillows: Array = []
	var group := 0
	for p in _part_list:
		if p.has_method("pillows"):
			for pl in p.pillows(group):
				pillows.append(pl)
			group += 1
	return {"pillows": pillows, "shimpan": Pillows.dohyo(floor_y)["shimpan"]}


## The crowd's colours (spectator_seater.gd options).
func crowd_opts() -> Dictionary:
	var o := {"robe": [tone("tint"), tone("base")], "skin": [tone("skin"), tone("paper")],
		"pillow": [tone("deep"), tone("shade")], "shimpan_color": tone("shade")}
	if shimpan_pillow_role != "":
		o["shimpan_pillow"] = tone(shimpan_pillow_role)
	return o


## The venue's `wind` in `n`'s own frame (x, z), for a part's shader.
func local_wind(n: Node3D) -> Vector2:
	var w := n.global_transform.basis.inverse() * Vector3(wind.x, 0.0, wind.y)
	return Vector2(w.x, w.z)


## The stands' cutaway for the crowd (crowd.gdshaderinc crowd_cut): the first
## part that has one (bleachers.gd), else none.
func crowd_cut() -> Vector2:
	for p in _part_list:
		if p.has_method("crowd_cut"):
			return p.crowd_cut()
	return Vector2.ZERO


func plan(data: Dictionary, win: Dictionary, thuds: Array) -> void:
	for p in _part_list:
		if p.has_method("plan"):
			p.plan(data, win, thuds)


func update(t: float) -> void:
	for p in _part_list:
		if p.has_method("update"):
			p.update(t)
