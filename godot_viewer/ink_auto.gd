extends Node
## Ink outlines in every scene (autoload "InkAuto"): bodies' hulls opened in a view of their
## own (ink_view.gd) rather than drawn as plain inverted hulls.
##
## Ink is switched on (Style.ink_on) before any scene builds a body, wherever there is a
## RenderingDevice (not headless) and the command line hasn't `--ink=0`. Then, each frame,
## every world with inked parts (Style.INK_GROUP) and a camera gets an ink view following
## that camera: the main window's and each SubViewport with a world of its own (stat card
## portraits, the pose library's portrait, the replay grid's cells, the versus figures), the
## view a child of that viewport, unless one draws that world already (replay_viewer.gd makes
## its own, to have its parts' ink dups before skin.gd looks for them). A viewport that
## changes cameras gets a new one. Parts in a world with no camera get their plain hull back.
##
## Flags for any scene: --ink=0, --ink-soft=PX (the lines' blur), --ink-width=K (times the
## hull's 1 cm), --msaa=MAIN[,INK] (samples, 0 2 4 8: the window's 3D and the ink views'), --ink-tone=K (the line's colour toward the part's own), --ink-rim=K (inked
## bodies' pale rim).

const Style = preload("res://style.gd")
const InkView = preload("res://ink_view.gd")

var _own := {}        # World3D -> the ink view this made for it


func _init() -> void:
	var args := OS.get_cmdline_user_args()
	Style.ink_on = RenderingServer.get_rendering_device() != null and not "--ink=0" in args
	for a in args:
		if a.begins_with("--ink-soft="):
			Style.ink_soft = float(a.get_slice("=", 1))
		elif a.begins_with("--ink-width="):
			Style.ink_width = float(a.get_slice("=", 1))
		elif a.begins_with("--ink-tone="):
			Style.ink_tone = float(a.get_slice("=", 1))
		elif a.begins_with("--ink-rim="):
			Style.ink_rim = float(a.get_slice("=", 1))
		elif a.begins_with("--msaa="):            # samples: the window's 3D, then the ink views' (default: the same)
			var m := a.get_slice("=", 1).split(",")
			_msaa_main = _msaa_of(int(m[0]))
			Style.ink_msaa = _msaa_of(int(m[1] if m.size() > 1 else m[0]))


var _msaa_main := -1


static func _msaa_of(samples: int) -> Viewport.MSAA:
	return {0: Viewport.MSAA_DISABLED, 1: Viewport.MSAA_DISABLED, 2: Viewport.MSAA_2X,
		4: Viewport.MSAA_4X}.get(samples, Viewport.MSAA_8X)


func _ready() -> void:
	if _msaa_main >= 0:
		get_tree().root.msaa_3d = _msaa_main     # (project.godot: 8x)
	process_mode = Node.PROCESS_MODE_ALWAYS
	process_priority = -100      # before the scenes' own _process (their --shot waits)


func _process(_delta: float) -> void:
	if not Style.ink_on:
		return
	for w in _own.keys():     # views whose viewport has gone
		if not is_instance_valid(_own[w]):
			_own.erase(w)
	var seen := {}            # World3D -> true: handled this frame
	for n in get_tree().get_nodes_in_group(Style.INK_GROUP):
		var mi := n as MeshInstance3D
		if mi == null or mi.has_meta("inked") or not mi.is_inside_tree():
			continue
		var vp := mi.get_viewport()
		var world := vp.find_world_3d()
		if seen.has(world):
			continue
		seen[world] = true
		var cam := vp.get_camera_3d()
		var view = InkView.view_for(get_tree(), world)
		# the viewport changed cameras under the view this made: follow the new one
		if view != null and view == _own.get(world) and is_instance_valid(cam) and view.main_camera() != cam:
			view.remove_from_group(InkView.GROUP)
			view.queue_free()
			_own.erase(world)
			view = null
		if view != null:
			continue     # (it picks the part up itself)
		if is_instance_valid(cam):
			var iv := InkView.new()
			iv.name = "InkView"
			if vp == get_tree().root:
				add_child(iv)
			else:
				vp.add_child(iv)
			iv.setup(cam)
			_own[world] = iv
		else:
			seen.erase(world)     # (every part of a camera-less world gets its hull back)
			mi.set_meta("inked", true)
			InkView.plain_hull(mi)
