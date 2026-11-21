@tool
extends "res://venues/venue_part.gd"
## A smoky sky for an indoor venue (smoke_sky.gdshader): swirling smoke in
## three flat, close greys behind everything, seen past the walls and through
## the doors. The venue calls sky(environment) and this swaps the flat
## background for it. The greys are the venue's background lightness, stepped
## down by `steps` (OK lightness), nearly unsaturated in the stable's hue. The
## swirl turns on the replay clock (update). `-- --sky=0` keeps the flat
## background.

const SkyShader = preload("res://venues/smoke_sky.gdshader")

@export var swirl_scale := 2.2:
	set(v):
		swirl_scale = v
		changed()
@export var warp := 0.9:
	set(v):
		warp = v
		changed()
@export var octaves := 5:
	set(v):
		octaves = v
		changed()
@export var speed := 0.04:
	set(v):
		speed = v
		changed()
@export var twist := 1.4:
	set(v):
		twist = v
		changed()
@export var spin := 0.01:
	set(v):
		spin = v
		changed()
@export var layer_mix := 0.35:
	set(v):
		layer_mix = v
		changed()
@export var split := Vector2(0.42, 0.66):
	set(v):
		split = v
		changed()
@export var steps := Vector3(0.0, 0.03, 0.06):     # OK lightness below the background: light, mid, dark
	set(v):
		steps = v
		changed()
@export var saturation := 0.04:
	set(v):
		saturation = v
		changed()
@export var fade := Vector2(0.0, 0.15):     # sin of the elevations it fades into the fog colour over (floor .. smoke)
	set(v):
		fade = v
		changed()
@export var seed := 0:
	set(v):
		seed = v
		changed()
@export var fog_affect := 0.15              # how much the venue's fog covers the sky

var _mat: ShaderMaterial
var _driven := false


func _make(v: Node) -> void:
	var m := ShaderMaterial.new()
	m.shader = SkyShader
	var base: Color = v.tone(v.background) if v else Color(0.9, 0.9, 0.9)
	var h := base.ok_hsl_h
	var l := base.ok_hsl_l
	m.set_shader_parameter("light", Color.from_ok_hsl(h, saturation, l - steps.x))
	m.set_shader_parameter("mid", Color.from_ok_hsl(h, saturation, l - steps.y))
	m.set_shader_parameter("dark", Color.from_ok_hsl(h, saturation, l - steps.z))
	for k in ["swirl_scale", "warp", "octaves", "speed", "twist", "spin", "layer_mix", "split", "fade"]:
		m.set_shader_parameter(k, get(k))
	m.set_shader_parameter("horizon", v.tone(v.fog_role) if v else base)
	m.set_shader_parameter("seed", float(seed) * 3.17)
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
