extends Node3D
## How much a drill's dummy is weakened by the difficulty: the `strength` dial (B's muscles x
## it, set at reset, 0.8 at the ladder's easiest, 1 at its top: scripts/ladder.py) as a
## progress bar in the flex icon (assets/icons/flex.png with its light sticker rim taken off
## as it loads, `_core`; weight_gauge.gdshader draws its own outline) beside B's head on its outer side on screen, filled from the elbow up in B's
## own hue to the strength left, the empty top the weakening, with the strength in % under it.
## Under the lift's weight gauge when there is one. Only in replays whose dial was under 1
## (drill_help "strength", Drills.help_meta, since 2026-12-16); `--flex=0` leaves it out (I,
## the icons, hides it too). Not the pull dummy's give, a reaction (drill_help.gd's knees).

const Style = preload("res://style.gd")

const SIZE := 0.26            # m, the art's square
const BESIDE := 0.08          # m between the head's side and the art's (as weight_gauge.gd)
const UP := -0.02             # m the art's centre sits over the head's centre
const UNDER_WEIGHT := 0.42    # m lower when the lift's weight gauge is beside the head
const EMPTY := 0.9            # the empty arm: ink this far toward paper (as the weight's)
const RES := 270              # px the art is cut down to before its rim is taken off
const RIM := Vector2(0.8, 0.92)   # luma: the art's grey below, its white rim above

var strength := 1.0
var under_weight := false
var _head: Node3D
var _other: Node3D            # A's head, to find B's outer side on screen
var _head_r := 0.11
var _quad: MeshInstance3D
var _label: Label3D


## False if the replay's dummy wasn't weakened (then nothing is built).
func setup(data: Dictionary, bodies: Array, b_colour: Color, weight_gauge: bool) -> bool:
	if "--flex=0" in OS.get_cmdline_user_args():
		return false
	var h = data.get("drill_help")
	if not h is Dictionary or not h.has("strength") or not h.has("a_head") or not h.has("b_head"):
		return false
	strength = clampf(float(h["strength"]), 0.0, 1.0)
	if strength >= 1.0:
		return false
	var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/flex.png").simplify_path()
	if not FileAccess.file_exists(path):
		return false
	under_weight = weight_gauge
	_head = bodies[int(h["b_head"])]
	_other = bodies[int(h["a_head"])]
	for g in data["geoms"]:
		if int(g["body"]) == int(h["b_head"]) and str(g["name"]).ends_with("head"):
			_head_r = float(g["size"][0])
	var img := _core(Image.load_from_file(path))
	img.fix_alpha_edges()
	img.generate_mipmaps()
	var mat := ShaderMaterial.new()
	mat.shader = load("res://weight_gauge.gdshader")
	mat.set_shader_parameter("icon", ImageTexture.create_from_image(img))
	mat.set_shader_parameter("base_v", 0.938)     # the art's grey: the elbow's bottom ...
	mat.set_shader_parameter("top_v", 0.052)      # ... to the fist's top (v down)
	mat.render_priority = 11
	var q := QuadMesh.new()
	q.size = Vector2.ONE
	_quad = MeshInstance3D.new()
	_quad.mesh = q
	_quad.material_override = mat
	_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_quad.scale = Vector3.ONE * SIZE
	_quad.set_instance_shader_parameter("bg", Style.INK.lerp(Style.PAPER, EMPTY))
	_quad.set_instance_shader_parameter("fill", b_colour)
	_quad.set_instance_shader_parameter("value", strength)
	add_child(_quad)
	_label = Label3D.new()
	_label.text = "%d%%" % roundi(100.0 * strength)
	_label.font = Style.font(800)
	_label.font_size = 26
	_label.pixel_size = 0.0035
	_label.modulate = b_colour.darkened(0.35)
	_label.outline_size = 10
	_label.outline_modulate = Style.PAPER
	_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_label.no_depth_test = true
	_label.render_priority = 12
	_label.outline_render_priority = 11
	add_child(_label)
	return true


func update(_t: float) -> void:
	if _quad == null:
		return
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var right := cam.global_transform.basis.x
	var head := _head.global_position
	var out := right * (1.0 if (head - _other.global_position).dot(right) >= 0.0 else -1.0)
	var down := cam.global_transform.basis.y
	var at := head + out * (_head_r + BESIDE + 0.5 * SIZE) + Vector3.UP * UP
	if under_weight:
		at -= down * UNDER_WEIGHT
	_quad.global_position = at
	_label.global_position = at - down * (0.5 * SIZE + 0.03)


## The art's grey alone: its white rim made clear (the gauge's outline stands in for it).
static func _core(src: Image) -> Image:
	var img := src.duplicate() as Image
	img.convert(Image.FORMAT_RGBA8)
	img.fix_alpha_edges()       # (the clear ground is black: resized into the rim's edge it would read as grey art)
	img.resize(RES, RES, Image.INTERPOLATE_LANCZOS)
	for y in RES:
		for x in RES:
			var c := img.get_pixel(x, y)
			var l := (c.r + c.g + c.b) / 3.0
			img.set_pixel(x, y, Color(c.r, c.g, c.b, c.a * (1.0 - smoothstep(RIM.x, RIM.y, l))))
	return img
