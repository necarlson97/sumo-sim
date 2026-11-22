extends RefCounted
## Names -> where they are on screen, for the announcer's `[arrow: TARGET, SIDE]`
## (pointer_arrow.gd). No tagging: a name is a node's own name, so anything
## named in code is reachable.
##
##   a_head, b_forearm_r, a_pelvis   a replay body (replay_viewer.gd names them from
##                                   the replay's "bodies")
##   a_hand_r, a_mawashi, a_foot_l   a replay geom (the meshes carry the geoms' names)
##   a_elbow_r, a_knee_l, ...        a joint: the body's origin it moves (JOINTS), or
##                                   for a wrist, the forearm's far end
##   a, wrestler_a, b, wrestler_b    the whole wrestler; bout / wrestlers: both
##   ring, dohyo                     the ring's edge (registered by the director)
##   gyoji, gyoji/head               any node, by name, anywhere under the root
##   subtitle, popup, card_a/name    UI controls the same way
##
## Matching ignores case and reads "-" and " " as "_". "x/y" is a node y with
## an ancestor x (a parent, or further up), for when a name is shared: the
## first visible match, shallowest first, wins. Painted pieces (draw_* calls)
## have no node and can't be found.
##
## Every answer is a screen rectangle in the root viewport's 2D coordinates
## (what a CanvasLayer at the default transform draws in): a Control's rect,
## a 3D node's visible meshes' boxes projected through its viewport's camera,
## a joint's small circle. A node in a SubViewport is mapped to the screen by
## `viewport_map` (a Callable(SubViewport) -> Transform2D or null: not shown
## one to one, unreachable).

const JOINT_R := 0.07                  # m: a joint's circle
const SEARCH_EVERY := 15               # frames between searches for a name not found
const MAX_VISUALS := 600               # meshes looked at per 3D node (a whole venue is too many)

## joint -> the body whose origin it is (sumo/body.py: each body's frame sits on
## the joint it turns on). "wrist" is the forearm capsule's far end instead.
const JOINTS := {
	"neck": "head",
	"waist": "abdomen", "lumbar": "abdomen",
	"spine": "chest", "thoracic": "chest",
	"shoulder_l": "upper_arm_l", "shoulder_r": "upper_arm_r",
	"elbow_l": "forearm_l", "elbow_r": "forearm_r",
	"hip_l": "thigh_l", "hip_r": "thigh_r",
	"knee_l": "shin_l", "knee_r": "shin_r",
	"ankle_l": "foot_l", "ankle_r": "foot_r",
	"wrist_l": "forearm_l", "wrist_r": "forearm_r",
}

var root: Node
var viewport_map := Callable()         # SubViewport -> Transform2D or null
var specials := {}                     # name -> Callable() returning {points: world Vector3s, node: in whose viewport}, or {}
var skip: Array = []                   # subtrees never searched (the arrow's own layer)

var _cache := {}                       # name -> WeakRef of the node found
var _misses := {}                      # name -> frame it was last searched for in vain


static func norm(s: String) -> String:
	return s.strip_edges().to_lower().replace("-", "_").replace(" ", "_")


## The screen rect of `name` now, or null: not found, hidden, or behind the camera.
func rect_of(name: String):
	var n := norm(name)
	if n == "" or n == "off" or n == "none":
		return null
	if specials.has(n):
		var sp: Dictionary = specials[n].call()
		if sp.is_empty() or not is_instance_valid(sp.get("node")):
			return null
		var vp: Viewport = (sp["node"] as Node).get_viewport()
		return _points_rect(sp["points"], vp.get_camera_3d(), vp)
	var whole := _wrestler_prefix(n)
	if whole != "":
		return _wrestler_rect(whole)
	if n in ["bout", "wrestlers", "both"]:
		return _merge(_wrestler_rect("a"), _wrestler_rect("b"))
	var node := find(n)
	if node:
		return _node_rect(node)
	var j := _joint(n)
	if not j.is_empty():
		return j["rect"]
	return null


## Is `name` something this can point at (now or once it shows)?
func known(name: String) -> bool:
	var n := norm(name)
	return specials.has(n) or _wrestler_prefix(n) != "" or n in ["bout", "wrestlers", "both"] \
		or find(n) != null or not _joint(n).is_empty()


## The node called `name` (normalised; "x/y" paths), or null.
func find(n: String) -> Node:
	if _cache.has(n):
		var hit = _cache[n].get_ref()
		if hit and (hit as Node).is_inside_tree() and _visible(hit):
			return hit
		_cache.erase(n)
	var frame := Engine.get_process_frames()
	if _misses.has(n) and frame - int(_misses[n]) < SEARCH_EVERY:
		return null
	var path := n.split("/", false)
	if path.is_empty():
		return null
	var found: Node = null
	var hidden: Node = null
	# breadth first: the shallowest match is the one meant (a body before its
	# same-named mesh)
	var queue: Array = [root]
	var i := 0
	while i < queue.size():
		var node: Node = queue[i]
		i += 1
		for c in node.get_children(true):
			if c in skip:
				continue
			queue.append(c)
			if norm(str(c.name)) == path[path.size() - 1] and _ancestors_match(c, path):
				if _visible(c):
					found = c
					break
				elif hidden == null:
					hidden = c
		if found:
			break
	if found == null:
		found = hidden
	if found:
		_cache[n] = weakref(found)
		_misses.erase(n)
	else:
		_misses[n] = frame
	return found


func _ancestors_match(node: Node, path: PackedStringArray) -> bool:
	var k := path.size() - 2
	var a := node.get_parent()
	while k >= 0 and a and a != root:
		if norm(str(a.name)) == path[k]:
			k -= 1
		a = a.get_parent()
	return k < 0


static func _visible(n: Node) -> bool:
	if n is CanvasItem:
		return (n as CanvasItem).is_visible_in_tree()
	if n is Node3D:
		return (n as Node3D).is_visible_in_tree()
	return true


## "a" / "wrestler_a" -> "a", else "".
static func _wrestler_prefix(n: String) -> String:
	if n.length() == 1 and n >= "a" and n <= "z":
		return n
	if n.begins_with("wrestler_") and n.length() == 10:
		return n.substr(9)
	return ""


func _wrestler_rect(pre: String):
	var pelvis := find(pre + "_pelvis")
	if pelvis == null or not pelvis is Node3D:
		return null
	var out = null
	for c in pelvis.get_parent().get_children():
		if c is Node3D and str(c.name).begins_with(pre + "_"):
			out = _merge(out, _node_rect(c))
	return out


## "a_elbow_r" -> {"rect": Rect2 or null}, or {} when it isn't a joint name.
func _joint(n: String) -> Dictionary:
	var us := n.find("_")
	if us < 0:
		return {}
	var pre := n.substr(0, us + 1)
	var jn := n.substr(us + 1)
	if not JOINTS.has(jn):
		return {}
	var body := find(pre + str(JOINTS[jn])) as Node3D
	if body == null:
		return {}
	var at := body.global_position
	if jn.begins_with("wrist"):
		# the forearm capsule runs from the elbow (the body's origin) to the wrist:
		# its centre is halfway
		var cap := body.find_child(pre + str(JOINTS[jn]), true, false) as Node3D
		if cap:
			at = body.to_global(body.to_local(cap.global_position) * 2.0)
	return {"rect": _points_rect([at], body.get_viewport().get_camera_3d(), body.get_viewport(), JOINT_R)}


func _node_rect(node: Node):
	if not _visible(node):
		return null
	var vp := node.get_viewport()
	if node is Control:
		var c := node as Control
		return _to_screen(c.get_global_transform_with_canvas() * Rect2(Vector2.ZERO, c.size), vp)
	if node is Node2D:
		var p := (node as Node2D).get_global_transform_with_canvas().origin
		return _to_screen(Rect2(p, Vector2.ZERO), vp)
	if node is Node3D:
		var pts: Array = []
		var stack: Array = [node]
		var seen := 0
		while not stack.is_empty() and seen < MAX_VISUALS:
			var n: Node = stack.pop_back()
			if n is VisualInstance3D and (n as VisualInstance3D).is_visible_in_tree():
				seen += 1
				var vi := n as VisualInstance3D
				var box := vi.get_aabb()
				if box.size.length_squared() > 0.0:
					var xf := vi.global_transform
					for k in 8:
						pts.append(xf * box.get_endpoint(k))
			if n is Node3D and not (n as Node3D).visible:
				continue
			for c in n.get_children():
				stack.append(c)
		if pts.is_empty():
			pts.append((node as Node3D).global_position)
			return _points_rect(pts, vp.get_camera_3d(), vp, JOINT_R)
		return _points_rect(pts, vp.get_camera_3d(), vp)
	return null


## World points through `cam` as one screen rect (each point grown by `radius` m).
func _points_rect(pts: Array, cam: Camera3D, vp: Viewport, radius := 0.0):
	if cam == null or pts.is_empty():
		return null
	if vp == null:
		vp = cam.get_viewport()
	var out = null
	for p in pts:
		var w: Vector3 = p
		if cam.is_position_behind(w):
			continue
		var s := cam.unproject_position(w)
		var r := 0.0
		if radius > 0.0:
			r = s.distance_to(cam.unproject_position(w + cam.global_transform.basis.x * radius))
		var pr := Rect2(s - Vector2(r, r), Vector2(r, r) * 2.0)
		out = pr if out == null else (out as Rect2).merge(pr)
	if out == null:
		return null
	return _to_screen(out, vp)


## A rect in viewport `vp`'s 2D space onto the root's, or null if it isn't shown.
func _to_screen(r: Rect2, vp: Viewport):
	if vp == root.get_viewport():
		return r
	if vp is SubViewport and viewport_map.is_valid():
		var m = viewport_map.call(vp)
		if m is Transform2D:
			return (m as Transform2D) * r
	return null


static func _merge(a, b):
	if a == null:
		return b
	if b == null:
		return a
	return (a as Rect2).merge(b)
