extends Node3D
## The ground for the early, flat-floor stages (flat_ground.tscn): the physics
## floor at height 0, drawn like the floor round the dohyo and fading into the
## background, with the dohyo's markings painted where they would be: the two
## starting lines (shikiri-sen) and white dotted lines along the ring of bales
## and the square of bales at the clay top's edge. Only paint: nothing here is
## in the simulation. dohyo.tscn is the raised counterpart; replay_viewer.gd
## picks one.

const DohyoShape = preload("res://dohyo_shape.gd")
const Style = preload("res://style.gd")
const CameraCollide = preload("res://camera_collide.gd")

@onready var _plane: MeshInstance3D = $Plane


## `radius` is the replay's ring (the bales' inner edge).
func setup(radius: float) -> void:
	if not has_node("CameraCollider"):
		CameraCollide.add_collider(self, CameraCollide.floor_shape(0.0))
	_plane.add_to_group("ink_occluders")     # (ink_view.gd: the seams find the ground there)
	var m := _plane.material_override as ShaderMaterial
	m.set_shader_parameter("ring_radius", radius)
	m.set_shader_parameter("bale", DohyoShape.value("bale_radius"))
	m.set_shader_parameter("edge", DohyoShape.value("clay_top_half") - DohyoShape.value("edge_bale_inset"))
	m.set_shader_parameter("fade_to", Style.HORIZON)
