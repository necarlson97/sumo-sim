extends SceneTree
## Every portrait pose side by side, for tuning poses.gd:
##   godot --path godot_viewer -s pose_gallery.gd -- [--replay=/abs/x.json] [--prefix=b_] [--shot=/abs/out.png]
## Uses the first wrestler (or --prefix) of the replay, default the newest one.

const Style = preload("res://style.gd")
const Portrait = preload("res://portrait.gd")
const Poses = preload("res://poses.gd")

const CELL := Vector2i(300, 340)
const COLS := 4

var shot_path := ""
var wait := 1.0


func _initialize() -> void:
	var path := ""
	var prefix := "a_"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--replay="):
			path = arg.substr(9)
		elif arg.begins_with("--prefix="):
			prefix = arg.substr(9)
		elif arg.begins_with("--shot="):
			shot_path = arg.substr(7)
	if path == "":
		path = _newest_replay()
	var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	var entry := {}
	for f in data.get("faces", []):
		if f["prefix"] == prefix:
			entry = f

	root.theme = Style.theme()
	var bg := ColorRect.new()
	bg.color = Style.GRAY_1
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	root.add_child(bg)
	var grid := GridContainer.new()
	grid.columns = COLS
	bg.add_child(grid)
	var names := Poses.names()
	for i in names.size():
		var cell := VBoxContainer.new()
		grid.add_child(cell)
		var p := Portrait.new()
		p.grow = false
		cell.add_child(p)
		p.setup(data, prefix, entry, names[i], i % 2 == 0, CELL)
		var tex := TextureRect.new()
		tex.texture = p.get_texture()
		cell.add_child(tex)
		var l := Style.label(names[i], 14, Style.INK, 800)
		l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		cell.add_child(l)
	root.size = Vector2i(CELL.x * COLS, (CELL.y + 24) * ceili(names.size() / float(COLS)))


func _process(delta: float) -> bool:
	if shot_path == "":
		return false
	wait -= delta
	if wait <= 0.0:
		root.get_texture().get_image().save_png(shot_path)
		return true
	return false


func _newest_replay() -> String:
	var dir_path := ProjectSettings.globalize_path("res://").path_join("../replays").simplify_path()
	var best := ""
	for f in DirAccess.get_files_at(dir_path):
		var full := dir_path.path_join(f)
		if f.ends_with(".json") and (best == "" or FileAccess.get_modified_time(full) > FileAccess.get_modified_time(best)):
			best = full
	return best
