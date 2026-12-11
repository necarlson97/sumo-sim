extends "res://picture_banzuke.gd"
## The picture banzuke changing from one basho's order to the next, live (for
## banzuke_shuffle.gd --picture): every wrestler is built once and their own
## figure moves along shuffle_planner.gd's path (planned on the page from
## their slot before to their slot after), scaled to the rank's size on the
## way and turned toward the other side when they change sides; their name
## and rank are redrawn by the head each frame, the old ones fading into the
## new over the middle of the flight (a side change swaps which side of the
## head the name is on). Flying figures come forward, in front of those that
## stay. No cut-outs: figures and lettering pass over each other on the page.
## The frame's basho and host change by a fade that never thins the parts that
## stay the same: the old frame on top, the new fading in under it, then the
## new on top and the old fading out under it.
##
## Set `before_entries`, `after_entries`, `basho_before` (the basho fought
## before the first; the second is one on) before adding it; then
## set_progress(T) (0..1). The page is `vp`'s texture.

const Planner = preload("res://shuffle_planner.gd")

const LIFT_Z := 20.0           # m a figure comes forward at the top of its flight
const SLOT_TOP := 0.28         # m over the head (at scale 1) a slot starts ...
const SLOT_FOOT := 0.36        # ... and under the feet it ends (the rank)

var before_entries: Array = []
var after_entries: Array = []
var basho_before := 0
var tracks := {}
var people := {}               # id -> {holder, b: slot or null, a: slot or null, built_sign}
var _gyoji_labels: Array = []
var _gyoji_feet: Array = []
var _frames_under: Control     # the frame fading in or out ...
var _frames_over: Control      # ... under this one, at full strength
var _under := []               # [basho, host, alpha]
var _over := []
var _T := 0.0


func _init() -> void:
	embedded = true


func _ready() -> void:
	preset = after_entries
	basho_preset = basho_before + 1
	super()


func _populate(entries: Array, bodies: Dictionary) -> float:
	var lb := _layout(before_entries)
	var la := _layout(after_entries)
	var by := {}
	var ay := {}
	for p in lb["slots"]:
		by[p[0]["id"]] = p
	for p in la["slots"]:
		ay[p[0]["id"]] = p
	var ids: Array = by.keys()
	for id in ay:
		if not by.has(id):
			ids.append(id)
	for id in ids:
		var p: Array = by.get(id, ay.get(id))
		var holder := _add_wrestler(world, p[0], bodies[id], p[1], p[2], p[3])
		people[id] = {"holder": holder, "b": by.get(id), "a": ay.get(id), "built_sign": p[2]}
	return maxf(lb["height"], la["height"])


func _built() -> void:
	_gyoji_labels = labels.filter(func(l): return l[2] == "")
	_gyoji_feet = feet.filter(func(f): return f[2])
	var before := {}
	var after := {}
	for id in people:
		var pp: Dictionary = people[id]
		if pp["b"] != null:
			before[id] = _slot_rect(pp["b"], pp["holder"])
		if pp["a"] != null:
			after[id] = _slot_rect(pp["a"], pp["holder"])
	tracks = Planner.plan(before, after, Rect2(Vector2.ZERO, Vector2(page_size)))
	# the overlay draws names and ranks; the frame goes in two of its own under it
	part = "columns"
	_frames_under = _frame_layer(_draw_under)
	_frames_over = _frame_layer(_draw_over)
	set_progress(0.0)


func _frame_layer(cb: Callable) -> Control:
	var c := Control.new()
	c.size = Vector2(page_size)
	c.material = overlay.material
	c.draw.connect(cb)
	vp.add_child(c)
	vp.move_child(c, overlay.get_index())
	return c


## A slot on the page: its share of the row across, from just over the head
## to under the rank below the feet.
func _slot_rect(p: Array, holder: Node3D) -> Rect2:
	var at: Vector3 = p[1]
	var s := _scale(p[0])
	var half: float = p[3] / 2.0
	var a := cam.unproject_position(Vector3(at.x - half, at.y + (float(holder.get_meta("head_h")) + SLOT_TOP) * s, at.z))
	var b := cam.unproject_position(Vector3(at.x + half, at.y - SLOT_FOOT * s, at.z))
	return Rect2(Vector2(minf(a.x, b.x), minf(a.y, b.y)), (b - a).abs())


## Page px -> world (the orthographic camera's plane).
func _world_at(px: Vector2) -> Vector2:
	var k := _px_per_m()
	return Vector2(cam.position.x + (px.x - page_size.x / 2.0) / k, cam.position.y - (px.y - page_size.y / 2.0) / k)


## Everyone where they are at T (0 the old banzuke, 1 the new).
func set_progress(T: float) -> void:
	_T = T
	var k := _px_per_m()
	var new_labels := []
	var new_feet := []
	for id in people:
		var pp: Dictionary = people[id]
		var tr: Dictionary = tracks[id]
		var holder: Node3D = pp["holder"]
		var s := Planner.progress(tr, T)
		var r := Planner.rect_at(tr, T)
		var b = pp["b"]
		var a = pp["a"]
		var first: Array = b if b != null else a
		var last: Array = a if a != null else b
		# size from the slot's height, feet at its bottom less the rank's room
		var h0 := float(holder.get_meta("head_h")) + SLOT_TOP + SLOT_FOOT
		var sc := r.size.y / k / h0
		var foot := _world_at(Vector2(r.get_center().x, r.end.y))
		var moving: bool = tr["kind"] != "stay"
		var lift := 4.0 * s * (1.0 - s) if moving else 0.0
		var z := lerpf((first[1] as Vector3).z, (last[1] as Vector3).z, s) + LIFT_Z * lift
		var at := Vector3(foot.x, foot.y + SLOT_FOOT * sc, z)
		var sign := lerpf(first[2], last[2], s)
		var turn := deg_to_rad(-(sign - float(pp["built_sign"])) * TURN)
		holder.transform = Transform3D(Basis(Vector3.UP, turn).scaled(Vector3.ONE * sc), at)
		var head: Vector3 = (holder.get_meta("head") as Node3D).global_position
		var slot := r.size.x / k
		# the old label fades into the new over the middle of the flight
		var c := smoothstep(0.3, 0.7, s) if moving else smoothstep(0.4, 0.6, T)
		var old := _label_for(first[0], head, sc, first[2], at, slot, 1.0 - c)
		var new := _label_for(last[0], head, sc, last[2], at, slot, c)
		if old[1] == new[1] and old[2] == new[2] and old[4] == new[4]:
			old[8] = 1.0
			new_labels.append(old)
		else:
			if c < 1.0:
				new_labels.append(old)
			if c > 0.0:
				new_labels.append(new)
		new_feet.append([at, sc, false])
	labels = new_labels + _gyoji_labels
	feet = new_feet + _gyoji_feet
	# the frame: the old on top while the new comes in under it, then swapped
	var f := smoothstep(0.4, 0.6, T)
	var old_f := [basho_before + 1, Data.host(Data.load_stables(), basho_before + 1)]
	var new_f := [basho_before + 2, Data.host(Data.load_stables(), basho_before + 2)]
	if f < 0.5:
		_over = old_f + [1.0]
		_under = new_f + [2.0 * f]
	else:
		_over = new_f + [1.0]
		_under = old_f + [2.0 * (1.0 - f)]
	_frames_under.self_modulate.a = _under[2]
	_frames_under.visible = _under[2] > 0.0
	for c in [overlay, shadows, _frames_under, _frames_over]:
		if c:
			c.queue_redraw()


func _draw_under() -> void:
	_draw_frame(_frames_under, _under)


func _draw_over() -> void:
	_draw_frame(_frames_over, _over)


## The overlay's frame part (rules, heading, arena, gyoji names) into `c`, for
## basho / host `f`.
func _draw_frame(c: Control, f: Array) -> void:
	if f.is_empty():
		return
	var keep := [overlay, part, basho, host]
	overlay = c
	part = "frame"
	basho = f[0]
	host = f[1]
	_draw_overlay()
	overlay = keep[0]
	part = keep[1]
	basho = keep[2]
	host = keep[3]


## The names' spatters only at rest: in flight the names they land on come and go.
func _name_spatters(written: Array) -> void:
	if _T <= 0.0 or _T >= 1.0:
		super(written)
