extends "res://replay_grid.gd"
## The mocap lab: the footstep generator's targets (sumo/gait.py, with its run guide from the
## Mixamo clips, data/run_guide.json) played kinematically on the eval bodies side by side, no
## physics ("zero-g": the hips carried at the asked speed, the joints set to the IK's answer, the
## lower sole on the floor), from scripts/mocap_lab.py. A planted foot that slides means the
## stride doesn't match the speed; a jerk in a transition is one a policy's targets would have.
##
##   godot --path godot_viewer res://mocap_lab.tscn -- [--program=ramp|clips|walk] [--rerecord]
##
## ramp: walk, then the sprint 0 -> 1 (walk -> jog -> run), hold, back down, stop. clips: each
## clip's own speed in turn (the guide unstretched). walk: the walk alone. Everything else is the
## replay grid's (replay_grid.gd: space, arrows, [ ], F follow, click a cell to solo it, --shot).
## Records runs/mocap_lab/<program>/ with the repo's .venv if it is empty (or with --rerecord).

var program := "ramp"


func _default_dir() -> String:
	var rerecord := false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--program="):
			program = arg.substr(10)
		elif arg == "--rerecord":
			rerecord = true
	var root := ProjectSettings.globalize_path("res://").get_base_dir().get_base_dir()
	var dir := root.path_join("runs/mocap_lab").path_join(program)
	var have := DirAccess.open(dir) != null and Array(DirAccess.get_files_at(dir)).any(func(f): return f.ends_with(".json"))
	if rerecord or not have:
		var py := root.path_join(".venv/Scripts/python.exe")
		if not FileAccess.file_exists(py):
			py = root.path_join(".venv/bin/python")
		var out: Array = []
		print("mocap lab: recording %s (scripts/mocap_lab.py) ..." % program)
		OS.execute(py, PackedStringArray([root.path_join("scripts/mocap_lab.py"), "--program", program]), out, true)
		for line in out:
			print(line)
	return dir
