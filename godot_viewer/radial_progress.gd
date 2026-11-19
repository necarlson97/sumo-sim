extends MeshInstance3D
## A radial progress bar in 3D: a camera-facing 270-degree gauge ring open at
## the bottom (radial_progress.gdshader), paper white when empty, `tint` growing
## along it with `value` (0..1) from the LEFT end, the RIGHT end, or out both ways
## from the top (MIDDLE). Size it with `scale` (1 = a 1 m quad; the ring's outer
## edge is 0.46 of that from the centre), turn it on screen with `spin`, fade it
## with `fade`. Drawn over everything, like the event icons.
##
##   var bar := RadialProgress.new()
##   add_child(bar)
##   bar.tint = Color.CORAL; bar.grow = RadialProgress.MIDDLE; bar.value = 0.7

enum { LEFT, RIGHT, MIDDLE }

static var _shared_mesh: QuadMesh
static var _shared_material: ShaderMaterial

@export var value := 0.0:
	set(v):
		value = v
		set_instance_shader_parameter("value", v)
@export var tint := Color.WHITE:
	set(v):
		tint = v
		set_instance_shader_parameter("tint", v)
@export_enum("Left", "Right", "Middle") var grow: int = MIDDLE:
	set(v):
		grow = v
		set_instance_shader_parameter("grow", float(v))
@export var spin := 0.0:
	set(v):
		spin = v
		set_instance_shader_parameter("spin", v)
@export var fade := 1.0:
	set(v):
		fade = v
		set_instance_shader_parameter("fade", v)


func _init() -> void:
	if _shared_mesh == null:
		_shared_mesh = QuadMesh.new()
		_shared_mesh.size = Vector2.ONE
		_shared_material = ShaderMaterial.new()
		_shared_material.shader = load("res://radial_progress.gdshader")
		_shared_material.render_priority = 10       # with the moment icons (event_icons.gd)
	mesh = _shared_mesh
	material_override = _shared_material
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	set_instance_shader_parameter("grow", float(grow))
