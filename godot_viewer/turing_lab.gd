extends Control
## Turing lab: an animated reaction-diffusion (activator-inhibitor) labyrinth,
## for trying the look. The sim and its drawing are turing_field.gd (a ring of
## HDR SubViewports each running one step of turing_step.gdshader on the one
## before it, turing_show.gdshader drawing the last as ink on paper with a crisp
## edge); this scene is its controls.
##
##   -- [--cell=PX] [--steps=N] [--scale=K] [--ink=HEX] [--paper=HEX]
##      [--set=key=value;...] [--shot=F:\abs\out.png [--at=S]]
##
## --cell: screen pixels per sim texel (3); --steps: steps per frame (4);
## --scale: pattern size (1); --set: turing_step uniforms (rate, drift, stretch,
## drift_speed, bias, r_act, r_inh). Keys: space pause, R reseed, [ ] pattern
## size, - = drift speed, left drag seeds noise, right drag erases.

const TuringField = preload("res://turing_field.gd")

var shot := ""
var at := 6.0

var field: TuringField
var _clock := 0.0


func _ready() -> void:
	field = TuringField.new()
	for arg in OS.get_cmdline_user_args():
		var kv := arg.trim_prefix("--").split("=", true, 1)
		var v: String = kv[1] if kv.size() > 1 else ""
		match kv[0]:
			"cell": field.cell = maxf(1.0, v.to_float())
			"steps": field.steps = maxi(2, v.to_int())
			"scale": field.scale_k = v.to_float()
			"ink": field.ink = Color(v)
			"paper": field.paper = Color(v)
			"shot": shot = v
			"at": at = v.to_float()
			"set":
				for pair in v.split(";", false):
					var p := pair.split("=")
					if p.size() == 2:
						field.overrides[p[0].strip_edges()] = p[1].to_float()
	add_child(field)


func _process(delta: float) -> void:
	_clock += delta
	if shot != "" and _clock >= at:
		get_viewport().get_texture().get_image().save_png(shot)
		print("saved ", shot)
		get_tree().quit()


func _input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_SPACE: field.paused = not field.paused
			KEY_R: field.reseed()
			KEY_BRACKETLEFT:
				field.scale_k = maxf(0.4, field.scale_k / 1.15)
				field.apply_scale()
			KEY_BRACKETRIGHT:
				field.scale_k = minf(4.0, field.scale_k * 1.15)
				field.apply_scale()
			KEY_MINUS, KEY_EQUAL:
				var ds: float = field.overrides.get("drift_speed", 0.04)
				ds = ds / 1.5 if event.keycode == KEY_MINUS else ds * 1.5
				field.set_uniform("drift_speed", ds)
				print("drift_speed ", ds)
	var held := Input.get_mouse_button_mask()
	if event is InputEventMouse and held & (MOUSE_BUTTON_MASK_LEFT | MOUSE_BUTTON_MASK_RIGHT):
		var win := get_viewport_rect().size
		var p: Vector2 = event.position / win
		field.brush = Vector3(p.x, p.y, 0.035)
		field.brush_sign = 1.0 if held & MOUSE_BUTTON_MASK_LEFT else -1.0
	elif event is InputEventMouseButton and not event.pressed:
		field.brush = Vector3(-1, -1, -1)
