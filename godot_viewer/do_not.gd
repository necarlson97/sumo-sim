extends Node3D
## A "do not" sign: a piece of icon art (punch, ...) in its own tint, pulsing
## gently in size, with a red ring and bar over it. The art is an event icon
## sticker (icon.gdshader); the ring and bar are drawn by do_not.gdshader (also
## camera-facing and over everything, but no paper outline), at a higher render
## priority than the stickers, so the bar always crosses the art. RING_WIDTH and
## BAR_WIDTH set their thickness.
##
## The owner places and sizes this node (its scale = the sign's width in m) and
## calls pulse(t) each frame. event_icons.gd uses it for a punch foul.

const COLOR := Color("ff5f4a")         # the ring and bar (event_icons.gd FAIL_COLOR)
const RING_WIDTH := 0.26               # share of the sign's radius
const BAR_WIDTH := 0.26                # likewise, across the bar
const SIZE := 0.86                     # the sign's share of the node's scale (a sticker's
                                       # art fills as much of its quad: icon.gdshaderinc pad)
const INNER := 0.78                    # the art's size (its quad's) ...
const PULSE := 0.07                    # ... +- this share of it, breathing ...
const PULSE_HZ := 1.2                  # ... this often

static var _ring_mat: ShaderMaterial

var ring: MeshInstance3D
var art: MeshInstance3D
var _t0 := 0.0


## `art_mat`: the art sticker's material, `mesh` a centred quad (event_icons.gd
## _material / _mesh); `tint` the art's colour.
func setup(art_mat: Material, mesh: Mesh, tint: Color, t0 := 0.0) -> void:
	_t0 = t0
	if _ring_mat == null:
		_ring_mat = ShaderMaterial.new()
		_ring_mat.shader = load("res://do_not.gdshader")
		_ring_mat.render_priority = 12         # over the stickers' 11 (event_icons.gd _material)
	art = _sticker(mesh, art_mat, tint)
	ring = _sticker(mesh, _ring_mat, COLOR)
	ring.scale = Vector3.ONE * SIZE
	ring.set_instance_shader_parameter("ring_width", RING_WIDTH)
	ring.set_instance_shader_parameter("bar_width", BAR_WIDTH)
	pulse(t0)


func _sticker(mesh: Mesh, mat: Material, tint: Color) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.set_instance_shader_parameter("tint", tint)
	add_child(mi)
	return mi


## The art's size at replay time t (starting at its rest size at t0).
func pulse(t: float) -> void:
	art.scale = Vector3.ONE * INNER * (1.0 + PULSE * sin(TAU * PULSE_HZ * (t - _t0)))
