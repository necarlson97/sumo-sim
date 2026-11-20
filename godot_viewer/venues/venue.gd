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

@export var stable_id := "royal_bloods":
	set(v):
		stable_id = v
		_hue = -1.0
		_rebuild_all()
@export var crowd_mode := "50%"          # crowd.gd's mode when the command line names none
@export_group("Light")
@export var background := "night"        # a role: the colour behind everything
@export var ambient_role := "tint"
@export var ambient_energy := 0.25
@export var key_pitch := -62.0           # degrees
@export var key_yaw := 30.0
@export var key_energy := 0.35
@export var key_warmth := 0.06           # how far the key light leans to the gold
@export_group("Fog")
@export var fog_role := "night"
@export var fog_begin := 5.0             # m from the camera
@export var fog_end := 20.0
@export var fog_amount := 0.85           # how much of the fog colour at fog_end
@export_group("Floor")
@export var floor_role := "floor"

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


## The palette, by role: OK-HSL tints and shades of the stable's hue, greyer as
## they darken, plus two accents (gold, and the hue's complement) for sparing use.
func tone(role: String) -> Color:
	var h := hue()
	match role:
		"paper": return Color.from_ok_hsl(h, 0.22, 0.93)
		"tint": return Color.from_ok_hsl(h, 0.30, 0.82)
		"light": return Color.from_ok_hsl(h, 0.34, 0.72)
		"base": return Color.from_ok_hsl(h, 0.38, 0.60)
		"strong": return Color.from_ok_hsl(h, 0.50, 0.50)
		"shade": return Color.from_ok_hsl(h, 0.30, 0.44)
		"deep": return Color.from_ok_hsl(h, 0.26, 0.32)
		"night": return Color.from_ok_hsl(h, 0.22, 0.20)
		"floor": return Color.from_ok_hsl(h, 0.14, 0.42)
		"wood": return Color.from_ok_hsl(_toward(h, 0.08, 0.45), 0.16, 0.38)
		"wood_light": return Color.from_ok_hsl(_toward(h, 0.08, 0.45), 0.18, 0.56)
		"gold": return Color.from_ok_hsl(0.24, 0.55, 0.74)
		"gold_deep": return Color.from_ok_hsl(0.21, 0.42, 0.58)
		"complement": return Color.from_ok_hsl(fposmod(h + 0.5, 1.0), 0.35, 0.66)
		"skin": return Color.from_ok_hsl(_toward(h, 0.08, 0.6), 0.25, 0.80)
	push_warning("venue: no role %s" % role)
	return Color.MAGENTA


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
	return tone("night").lerp(Style.INK, 0.5).darkened(0.25)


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
	for p in _part_list:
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
			fm.set_shader_parameter("fade", Vector2(200.0, 300.0))    # walls, not the sky, end the floor


func floor_y() -> float:
	return -DohyoShape.value("clay_height")


func environment() -> Environment:
	if _env:
		return _env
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
	return {"robe": [tone("tint"), tone("base")], "skin": [tone("skin"), tone("paper")],
		"pillow": [tone("deep"), tone("shade")], "shimpan_color": tone("deep")}


func plan(data: Dictionary, win: Dictionary, thuds: Array) -> void:
	for p in _part_list:
		if p.has_method("plan"):
			p.plan(data, win, thuds)


func update(t: float) -> void:
	for p in _part_list:
		if p.has_method("update"):
			p.update(t)
