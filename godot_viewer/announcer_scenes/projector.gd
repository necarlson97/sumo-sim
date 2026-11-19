extends "res://announcer_stage.gd"
## The announcer at a standing desk in a little studio, a projector screen
## behind them showing the replay: the replay stage lives in its own world in
## the Screen SubViewport, filmed by ScreenCam, which follows the wrestlers.
## Looking at the bout (or wrestlers, gyoji) looks at the screen instead.
## A show ([load: world_map]) plays in the Show SubViewport, its own world
## with its own camera, and takes the screen while it's loaded.
## A video file could play on the same screen later (a VideoStreamPlayer
## drawing into Screen).

const SCREEN_SIZE := Vector2(3.2, 1.8)
const SCREEN_CAM := Vector3(0.0, 2.1, 6.0)    # from the wrestlers: offset of ScreenCam
const DESK_TOP := 1.05

@onready var _vp: SubViewport = $Screen
@onready var _screen_cam: Camera3D = $Screen/ScreenCam
var _pic_mat: StandardMaterial3D


func _ready() -> void:
	super._ready()
	var floor_c := Color("d9c6a5")
	var wall_c := Color("f3e7c9")
	add_panel(Vector2(30, 30), Transform3D(Basis(Vector3.RIGHT, -PI / 2), Vector3.ZERO), floor_c)
	add_panel(Vector2(30, 10), Transform3D(Basis(), Vector3(0, 5, -3)), wall_c)
	# the screen: a frame, the picture just in front of it
	var s: Node3D = $look_screen
	add_box(Vector3(SCREEN_SIZE.x + 0.16, SCREEN_SIZE.y + 0.16, 0.06), s.position - Vector3(0, 0, 0.04), Style.INK)
	var pic := MeshInstance3D.new()
	var q := QuadMesh.new()
	q.size = SCREEN_SIZE
	pic.mesh = q
	pic.position = s.position
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_texture = _vp.get_texture()
	pic.material_override = m
	_pic_mat = m
	add_child(pic)
	# stand legs under the screen
	for x in [-1.2, 1.2]:
		add_box(Vector3(0.05, s.position.y - SCREEN_SIZE.y / 2, 0.05),
			Vector3(s.position.x + x, (s.position.y - SCREEN_SIZE.y / 2) / 2, s.position.z - 0.1), Style.INK)
	# the standing desk, in front of the announcer's spot
	var a: Node3D = $announcer_default
	var fwd := a.global_transform.basis.z.normalized()
	var top := add_box(Vector3(1.0, 0.05, 0.5), a.position + fwd * 0.5 + Vector3(0, DESK_TOP - 0.025, 0), Color("c9a27a"))
	top.basis = a.basis.orthonormalized()
	var post := add_box(Vector3(0.12, DESK_TOP - 0.05, 0.12), a.position + fwd * 0.5 + Vector3(0, (DESK_TOP - 0.05) / 2, 0), Style.INK)
	post.basis = a.basis.orthonormalized()
	var foot := add_box(Vector3(0.6, 0.04, 0.4), a.position + fwd * 0.5 + Vector3(0, 0.02, 0), Style.INK)
	foot.basis = a.basis.orthonormalized()


func show_attached(s: Node) -> void:
	super.show_attached(s)
	_pic_mat.albedo_texture = ($Show as SubViewport).get_texture()


func show_detached() -> void:
	super.show_detached()
	_pic_mat.albedo_texture = _vp.get_texture()


func look_point(name: String, cam: Camera3D):
	if name in ["bout", "wrestlers", "ring", "gyoji", "screen"]:
		return $look_screen.global_position
	return super.look_point(name, cam)


func stage_update(_t: float) -> void:
	var host := replay_host()
	if host == null or (host.get("frames") as Array).is_empty():
		return
	var p: Vector3 = host.follow_point()
	var tgt := Vector3(p.x, 0.6, p.z)
	_screen_cam.position = tgt + SCREEN_CAM
	_screen_cam.look_at(tgt, Vector3.UP)
