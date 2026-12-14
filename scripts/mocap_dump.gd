extends SceneTree
## Bone positions from Mixamo FBX clips (assets/mocap/), for sumo/run_starts.py: per
## clip one JSON of 30 fps frames, each the BONES' positions in the clip's own units and axes
## (Mixamo: y up, z forward; root motion kept when the clip has it). Read with Godot's runtime
## FBXDocument, so nothing is imported into the project. The tracks are sampled and chained by
## hand: outside a running tree neither the AnimationPlayer nor the Skeleton3D updates.
##
##   godot --headless --path godot_viewer -s F:/godot/sumo-sim/scripts/mocap_dump.gd -- --out=F:/godot/sumo-sim/runs/mocap F:/.../assets/mocap/running.fbx ...
##
## `--all` dumps every bone by its own name (for scripts/mocap_clip.py, which finds the ones it
## needs whatever the exporter called them).

const BONES := ["Hips", "Spine", "Head", "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
	"RightUpLeg", "RightLeg", "RightFoot", "RightToeBase", "LeftHand", "RightHand", "LeftShoulder", "RightShoulder",
	"Spine1", "Spine2", "Neck", "LeftArm", "LeftForeArm", "RightArm", "RightForeArm"]


var all_bones := false


func _initialize() -> void:
	var out := ""
	var files: Array = []
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--out="):
			out = a.substr(6)
		elif a == "--all":
			all_bones = true
		else:
			files.append(a)
	DirAccess.make_dir_recursive_absolute(out)
	for f in files:
		_dump(f, out)
	quit()


func _find(n: Node, cls: String) -> Node:
	if n.is_class(cls):
		return n
	for c in n.get_children():
		var r := _find(c, cls)
		if r:
			return r
	return null


func _dump(path: String, out: String) -> void:
	var doc := FBXDocument.new()
	var st := FBXState.new()
	var err := doc.append_from_file(path, st)
	if err != OK:
		print("fail ", path, " ", err)
		return
	var scene: Node = doc.generate_scene(st)
	root.add_child(scene)
	var ap: AnimationPlayer = _find(scene, "AnimationPlayer")
	var sk: Skeleton3D = _find(scene, "Skeleton3D")
	if ap == null or sk == null:
		print("no player/skeleton in ", path)
		return
	var idx := {}
	if all_bones:
		for i in sk.get_bone_count():
			idx[sk.get_bone_name(i)] = i
	for b in ([] if all_bones else BONES):
		for i in sk.get_bone_count():
			var nm := sk.get_bone_name(i)
			if nm.ends_with(b) and (nm.length() == b.length() or nm[nm.length() - b.length() - 1] in [":", "_"]):
				idx[b] = i
	var skx := Transform3D()
	var nn: Node = sk
	while nn != null and nn != root:
		if nn is Node3D:
			skx = (nn as Node3D).transform * skx
		nn = nn.get_parent()
	var names := ap.get_animation_list()
	var res := {"file": path.get_file(), "anims": {}}
	for an in names:
		var anim := ap.get_animation(an)
		# tracks -> bones (sampled by hand: the player doesn't process outside a running tree)
		var tracks := []
		for ti in anim.get_track_count():
			var tp := str(anim.track_get_path(ti))
			var bn := tp.get_slice(":", tp.get_slice_count(":") - 1)
			var bi := sk.find_bone(bn)
			if bi >= 0:
				tracks.append([ti, bi, anim.track_get_type(ti)])
		var frames := []
		var n := int(round(anim.length * 30.0)) + 1
		for k in n:
			var t := minf(k / 30.0, anim.length)
			for tr in tracks:
				match tr[2]:
					Animation.TYPE_POSITION_3D:
						sk.set_bone_pose_position(tr[1], anim.position_track_interpolate(tr[0], t))
					Animation.TYPE_ROTATION_3D:
						sk.set_bone_pose_rotation(tr[1], anim.rotation_track_interpolate(tr[0], t))
					Animation.TYPE_SCALE_3D:
						sk.set_bone_pose_scale(tr[1], anim.scale_track_interpolate(tr[0], t))
			var glob := {}
			var row := {}
			for b in idx:
				var p: Vector3 = (skx * _global(sk, idx[b], glob)).origin
				row[b] = [p.x, p.y, p.z]
			frames.append(row)
		res["anims"][an] = {"length": anim.length, "frames": frames}
		print(path.get_file(), " anim '", an, "' length ", anim.length, " bones ", idx.size(), "/", BONES.size(), " tracks ", tracks.size())
	var fh := FileAccess.open(out.path_join(path.get_file().get_basename() + ".json"), FileAccess.WRITE)
	fh.store_string(JSON.stringify(res))
	scene.queue_free()


## a bone's pose in skeleton space, chained from its local poses (cached per frame in `glob`)
func _global(sk: Skeleton3D, i: int, glob: Dictionary) -> Transform3D:
	if glob.has(i):
		return glob[i]
	var local := sk.get_bone_pose(i)
	var par := sk.get_bone_parent(i)
	var g := local if par < 0 else _global(sk, par, glob) * local
	glob[i] = g
	return g
