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
@export var shimpan_seats := true        # the five shimpan's cushions round the mound (a training hall has none)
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
@export_group("Sun")
## Where the sun is, from the dohyo's compass (north -Z, the shomen; east +X):
## a local solar time on a date at a latitude, so it rises in the east, is due
## south at noon and sets in the west. The key light shines from it, and so
## does any sky that draws a sun (sun_dir(), sun_compass()). Below the horizon
## the key light is a full moon opposite it. Try others with
## `-- --sun-time=HH:MM --sun-date=MM-DD [--latitude=DEG]`.
@export var sun_time := "11:05"          # local solar time
@export var sun_date := "09-15"          # month-day (aki basho)
@export var latitude := 35.0             # degrees north
@export var key_min_elevation := 0.0     # degrees: the key light comes from the sun's bearing but never lower than this (a low sunset sky that still lights the ring from above)
@export_group("Light")
@export var soft_share := 0.0             # >0: the sun split in two, this share of it a faint light whose shadows only parts on SOFT_LAYER cast (soft_layer()): a structure's shadows that much lighter, the wrestlers' at full depth
@export var key_energy := 0.85
@export var key_warmth := 0.06           # how far the key light leans to the gold
@export var key_tint := 0.0              # how far it leans to the stable's own hue ("light"), after the gold (a training hall's lamps)
@export_group("Fog")
@export var fog_role := "haze"
@export var fog_begin := 4.0             # m from the camera
@export var fog_end := 16.0
@export var fog_amount := 0.8            # how much of the fog colour at fog_end
@export_group("Floor")
@export var floor_role := "floor"
@export var floor_fade := Vector2(200.0, 300.0)   # m: the floor fades out to the sky between these (walls, not the sky, end it)
@export var floor_hidden := false        # no floor plane (a venue whose own deck or ground replaces it: Tide Hall), only the clay spilled round the mound's foot; the camera can go below the floor's height then
@export var pitch_max := 1.3             # rad the orbit camera may look up (from below its target: Tide Hall's goes under the sea)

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
				# the floor plane draws only the clay spilled round the mound's foot, a
				# hair over the deck (flush with the floor's height) so it doesn't fight it
				fm.set_shader_parameter("spill_only", true)
				for c in d.get_children():
					if c is MeshInstance3D and c.material_override == fm:
						c.position.y += 0.003
						c.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
						c.remove_from_group("ink_occluders")    # (no depth-only plane in the ink view over the sea)
						for o in c.get_children():
							if o.name == "InkOccluder":
								o.queue_free()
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
	var c := sun_compass()
	if c.y < 0.0:                            # night: a full moon, opposite the sun
		c = Vector2(fposmod(c.x + 180.0, 360.0), -c.y)
	c.y = maxf(c.y, key_min_elevation)
	# a DirectionalLight3D shines down its -Z: pitch down by the elevation, then
	# yaw so it points away from the bearing (compass az: yaw = 180 - az)
	var s := Style.sun(-c.y, 180.0 - c.x)
	s.light_color = Color(1, 1, 1).lerp(tone("gold"), key_warmth * 4.0).lerp(tone("light"), key_tint)
	s.light_energy = key_energy
	s.directional_shadow_max_distance = 40.0     # (the far b-roll cameras see the whole hall)
	# the last cascade starts at split_3 x 40 m; past it its texels (and the bias,
	# which scales with them) swallow a small overhang's shadow (an eave's 0.3 m on
	# the wall under it: lit from 20 m on with the default 0.5), so keep it past the
	# far walls of a ~31 m courtyard seen from inside
	s.directional_shadow_split_3 = 0.8
	s.name = "KeyLight"
	add_child(s)
	_key = s
	if soft_share > 0.0:
		# the split sun: the key keeps every shadow but SOFT_LAYER's, a faint twin
		# pointing the same way casts only theirs (Light3D.shadow_caster_mask), so lit
		# surfaces get the same light and those shadows take away only `soft_share`
		var f := s.duplicate() as DirectionalLight3D
		s.light_energy = key_energy * (1.0 - soft_share)
		s.shadow_caster_mask = 0xFFFFFFFF & ~SOFT_LAYER
		f.light_energy = key_energy * soft_share
		f.shadow_caster_mask = SOFT_LAYER
		f.name = "SoftShadowLight"
		add_child(f)
	return s


## Render layer whose meshes cast only the faint half of a split sun's shadows
## (`soft_share`); none without a split.
const SOFT_LAYER := 1 << 18     # render layer 19

func soft_layer() -> int:
	return SOFT_LAYER if soft_share > 0.0 else 0


## The sun as (compass bearing, elevation) in degrees: 0 north (-Z), 90 east
## (+X); elevation below 0 under the horizon. From sun_time / sun_date /
## latitude, or the command line's `--sun-time=` / `--sun-date=` / `--latitude=`.
func sun_compass() -> Vector2:
	var t := sun_time
	var d := sun_date
	var lat := latitude
	if not Engine.is_editor_hint():
		for a in OS.get_cmdline_user_args():
			if a.begins_with("--sun-time="):
				t = a.substr(11)
			elif a.begins_with("--sun-date="):
				d = a.substr(11)
			elif a.begins_with("--latitude="):
				lat = float(a.substr(11))
	return solar(_hours(t), _day_of_year(d), lat)


## The way to the sun (unit, world space, y up), so a sky's sun disc and a lens
## flare (sunset_sky.gd, summit_sky.gd, lens_flare.gd) sit where its light comes
## from (the key light's bearing; its elevation too unless key_min_elevation lifts it).
func sun_dir() -> Vector3:
	var c := sun_compass()
	var az := deg_to_rad(c.x)
	var el := deg_to_rad(c.y)
	return Vector3(sin(az) * cos(el), sin(el), -cos(az) * cos(el))


## How the real sky stands at the sun's time, date and latitude: the basis taking a
## world direction to the equatorial one (z the north celestial pole, x toward right
## ascension 0), for the stars of sky_stars.gdshaderinc (night_sky.gd). Local sidereal
## time is the sun's right ascension plus the solar hour from noon; the sun's place is
## the usual approximation (an equinox on day 80), within a degree or so of solar().
func sky_frame() -> Basis:
	var t := sun_time
	var d := sun_date
	var lat := latitude
	if not Engine.is_editor_hint():
		for a in OS.get_cmdline_user_args():
			if a.begins_with("--sun-time="):
				t = a.substr(11)
			elif a.begins_with("--sun-date="):
				d = a.substr(11)
			elif a.begins_with("--latitude="):
				lat = float(a.substr(11))
	return equatorial_frame(_hours(t), _day_of_year(d), lat)


static func equatorial_frame(hour: float, day: int, lat_deg: float) -> Basis:
	var lam := TAU * float(day - 80) / 365.24
	var eps := deg_to_rad(23.44)
	var ra_sun := atan2(cos(eps) * sin(lam), cos(lam))
	var lst := ra_sun + deg_to_rad(15.0 * (hour - 12.0))
	var phi := deg_to_rad(lat_deg)
	var cols: Array[Vector3] = []
	for w in [Vector3.RIGHT, Vector3.UP, Vector3.BACK]:
		var east: float = w.x
		var up: float = w.y
		var north: float = -w.z
		var a := cos(phi) * up - sin(phi) * north      # toward the meridian on the equator
		var b := -east                                  # toward hour angle 6 h (west)
		var c := sin(phi) * up + cos(phi) * north       # toward the pole
		cols.append(Vector3(a * cos(lst) + b * sin(lst), a * sin(lst) - b * cos(lst), c))
	return Basis(cols[0], cols[1], cols[2])


## The sun's (compass bearing, elevation) in degrees at a local solar time
## (hours) on a day of the year at a latitude (degrees north; the usual
## declination approximation, good to a degree or so).
static func solar(hour: float, day: int, lat_deg: float) -> Vector2:
	var decl := deg_to_rad(-23.44 * cos(TAU * float(day + 10) / 365.0))
	var h := deg_to_rad(15.0 * (hour - 12.0))
	var phi := deg_to_rad(lat_deg)
	var el := asin(sin(phi) * sin(decl) + cos(phi) * cos(decl) * cos(h))
	var az := atan2(-sin(h) * cos(decl), cos(phi) * sin(decl) - sin(phi) * cos(decl) * cos(h))
	return Vector2(fposmod(rad_to_deg(az), 360.0), rad_to_deg(el))


static func _hours(s: String) -> float:
	var p := s.split(":")
	return float(p[0]) + (float(p[1]) / 60.0 if p.size() > 1 else 0.0)


static func _day_of_year(s: String) -> int:
	const BEFORE := [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
	var p := s.split("-")
	return BEFORE[clampi(int(p[0]) - 1, 0, 11)] + int(p[1]) if p.size() > 1 else 258


## Every SeatRow's cushions and the five shimpan, as spectator_pillows.gd's.
func seats(floor_y: float) -> Dictionary:
	var pillows: Array = []
	var group := 0
	for p in _part_list:
		if p.has_method("pillows"):
			for pl in p.pillows(group):
				pillows.append(pl)
			group += 1
	return {"pillows": pillows, "shimpan": Pillows.dohyo(floor_y)["shimpan"] if shimpan_seats else []}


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
