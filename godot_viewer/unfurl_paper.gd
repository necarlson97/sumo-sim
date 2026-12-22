extends Node3D
## The paper of an unfurl, in any 3D world: a page texture on a sheet that
## unrolls flat or rolls back up (unfurl.gdshader, closed form in `progress`),
## with the style's rods placed on the roll. unfurl.gd lays one over a 2D scene
## in a viewport of its own; a 3D scene (the kenshō parade's banners) adds one
## where it hangs.
##
## Frame: the flat page centred on this node, x right, y up, its face toward +z,
## `page_height` m tall (the width from the texture's aspect, kept to at most
## `max_width` if that is set). The roll curls toward +z, so its back shows.
##
## Styles (`STYLES`): "kakejiku" a hanging scroll, unrolling downward from a top
## stick (`top_stick`), a wooden rod with knobs at the roll's core; "makimono" a
## hand scroll, unrolling rightward; "split" a hand scroll from the middle out
## both ways; "scroll" split's two rolls held open on a window of a page longer
## than the view (the canon timeline): the texture is the window plus `scroll_pad`
## m each side (what shows on the rolls), and `roll_l` / `roll_r` m more paper are
## wound on each roll, so scrolling (the page source drawing a later window, the
## viewer setting the rolls) feeds one roll and draws off the other;
## "curl" one loose curl springing flat (a card, a tegata), "curl_down" the same from the
## top down (the canon timeline's portraits), "curl_up" from the bottom up (held at the
## bottom edge, rolling up to the top). `wear`
## (0..1) frays the edges: a crisp cut wobbled by low-detail noise, bites, tears.
##
## Timing, closed form: progress_at(t, open_at[, close_at]) unrolls from
## `open_at` over the style's duration (the rod bouncing back a little and
## settling), and rolls up from `close_at`.

signal refit                  # the page's size or style changed

const Style = preload("res://style.gd")

const STYLES := {
	"kakejiku": {"axis": 0, "split": false, "core": 0.014, "thickness": 0.0025, "rods": true,
		"top": true, "duration": 1.6, "settle": 0.025},
	"makimono": {"axis": 1, "split": false, "core": 0.012, "thickness": 0.0025, "rods": true,
		"top": false, "duration": 2.0, "settle": 0.015},
	"split": {"axis": 1, "split": true, "core": 0.011, "thickness": 0.0025, "rods": true,
		"top": false, "duration": 1.6, "settle": 0.015},
	"scroll": {"axis": 1, "split": true, "scroll": true, "core": 0.011, "thickness": 0.0009, "rods": true,
		"top": false, "duration": 1.6, "settle": 0.015},
	"curl": {"axis": 1, "split": false, "core": -1.0, "thickness": 0.0015, "rods": false,
		"top": false, "duration": 0.7, "settle": 0.0},
	"curl_down": {"axis": 0, "split": false, "core": -1.0, "thickness": 0.0015, "rods": false,
		"top": false, "duration": 0.7, "settle": 0.0},
	"curl_up": {"axis": 0, "split": false, "core": -1.0, "thickness": 0.0015, "rods": false,
		"top": false, "duration": 0.7, "settle": 0.0, "from_bottom": true},
}
const STRIPS := 480          # mesh rows along the roll
const WOOD := Color("8a5a3c")
const KNOB := Color("3d3340")
const CURL_TURNS := 1.3      # "curl": how many times round the card goes, rolled up
const CLOSE_SECS := 0.7

var texture: Texture2D:
	set(v):
		texture = v
		if _mat:
			_mat.set_shader_parameter("art", v)
			_fit()
var style := "kakejiku":
	set(v):
		style = v
		if _mat:
			_fit()
var wear := 0.0:
	set(v):
		wear = v
		if _mat:
			_mat.set_shader_parameter("wear", v)
var progress := 0.0:
	set(v):
		progress = v
		if _mat:
			_place()
var mount := 0.0                       # share of the page height: a border of mount_color round the art (a kakejiku's silk); 0 none
var mount_color := Color("8c7a6b")
var back_color := Color(0.90, 0.87, 0.81)
var page_height := 1.0                 # m
var max_width := 0.0                   # m: the page no wider than this (shorter instead); 0 any
var top_stick := true                  # a kakejiku's top stick (off where something else holds it: a crossbar)
var rod_scale := 1.0                   # the rods and knobs' thickness
var overrides := {}                    # shader uniform -> value, on top of the style
var scroll_pad := 0.0                  # m: "scroll": the texture's margin past each side of the window
var roll_l := 0.0:                     # m: "scroll": paper wound on the left roll beyond the pad
	set(v):
		roll_l = v
		if _mat:
			_place()
var roll_r := 0.0:
	set(v):
		roll_r = v
		if _mat:
			_place()

var page := Vector2(0.75, 1.0)         # m, as fitted
var cfg := {}                          # the style's STYLES entry
var core := 0.014                      # m, as fitted

var sway := []                         # [u1, u2, twist] (banner_sway.gd's at()), or empty: hanging straight
var sway_len := 0.0                    # m: the sway's line (0: the page's height)

var _mesh: MeshInstance3D
var _mat: ShaderMaterial
var _rods: Array = []                  # [Node3D per roll]
var _top: MeshInstance3D


func _ready() -> void:
	_mesh = MeshInstance3D.new()
	_mat = ShaderMaterial.new()
	_mat.shader = load("res://unfurl.gdshader")
	_mat.set_shader_parameter("art", texture)
	_mat.set_shader_parameter("wear", wear)
	_mesh.material_override = _mat
	_mesh.custom_aabb = AABB(Vector3(-4, -4, -1), Vector3(8, 8, 3))   # the vertices move
	add_child(_mesh)
	_fit()


## Rebuild after changing a plain setting (mount, page_height, max_width, overrides, ...).
func refresh() -> void:
	if _mat:
		_fit()


## Bends a hanging page (kakejiku) along a banner_sway.gd shape, `s` its at(t)
## (u1, u2: the upper and lower halves' directions in this node's frame, twist
## rad at the bottom), the line `len_m` m long (0: the page's height); [] hangs
## it straight again.
func set_sway(s: Array, len_m := 0.0) -> void:
	sway = s
	sway_len = len_m
	if _mat:
		_mat.set_shader_parameter("sway", not s.is_empty())
		if not s.is_empty():
			_mat.set_shader_parameter("sway_u1", s[0])
			_mat.set_shader_parameter("sway_u2", s[1])
			_mat.set_shader_parameter("sway_twist", s[2])
			_mat.set_shader_parameter("sway_len", len_m if len_m > 0.0 else page.y)
		_place()


## The frame `sl` m down the swaying page's middle line (unfurl.gdshader's sway):
## origin on the line, x across the page (along the bar, as its rows stay), y up
## the page square to x, z out of its face.
func sway_frame(sl: float) -> Transform3D:
	var top := Vector3(0.0, page.y * 0.5, 0.0)
	if sway.is_empty():
		return Transform3D(Basis(), top + Vector3.DOWN * sl)
	var L := sway_len if sway_len > 0.0 else page.y
	var M: Vector3 = top + (sway[0] as Vector3) * 0.5 * L
	var P: Vector3 = M + (sway[1] as Vector3) * 0.5 * L
	var K := 2.0 * M - 0.5 * (top + P)
	var q := sl / L
	var c := (1.0 - q) * (1.0 - q) * top + 2.0 * q * (1.0 - q) * K + q * q * P
	var tg := (2.0 * (1.0 - q) * (K - top) + 2.0 * q * (P - K)).normalized()
	var N := tg.cross(Vector3.RIGHT).normalized()
	var a: float = float(sway[2]) * q
	var ac := cos(a) * Vector3.RIGHT - sin(a) * N          # (rows along the bar: the page shears)
	var z := tg.cross(ac).normalized()
	return Transform3D(Basis(ac, z.cross(ac), z), c)


## The style's unroll time (s).
func duration() -> float:
	return float(STYLES.get(style, STYLES["kakejiku"])["duration"])


## Progress at clock `t` for a page unrolling from `open_at` over `secs` (0: the
## style's) and, if `close_at` is given, rolling up from then over `close_secs`.
func progress_at(t: float, open_at: float, close_at := INF, secs := 0.0, close_secs := CLOSE_SECS) -> float:
	var c: Dictionary = STYLES.get(style, STYLES["kakejiku"])
	var dur := secs if secs > 0.0 else float(c["duration"])
	var x := clampf((t - open_at) / dur, 0.0, 1.0)
	var p := 1.0 - pow(1.0 - x, 3.0)
	var after := t - open_at - dur
	if after > 0.0:     # the rod bounces back a little off the end and settles
		p = 1.0 - float(c["settle"]) * exp(-after * 5.0) * absf(sin(after * 11.0))
	if t > close_at:
		p = minf(p, 1.0 - ease_in_out(clampf((t - close_at) / close_secs, 0.0, 1.0)))
	return p


static func ease_in_out(x: float) -> float:
	return 4.0 * x * x * x if x < 0.5 else 1.0 - pow(-2.0 * x + 2.0, 3.0) / 2.0


# ---------------------------------------------------------------------- building

## Page size from the texture, the mesh, shader uniforms and rods for the style.
func _fit() -> void:
	cfg = STYLES.get(style, STYLES["kakejiku"])
	var aspect := 0.75
	if texture:
		aspect = float(texture.get_width()) / maxf(1.0, texture.get_height())
	var h := page_height
	if max_width > 0.0:
		h = minf(h, max_width / maxf(aspect, 0.01))
	var m: float = mount * h
	page = Vector2((h - 2.0 * m) * aspect + 2.0 * m, h)
	var axis: int = cfg["axis"]
	var span := page.y if axis == 0 else page.x
	core = float(cfg["core"])
	if core < 0.0:      # "curl": loose, CURL_TURNS round when rolled up
		core = span / (TAU * CURL_TURNS)
	var pm := PlaneMesh.new()
	pm.size = Vector2.ONE
	pm.subdivide_width = STRIPS if axis == 1 else 6
	pm.subdivide_depth = STRIPS if axis == 0 else 6
	_mesh.mesh = pm
	var u := {
		"page": page, "axis": axis, "split": cfg["split"], "core": core,
		"thickness": cfg["thickness"], "mount": m, "mount_color": mount_color,
		"back": back_color, "progress": progress,
		"scroll": cfg.get("scroll", false), "pad": scroll_pad, "from_bottom": cfg.get("from_bottom", false),
	}
	for k in overrides:
		u[k] = overrides[k]
	core = float(u["core"])
	for k in u:
		_mat.set_shader_parameter(k, u[k])
	_build_rods()
	_place()
	refit.emit()


func _build_rods() -> void:
	for r in _rods:
		r.queue_free()
	_rods.clear()
	if _top:
		_top.queue_free()
		_top = null
	if not cfg["rods"]:
		return
	var axis: int = cfg["axis"]
	var across := page.x if axis == 0 else page.y
	var r := core * rod_scale
	for i in (2 if cfg["split"] else 1):
		var rod := Node3D.new()
		var bar := MeshInstance3D.new()
		bar.mesh = Style.round_cylinder(r * 0.92, across + 0.02, 0.0, 16)     # (its hull wraps the caps)
		bar.material_override = Style.toon(WOOD, 0.004)
		rod.add_child(bar)
		for end in [-1.0, 1.0]:
			var knob := MeshInstance3D.new()
			knob.mesh = Style.round_cylinder(r * 1.5, 0.035, 0.0, 16)
			knob.position = Vector3(0, end * (across / 2.0 + 0.0275), 0)
			knob.material_override = Style.toon(KNOB, 0.004)
			rod.add_child(knob)
		if axis == 0:
			rod.rotation.z = PI / 2.0     # along x
		add_child(rod)
		_rods.append(rod)
	if cfg["top"] and top_stick:       # the hanging scroll's top stick, flat against the page's head
		_top = MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(page.x + 0.01, 0.022, 0.012)
		_top.mesh = bm
		_top.position = Vector3(0, page.y / 2.0 - 0.011, 0.007)
		_top.material_override = Style.toon(WOOD, 0.004)
		add_child(_top)


## The shader's progress and the rods at the roll's centre (unfurl.gdshader's maths).
func _place() -> void:
	_mat.set_shader_parameter("progress", progress)
	if _rods.is_empty():
		return
	var axis: int = cfg["axis"]
	var split: bool = cfg["split"]
	var span := page.y if axis == 0 else page.x
	var L := span * (0.5 if split else 1.0)
	var f := clampf(progress, 0.0, 1.0) * L
	var h: float = _mat.get_shader_parameter("thickness")
	var rf := sqrt(core * core + h * (L - f) / PI)
	if cfg.get("scroll", false):
		_mat.set_shader_parameter("roll_l", roll_l)
		_mat.set_shader_parameter("roll_r", roll_r)
		var w := page.x / 2.0 - scroll_pad
		f = clampf(progress, 0.0, 1.0) * w
		for i in _rods.size():
			var side := -1.0 if i == 0 else 1.0
			var rr := sqrt(core * core + h * (w - f + scroll_pad + (roll_l if i == 0 else roll_r)) / PI)
			_rods[i].position = Vector3(side * f, 0, rr)
		return
	if not sway.is_empty() and axis == 0 and not split:
		var fr := sway_frame(f)
		_rods[0].transform = Transform3D(fr.basis * Basis(Vector3.BACK, PI / 2.0), fr * Vector3(0, 0, rf))
		return
	for i in _rods.size():
		var dir := Vector3(0, -1, 0) if axis == 0 else Vector3(1, 0, 0)
		var start := Vector3(0, page.y / 2.0, 0) if axis == 0 else Vector3(-page.x / 2.0, 0, 0)
		if split:
			dir *= -1.0 if i == 0 else 1.0
			start = Vector3.ZERO
		_rods[i].position = start + dir * f + Vector3(0, 0, rf)
