extends SceneTree
## Headless check of announcer_poses.gd:
##
##   godot --headless --path godot_viewer --script res://announcer_pose_check.gd
##
## Every pose, filled in from "stand", must keep each of the ragdoll's links
## (announcer_rig.gd: the rigid torso, limbs, feet, knee-toe) within
## Rig.TOLERANCE of its rest length; an "upper_only" pose may list only upper
## points (torso above the hips and arms); "stand", "hello" and "point_down"
## must be there; names are snake_case and every pose has tags. It also checks
## the rig's rest lengths against gyoji.gd's own while gyoji.gd still builds
## them. Exits 1 on any failure.

const Rig = preload("res://announcer_rig.gd")


func _init() -> void:
	var fails: Array = []
	var warns: Array = []
	_check_gyoji(fails, warns)
	var src := Rig.read_file()
	if src.is_empty():
		fails.append("announcer_poses.gd has no POSES (or doesn't compile)")
	for need in ["stand", "hello", "point_down"]:
		if not src.has(need):
			fails.append("no \"%s\" pose" % need)
	var stand_src: Dictionary = src.get("stand", {}).get("p", {})
	for k in Rig.NAMES:
		if not stand_src.has(k):
			fails.append("stand doesn't list %s" % k)
	var all := Rig.load_all(src)
	var worst := [0.0, ""]
	var counts := {}
	for n in src:
		var e: Dictionary = src[n]
		if n != (n as String).to_snake_case() or " " in n:
			fails.append("%s: not a snake_case name" % n)
		if Array(e.get("tags", [])).is_empty():
			fails.append("%s: no tags" % n)
		for t in e.get("tags", []):
			counts[t] = counts.get(t, 0) + 1
		for k in e.get("p", {}):
			if not k in Rig.NAMES:
				fails.append("%s: unknown point %s" % [n, k])
			elif e.get("upper_only", false) and not Rig.NAMES.find(k) in Rig.UPPER:
				fails.append("%s: upper_only but lists %s" % [n, k])
		if e.has("look") and not e["look"] is Vector3:
			fails.append("%s: look isn't a Vector3" % n)
		var p: PackedVector3Array = all[n]["p"]
		var w: Array = Rig.worst(p)
		if w[0] > Rig.TOLERANCE:
			fails.append("%s: %s is %.1f%% off its rest length" % [n, w[1], w[0] * 100.0])
		if w[0] > worst[0]:
			worst = [w[0], "%s (%s)" % [n, w[1]]]
		for i in Rig.N:
			if p[i].y < 0.0:
				warns.append("%s: %s below the ground (y = %.3f)" % [n, Rig.NAMES[i], p[i].y])
	for w in warns:
		print("warning: ", w)
	for f in fails:
		printerr("FAIL: ", f)
	print("%d poses (%d normal, %d exotic); worst link %.2f%% off: %s" % [src.size(), counts.get("normal", 0),
		counts.get("exotic", 0), worst[0] * 100.0, worst[1]])
	print("OK" if fails.is_empty() else "%d failures" % fails.size())
	quit(0 if fails.is_empty() else 1)


## The rig's links against gyoji.gd's (built from its start pose), if gyoji.gd
## still has _build_poses / _links; otherwise a warning only.
func _check_gyoji(fails: Array, warns: Array) -> void:
	var script = load("res://gyoji.gd")
	if script == null:
		warns.append("gyoji.gd not loadable; rest lengths not cross-checked")
		return
	var g = script.new()
	if not g.has_method("_build_poses") or not "_links" in g:
		warns.append("gyoji.gd has no _build_poses/_links any more; rest lengths not cross-checked")
		g.free()
		return
	g._build_poses()
	var theirs: Array = g._links
	if theirs.size() != Rig.links().size():
		fails.append("gyoji.gd has %d links, the rig %d" % [theirs.size(), Rig.links().size()])
	for l in theirs:
		var r := Rig.rest(l[0], l[1])
		if l.size() == 4:   # a range (gyoji's knee-toe: the ankle bends)
			if r < float(l[2]) - 1e-4 or r > float(l[3]) + 1e-4:
				fails.append("rest length %s-%s: rig %.4f outside gyoji's %.4f-%.4f" % [Rig.NAMES[l[0]], Rig.NAMES[l[1]], r, l[2], l[3]])
		elif absf(r - float(l[2])) > 1e-4:
			fails.append("rest length %s-%s: gyoji %.4f, rig %.4f" % [Rig.NAMES[l[0]], Rig.NAMES[l[1]], l[2], r])
	g.free()
