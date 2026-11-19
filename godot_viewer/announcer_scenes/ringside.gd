extends "res://announcer_stage.gd"
## Ringside: the replay's dohyo with the announcer beside it. Until a replay is
## loaded (or after [unload]) the bare dohyo stands there on its own, so the
## b-roll cameras (cam_stands_*, cam_high_pan, cam_low_dolly, ...) have an
## empty ring to look at; a replay brings its own ground and this one hides.

const DohyoScene = preload("res://dohyo.tscn")

var _empty: Node3D


func _ready() -> void:
	super()
	_empty = DohyoScene.instantiate()
	_empty.name = "EmptyDohyo"
	add_child(_empty)
	_empty.setup(DohyoShape.value("ring_radius"))
	_update_empty()


func update_cams() -> void:
	super()
	_update_empty()


func _update_empty() -> void:
	var host := replay_host() as Node3D
	_empty.visible = host == null or not host.visible


## With no replay on show, the floor is the empty dohyo's foot.
func floor_y() -> float:
	if _empty and _empty.visible:
		return -DohyoShape.value("clay_height")
	return super()
