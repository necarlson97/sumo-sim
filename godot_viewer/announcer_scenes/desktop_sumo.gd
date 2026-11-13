extends "res://announcer_stage.gd"
## The bout on the announcer's desk, action-figure sized: the replay plays at
## its own size and the announcer is the giant (announcer_default's scale),
## standing behind the dohyo with the ground under the replay re-skinned as
## the desk top. A far wall closes the studio in.

const DESK := Color("c9a27a")


func _ready() -> void:
	super._ready()
	add_panel(Vector2(400, 160), Transform3D(Basis(), Vector3(0, 30, -60)), Color("d8d2ea"))


func stage_update(_t: float) -> void:
	var host := replay_host()
	var g = host.get("ground") if host else null
	if g is Node3D and not (g as Node3D).has_meta("desk"):
		(g as Node3D).set_meta("desk", true)
		for c in (g as Node3D).get_children():
			if c is MeshInstance3D and (c as MeshInstance3D).mesh is PlaneMesh:
				(c as MeshInstance3D).material_override = Style.toon(DESK, 0.0)
