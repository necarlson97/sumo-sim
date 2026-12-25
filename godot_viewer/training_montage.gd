extends Node3D
## The training montage: any policy from the ladder's history asked to do any rung's
## task (docs/training_montage.md). "This is the wrestler just after it learned to
## stand, asked to do the run rung's lunge."
##
## Along the bottom, a round-cornered box per ladder rung.
## - Bottom tick: the TASK. It sits under a box at one of the rung's episode types and
##   runs down into the border round the whole screen (what is being asked).
## - Top tick: the POLICY, joined by a curve to the bottom of the wrestler's card. It
##   sits in the gap before a box (the policy before it ever saw that rung), on the
##   box's middle (halfway through it) or in the gap after (as it passed); born before
##   the first box; an event (humanized, new body) inside its rung's box at its "at". A gap holding one policy under both names has one tick.
## The marks are coloured by outcome: under the boxes, how the chosen policy does at
## every task; over them, how every policy does at the chosen task. A "?" over the
## head: the task moves an input this policy never saw move (it can't hear the ask).
## Each task has situations (chips under its tab): typical, and the hardest draws the
## screening found (hardest shove, steepest tip, fastest ask...), the same seed for
## every policy; the marks follow the chosen one.
##
## Episodes come from scripts/montage.py (runs/montage/<wrestler>/index.json, re-read
## every few seconds, so a batch being recorded fills in as it goes).
##
##   godot --path godot_viewer res://training_montage.tscn -- [--wrestler=median]
##       [--tick=before_run] [--task=run:lunge] [--situation=N] [--shot=/abs/out.png [--at=S]]
##       [--cards=none]
##
## Keys: ← → task · Q E (or , .) policy · ↑ ↓ (or W S) situation · Space pause · R restart ·
## [ ] speed · C card · drag orbit · wheel zoom · click a mark or a chip to move there.

const Style = preload("res://style.gd")
const StatCard = preload("res://stat_card.gd")
const EventIcons = preload("res://event_icons.gd")
const ReplayScene = preload("res://main.tscn")

const LOOP_PAUSE := 2.0        # s held past the end before looping
const INSET := 12.0            # text and the card's distance from the screen's edge
const BORDER_W := 5.0
const MARGIN_X := 36.0
const BAND_H := 64.0           # the rungs' band along the bottom edge
const MIN_TYPES := 4           # a rung's section is as wide as its episode types, at least this many
const SIDE := 9.0              # a boundary's two policies (passed left, before right) this far apart
const TICK := 16.0             # the connector's straight start, up from the mark
const LINK_W := 4.0            # the connector's width along its middle
const FLARE_LABEL := 18.0      # how much wider it gets where it meets the label
const FLARE_MARK := 7.0        # ... and the mark's ring
const FLARE_LEN := 26.0        # px over which each flare eases in
const CARD_TOP := 70.0
const CARD_H := 330.0
const POLICY_COLOR := Color("5b7fd6")    # the top tick, its curve and the card's label
const TASK_COLOR := Color("e2694c")      # the bottom tick and the border
const PASS_COLOR := Color("4fae84")
const FAIL_COLOR := Color("e2694c")
const EMPTY_COLOR := Color(0.62, 0.62, 0.70)

var wrestler := "median"
var data_dir := ""
var index := {}
var index_mtime := 0
var reload_t := 0.0
var rungs: Array = []            # [{stage, types}]
var ticks: Array = []            # index ticks
var by_key := {}                 # tick key -> tick
var slots: Array = []            # policy slots: {keys, gap|box, side, label}
var tasks: Array = []            # [stage, type]
var slot_i := 0
var task_i := 0
var want_tick := ""
var want_task := ""
var want_sit := 0
var sit_i := {}                  # task index -> its chosen situation (index into its list)
var chip_rects: Array = []       # the situation chips drawn, for clicks
var shot := {}
var show_card := true

var viewer: Node3D
var card: Control
var cell := {}                   # the shown cell's index entry ({} = not recorded)
var prefix := ""                 # wrestler A's body prefix in the replay
var q_icon: MeshInstance3D       # the "?" over A's head (event_icons.gd's look, question.png)
var mouse := Vector2(-1, -1)
var policy_rect := Rect2()       # the policy's label (hover: which body it ran on)
var t := 0.0
var speed := 1.0
var paused := false
var status := ""

var cam: Camera3D
var cam_yaw := 0.9
var cam_pitch := -0.22
var cam_dist := 5.2
var cam_target := Vector3(0, 0.8, 0)
var dragging := false
var ui: CanvasLayer
var overlay: Control
var card_root: Control
var font: Font
var font_bold: Font


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	font = Style.font(600)
	font_bold = Style.font(800)
	for arg in OS.get_cmdline_user_args():
		var v := arg.get_slice("=", 1) if "=" in arg else ""
		if arg.begins_with("--wrestler="):
			wrestler = v
		elif arg.begins_with("--data="):
			data_dir = v
		elif arg.begins_with("--tick="):
			want_tick = v
		elif arg.begins_with("--task="):
			want_task = v
		elif arg.begins_with("--situation="):
			want_sit = int(v)
		elif arg.begins_with("--shot="):
			shot["path"] = v
		elif arg.begins_with("--at="):
			shot["at"] = float(v)
		elif arg.begins_with("--cards="):
			show_card = v != "none"
		elif arg.begins_with("--yaw="):
			cam_yaw = float(v)
		elif arg.begins_with("--pitch="):
			cam_pitch = float(v)
		elif arg.begins_with("--dist="):
			cam_dist = float(v)
	if data_dir == "":
		data_dir = _repo().path_join("runs/montage").path_join(wrestler)
	cam = Camera3D.new()
	cam.fov = 40.0
	add_child(cam)
	ui = CanvasLayer.new()
	add_child(ui)
	card_root = Control.new()
	card_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	card_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui.add_child(card_root)
	overlay = Control.new()
	overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	overlay.draw.connect(_draw_overlay)
	ui.add_child(overlay)
	_load_index(true)


func _repo() -> String:
	return ProjectSettings.globalize_path("res://").path_join("..").simplify_path()


# ------------------------------------------------------------------ the index

func _load_index(first := false) -> void:
	var p := data_dir.path_join("index.json")
	if not FileAccess.file_exists(p):
		status = "no montage yet: run  .venv\\Scripts\\python.exe scripts\\montage.py --record"
		return
	var mt := FileAccess.get_modified_time(p)
	if mt == index_mtime:
		return
	var d = JSON.parse_string(FileAccess.get_file_as_string(p))
	if not (d is Dictionary) or d.get("type", "") != "training_montage":
		return                     # (mid-write: next time)
	index_mtime = mt
	var keep_tick: Array = slots[slot_i]["keys"] if not slots.is_empty() else []
	var keep_task: Array = tasks[task_i] if not tasks.is_empty() else []
	index = d
	rungs = d["rungs"]
	ticks = d["ticks"]
	by_key.clear()
	for tk in ticks:
		by_key[tk["key"]] = tk
	_build_slots()
	tasks.clear()
	for r in rungs:
		for ty in r["types"]:
			tasks.append([r["stage"], ty])
	status = ""
	if first:
		slot_i = 0
		task_i = 0
		for i in slots.size():
			if want_tick in slots[i]["keys"]:
				slot_i = i
		for i in tasks.size():
			var s: String = tasks[i][0]
			if want_task == s or want_task == "%s:%s" % [s, tasks[i][1]]:
				task_i = i
				if want_task == "%s:%s" % [s, tasks[i][1]]:
					break
		sit_i[task_i] = want_sit
		_show()
	else:
		for i in slots.size():
			if not keep_tick.is_empty() and keep_tick[0] in slots[i]["keys"]:
				slot_i = i
		for i in tasks.size():
			if tasks[i] == keep_task:
				task_i = i
		if cell.is_empty() and not _cell_of(slot_i, task_i).is_empty():
			_show()                # it has just been recorded


func _rung_index(stage) -> int:
	for i in rungs.size():
		if rungs[i]["stage"] == stage:
			return i
	return -1


## One mark per distinct policy place: born in gap 0, before_S on gap i's right half,
## passed_S on gap i+1's left half (one mark when both are the same policy), mid_S on
## box i's middle.
func _build_slots() -> void:
	slots.clear()
	var gaps := {}                  # gap index -> [[key, side]]
	for tk in ticks:
		var k: String = tk["key"]
		var i := _rung_index(tk["stage"])
		match str(tk["kind"]):
			"born":
				slots.append({"keys": [k], "gap": 0, "side": 0.0})
			"mid":
				if i >= 0:
					slots.append({"keys": [k], "box": i})
			"before":
				if i >= 0:
					gaps.get_or_add(i, []).append([k, 1.0])
			"passed":
				if i >= 0:
					gaps.get_or_add(i + 1, []).append([k, -1.0])
			_:                      # an event (milestones.EVENTS): inside its rung's box at "at"
				if i >= 0:
					var at = tk.get("at")
					slots.append({"keys": [k], "box": i, "at": 0.5 if at == null else float(at)})
	for g in gaps:
		var items: Array = gaps[g]
		if items.size() == 2 and _same(items[0][0], items[1][0]):
			slots.append({"keys": [items[0][0], items[1][0]] if items[0][1] < 0 else [items[1][0], items[0][0]],
				"gap": g, "side": 0.0})
		else:
			for it in items:
				slots.append({"keys": [it[0]], "gap": g, "side": it[1] if items.size() > 1 else 0.0})
	slots.sort_custom(func(a, b): return _slot_x(a) < _slot_x(b))


func _same(a: String, b: String) -> bool:
	return _canon(a) == _canon(b)


## The tick whose replays a tick uses (itself, or what it is an alias of).
func _canon(key: String) -> String:
	var tk: Dictionary = by_key.get(key, {})
	var al = tk.get("alias_of")
	return str(al) if al != null else key


func _cell_of(si: int, ti: int, sit := -1) -> Dictionary:
	if slots.is_empty() or tasks.is_empty():
		return {}
	var base := "%s|%s|%s" % [_canon(slots[si]["keys"][0]), tasks[ti][0], tasks[ti][1]]
	var cells: Dictionary = index.get("cells", {})
	var k := "%s|%s" % [base, _situations(ti)[_sit_of(ti) if sit < 0 else sit]["key"]]
	return cells.get(k, cells.get(base, {}) if k.ends_with("|s1") else {})


## A task's situations (scripts/montage.py --pick): [{key, seed, label, ...}], typical first.
func _situations(ti: int) -> Array:
	var all: Dictionary = index.get("situations", {})
	var list: Array = all.get("%s|%s" % [tasks[ti][0], tasks[ti][1]], [])
	return list if not list.is_empty() else [{"key": "s1", "seed": 1, "label": "typical"}]


func _sit_of(ti: int) -> int:
	return clampi(int(sit_i.get(ti, 0)), 0, _situations(ti).size() - 1)


func _tick_label(key: String) -> String:
	var tk: Dictionary = by_key.get(key, {})
	var st := str(tk.get("stage", "")).replace("_", " ")
	match str(tk.get("kind", "")):
		"born":
			return "born (untrained)"
		"before":
			return "before %s" % st
		"mid":
			return "halfway through %s" % st
		"passed":
			return "passed %s" % st
	var lb = tk.get("label")
	return str(lb) if lb != null else key


## Its first name: "passed X" (that it is also "before" the next rung goes without saying).
func _slot_label(s: Dictionary) -> String:
	return _tick_label(s["keys"][0])


## Its step count, then what the task asked that it never heard (so far in the episode).
func _slot_steps(s: Dictionary) -> String:
	var st = by_key.get(s["keys"][0], {}).get("steps")
	var out := "" if st == null else ("%.1f M steps" % (float(st) / 1e6) if float(st) > 0 else "0 steps")
	var heard := _heard()
	if not heard.is_empty():
		out += "  ·  never heard: " + ", ".join(heard)
	return out


## The body its episodes ran on (scripts/montage.py BODIES: each policy on the body it
## trained on, by when it was saved); shown on hover.
func _slot_body(s: Dictionary) -> String:
	match str(by_key.get(s["keys"][0], {}).get("body", "")):
		"past":
			return "on the body it trained on (before 2026-11-26)"
		"human":
			return "on the human body before the new one (2026-11-26 to 12-15)"
		"new":
			return "on today's body"
	return ""


## The asking inputs this policy never saw move that the task has moved by now.
func _heard() -> Array[String]:
	var out: Array[String] = []
	var novel: Dictionary = cell.get("novel", {})
	for k in novel:
		if float(novel[k]) <= t + 0.01:
			out.append(str(k))
	return out


# ------------------------------------------------------------------ showing a cell

func _show() -> void:
	if viewer:
		remove_child(viewer)
		viewer.queue_free()
		viewer = null
	if card:
		card.queue_free()
		card = null
	cell = _cell_of(slot_i, task_i)
	t = 0.0
	if cell.is_empty():
		return
	viewer = ReplayScene.instantiate()
	viewer.embedded = true
	for n in ["Gyoji", "Gyoji2"]:
		var g := viewer.get_node_or_null(n)
		if g:
			viewer.remove_child(g)
			g.free()
	add_child(viewer)
	# (cells' files are relative to runs/montage, the wrestler's folder's parent; the
	# situations past typical are gzipped)
	var path := data_dir.get_base_dir().path_join(cell["file"])
	var ok := false
	if path.ends_with(".gz"):
		var raw := FileAccess.get_file_as_bytes(path).decompress_dynamic(-1, FileAccess.COMPRESSION_GZIP)
		var data = JSON.parse_string(raw.get_string_from_utf8())
		ok = data is Dictionary and viewer.load_replay_data(data)
	else:
		ok = viewer.load_replay(path)
	if not ok:
		status = "can't load %s" % cell["file"]
		remove_child(viewer)
		viewer.queue_free()
		viewer = null
		return
	cam_target = (viewer.follow_point() as Vector3) + Vector3(0, 0.8, 0)
	_build_card()
	_build_question()


## The "?" over A's head: event_icons.gd's sticker (icon.gdshader, paper outline) on
## ../assets/icons/question.png, in A's colour, like the "!" alert.
func _build_question() -> void:
	q_icon = null
	var mat: ShaderMaterial = EventIcons._material("question")
	if mat == null or prefix == "":
		return
	q_icon = MeshInstance3D.new()
	q_icon.mesh = EventIcons._mesh(EventIcons.BOTTOM)
	q_icon.material_override = mat
	q_icon.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var looks: Dictionary = viewer.replay.get("looks", {})
	q_icon.set_instance_shader_parameter("tint", looks[prefix]["skin"] if looks.has(prefix) else Style.CORAL)
	q_icon.visible = false
	viewer.add_child(q_icon)      # (freed with the viewer)


func _update_question() -> void:
	if q_icon == null or viewer == null:
		return
	q_icon.visible = not _heard().is_empty()
	if not q_icon.visible:
		return
	var head: Node3D = viewer.get_node_or_null(prefix + "head")
	var geom: Dictionary = {}
	for g in viewer.replay.get("geoms", []):
		if g["name"] == prefix + "head":
			geom = g
	if head == null or geom.is_empty():
		q_icon.visible = false
		return
	var p: Array = geom["pos"]
	q_icon.global_position = head.global_transform * Vector3(p[0], p[1], p[2]) \
		+ Vector3(0, float(geom["size"][0]) + 0.06, 0)
	q_icon.scale = Vector3.ONE * EventIcons.ALERT_SIZE


## Wrestler A's body-only stat card (replay_viewer.gd's), top left.
func _build_card() -> void:
	var data: Dictionary = viewer.replay
	var info := {}
	for f in data.get("faces", []):
		info[f["prefix"]] = f
	prefix = ""
	for b in data["bodies"]:
		var n: String = b
		if n.ends_with("_pelvis") and not Style.is_prop(data, n.trim_suffix("pelvis")):
			prefix = n.trim_suffix("pelvis")
			break
	if prefix == "":
		return
	card = StatCard.new()
	card.body_only = true
	card_root.add_child(card)
	card.setup(data, prefix, info.get(prefix, {}), true, viewer.wounds.get(prefix))
	card.fit_height(CARD_H)
	card.position = Vector2(INSET + MARGIN_X, CARD_TOP)
	card.visible = show_card


func _duration() -> float:
	if viewer == null or viewer.frames.is_empty():
		return 0.0
	return (viewer.frames.size() - 1) * viewer.dt


# ------------------------------------------------------------------ frame

func _process(delta: float) -> void:
	reload_t += delta
	if reload_t > 3.0:
		reload_t = 0.0
		_load_index()
	var dur := _duration()
	if viewer and dur > 0.0:
		if not paused:
			t += delta * speed
			if t > dur + LOOP_PAUSE and shot.is_empty():
				t = 0.0
		viewer.play_time = minf(t, dur)
		if card:
			card.update(minf(t, dur))
		var f: Vector3 = viewer.follow_point()
		cam_target = cam_target.lerp(Vector3(f.x, 0.8, f.z), 0.08)
		_update_question()
	var off := Vector3(cos(cam_pitch) * cos(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * sin(cam_yaw)) * cam_dist
	cam.position = cam_target + off
	cam.look_at(cam_target, Vector3.UP)
	overlay.queue_redraw()
	if shot.has("path") and (dur > 0.0 and t >= float(shot.get("at", 2.0)) or (viewer == null and t > 0.5)):
		if viewer == null:
			t += delta
		await RenderingServer.frame_post_draw
		if shot.has("path"):
			get_viewport().get_texture().get_image().save_png(shot["path"])
			shot.erase("path")
			get_tree().quit()
	elif viewer == null:
		t += delta


# ------------------------------------------------------------------ layout

func _screen() -> Vector2:
	return get_viewport().get_visible_rect().size


## Each rung's share of the band: its episode types, MIN_TYPES at least.
func _weight(i: int) -> float:
	return float(maxi(MIN_TYPES, (rungs[i]["types"] as Array).size()))


## A rung's section of the band along the bottom edge (they fill it, edge to edge).
func _box_rect(i: int) -> Rect2:
	var sz := _screen()
	var total := 0.0
	var before := 0.0
	for k in rungs.size():
		if k < i:
			before += _weight(k)
		total += _weight(k)
	return Rect2(sz.x * before / total, sz.y - BAND_H, sz.x * _weight(i) / total, BAND_H)


## The boundary before section g (g = the number of rungs: the right edge).
func _gap_x(g: int) -> float:
	return _box_rect(g).position.x if g < rungs.size() else _screen().x


func _slot_x(s: Dictionary) -> float:
	if s.has("box"):
		var b := _box_rect(s["box"])
		return b.position.x + b.size.x * float(s.get("at", 0.5))
	var x := _gap_x(s["gap"]) + float(s.get("side", 0.0)) * SIDE
	return clampf(x, 14.0, _screen().x - 14.0)     # (born, at the left edge)


func _task_x(i: int) -> float:
	var stage: String = tasks[i][0]
	var r := _rung_index(stage)
	var types: Array = rungs[r]["types"]
	var k := types.find(tasks[i][1])
	var box := _box_rect(r)
	return box.position.x + box.size.x * (k + 0.5) / types.size()


## A rung's colour, from the wrestlers' skin gradient (style.gd memphis_skin) left to
## right; paler for a rung with no policies through it yet.
func _rung_color(i: int, trained: bool) -> Color:
	var c := Style.memphis_skin(float(i) / maxf(rungs.size() - 1, 1))
	return c if trained else c.lerp(Style.PAPER, 0.55)


func _outcome_color(c: Dictionary) -> Color:
	if c.is_empty():
		return EMPTY_COLOR
	return PASS_COLOR if c.get("success", false) else FAIL_COLOR


# ------------------------------------------------------------------ drawing

func _draw_overlay() -> void:
	var sz := _screen()
	var o := overlay
	if rungs.is_empty():
		o.draw_string(font_bold, Vector2(40, sz.y * 0.5), status, HORIZONTAL_ALIGNMENT_LEFT, -1, 22, Style.INK)
		return
	var task: Array = tasks[task_i]
	# the rungs' band along the bottom edge, a section per rung
	for i in rungs.size():
		var r := _box_rect(i)
		var trained := false
		for sl in slots:
			if sl.get("box", -1) == i or sl.get("gap", -1) == i + 1:
				trained = true
		o.draw_rect(r, _rung_color(i, trained))
		if i > 0:
			o.draw_line(r.position, r.position + Vector2(0, r.size.y), Style.PAPER, 2.0)
		# the rung's name: one line if it fits, else a word a line (two at most), shrunk to fit
		var name := str(rungs[i]["stage"]).replace("_", " ")
		var words: PackedStringArray = name.split(" ")
		var lines: Array = [name]
		if font_bold.get_string_size(name, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x > r.size.x - 12 and words.size() > 1:
			lines = [words[0], " ".join(words.slice(1))]
		var fs := 14
		while fs > 8:
			var widest := 0.0
			for ln in lines:
				widest = maxf(widest, font_bold.get_string_size(ln, HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x)
			if widest <= r.size.x - 12:
				break
			fs -= 1
		var ink := Style.INK if trained else Style.INK_SOFT
		for li in lines.size():
			var lw := font_bold.get_string_size(lines[li], HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x
			var ly := r.position.y + (17.0 if lines.size() > 1 else 24.0) + li * (fs + 1)
			o.draw_string(font_bold, Vector2(r.get_center().x - lw * 0.5, ly), lines[li],
				HORIZONTAL_ALIGNMENT_LEFT, -1, fs, ink)
	# the border: the task's frame, round the whole screen
	var border := Rect2(Vector2.ONE * BORDER_W * 0.5, sz - Vector2.ONE * BORDER_W)
	o.draw_rect(border, TASK_COLOR, false, BORDER_W)
	# the task's tab, top middle
	var title := "TASK  ·  %s  ·  %s" % [str(task[0]).replace("_", " ").to_upper(), str(task[1]).replace("_", " ")]
	_tab(o, Vector2(sz.x * 0.5, BORDER_W), title, TASK_COLOR)
	_draw_chips(o, sz)
	# task marks in the band: how the chosen policy does at each
	var mark_y := sz.y - 15.0
	for i in tasks.size():
		var x := _task_x(i)
		if i == task_i:
			o.draw_arc(Vector2(x, mark_y), 8.0, 0, TAU, 24, Style.INK, 2.5, true)
		_mark(o, Vector2(x, mark_y), _cell_of(slot_i, i))
	# policy marks over the band: how each policy does at the chosen task
	var pol_y := sz.y - BAND_H - 10.0
	for si in slots.size():
		var x := _slot_x(slots[si])
		if si == slot_i:
			o.draw_arc(Vector2(x, pol_y), 8.0, 0, TAU, 24, POLICY_COLOR, 2.5, true)
		_mark(o, Vector2(x, pol_y), _cell_of(si, task_i))
	# the task tick: from its mark down into the border
	var tx := _task_x(task_i)
	o.draw_line(Vector2(tx, mark_y + 9.0), Vector2(tx, sz.y), TASK_COLOR, BORDER_W, true)
	# the policy tick: over its slot, a curve up to the card's bottom
	var s: Dictionary = slots[slot_i]
	var px := _slot_x(s)
	var anchor := Vector2(INSET + MARGIN_X + 120, CARD_TOP + CARD_H)
	if card and card.visible:
		anchor = card.position + Vector2(card.size.x * card.scale.x * 0.5, card.size.y * card.scale.y + 4)
	policy_rect = _tab_under(o, anchor, "POLICY  ·  " + _slot_label(s).to_upper(), _slot_steps(s), POLICY_COLOR)
	var body := _slot_body(s)
	if body != "" and policy_rect.has_point(mouse):     # which body it ran on, on hover
		var bw := font.get_string_size(body, HORIZONTAL_ALIGNMENT_LEFT, -1, 13).x
		var br := Rect2(Vector2(policy_rect.end.x + 8, policy_rect.position.y + 10), Vector2(bw + 20, 30))
		_round_rect(o, br, 8.0, Style.PAPER, true)
		_round_rect(o, br, 8.0, POLICY_COLOR, false, 2.0)
		o.draw_string(font, br.position + Vector2(10, 20), body, HORIZONTAL_ALIGNMENT_LEFT, -1, 13, Style.INK)
	# the connector: up from the mark's ring, then a curve into the label's bottom,
	# one stroke flaring smoothly into both
	var from := Vector2(px, pol_y - 7.0)
	var bend := from - Vector2(0, TICK)
	var to := Vector2(clampf(anchor.x, policy_rect.position.x + 30, policy_rect.end.x - 30), policy_rect.end.y - 1.0)
	var path := PackedVector2Array([from])
	for k in range(1, 6):
		path.append(from.lerp(bend, k / 5.0))
	for k in range(1, 49):
		path.append(_bezier(bend, bend + Vector2(0, -90), to + Vector2(0, 120), to, k / 48.0))
	_tapered(o, path, POLICY_COLOR)
	# the outcome, once it's over
	var dur := _duration()
	if not cell.is_empty() and dur > 0.0 and t >= dur:
		var ok: bool = cell.get("success", false)
		var verdict := "%s  ·  %s" % ["PASS" if ok else "FAIL", str(cell.get("how", ""))]
		_tab(o, Vector2(sz.x * 0.5, BORDER_W + 82), verdict, PASS_COLOR if ok else FAIL_COLOR)
	elif cell.is_empty():
		var msg := "not recorded yet  ·  scripts\\montage.py --record"
		var w := font_bold.get_string_size(msg, HORIZONTAL_ALIGNMENT_LEFT, -1, 22).x
		o.draw_string(font_bold, Vector2(sz.x * 0.5 - w * 0.5, sz.y * 0.45), msg, HORIZONTAL_ALIGNMENT_LEFT, -1, 22, Style.INK_SOFT)
	# keys, bottom right inside the border
	var keys := "← → task  ·  Q E policy  ·  ↑ ↓ situation  ·  Space pause  ·  R restart  ·  [ ] ×%s  ·  C card" % str(speed)
	var kw := font.get_string_size(keys, HORIZONTAL_ALIGNMENT_LEFT, -1, 12).x
	o.draw_string(font, Vector2(sz.x - INSET - kw - 14, BORDER_W + 98), keys, HORIZONTAL_ALIGNMENT_LEFT, -1, 12,
		Style.INK_SOFT)
	if status != "":
		o.draw_string(font, Vector2(INSET + 16, INSET + 26), status, HORIZONTAL_ALIGNMENT_LEFT, -1, 13, Style.INK_SOFT)


## The task's situations as chips under its tab: the chosen one filled, each with a
## dot for how the chosen policy does there.
func _draw_chips(o: Control, sz: Vector2) -> void:
	chip_rects.clear()
	var list := _situations(task_i)
	if list.size() < 2:
		return
	var fs := 13
	var widths: Array[float] = []
	var total := 0.0
	for it in list:
		var w := font_bold.get_string_size(str(it["label"]), HORIZONTAL_ALIGNMENT_LEFT, -1, fs).x + 40.0
		widths.append(w)
		total += w + 8.0
	var x := sz.x * 0.5 - (total - 8.0) * 0.5
	var y := BORDER_W + 40.0
	for k in list.size():
		var r := Rect2(x, y, widths[k], 28)
		var on := k == _sit_of(task_i)
		_round_rect(o, r, 14.0, TASK_COLOR if on else Style.PAPER, true)
		if not on:
			_round_rect(o, r, 14.0, TASK_COLOR, false, 2.0)
		_mark(o, r.position + Vector2(16, 14), _cell_of(slot_i, task_i, k))
		o.draw_string(font_bold, r.position + Vector2(30, 19), str(list[k]["label"]), HORIZONTAL_ALIGNMENT_LEFT, -1,
			fs, Style.PAPER if on else Style.INK)
		chip_rects.append(r)
		x += widths[k] + 8.0


## A mark: filled pass / fail colour, or hollow (not recorded), on a paper ring so
## it reads over the band's colours.
func _mark(o: Control, at: Vector2, c: Dictionary) -> void:
	o.draw_circle(at, 6.0, Style.PAPER)
	if c.is_empty():
		o.draw_arc(at, 3.5, 0, TAU, 16, EMPTY_COLOR, 1.5, true)
	else:
		o.draw_circle(at, 4.5, _outcome_color(c))


## A stroke along `path`, LINK_W wide in the middle, flaring out over FLARE_LEN at
## each end (FLARE_MARK at the start, FLARE_LABEL at the end) on an eased curve, so
## it melts into what it joins; edges drawn again thin and antialiased.
func _tapered(o: Control, path: PackedVector2Array, col: Color) -> void:
	var n := path.size()
	var along := PackedFloat32Array([0.0])
	for i in range(1, n):
		along.append(along[i - 1] + path[i].distance_to(path[i - 1]))
	var total := along[n - 1]
	var left := PackedVector2Array()
	var right := PackedVector2Array()
	for i in n:
		var d := (path[mini(i + 1, n - 1)] - path[maxi(i - 1, 0)]).normalized()
		var nrm := Vector2(-d.y, d.x)
		var a := 1.0 - clampf(along[i] / FLARE_LEN, 0.0, 1.0)
		var b := 1.0 - clampf((total - along[i]) / FLARE_LEN, 0.0, 1.0)
		var w := LINK_W + FLARE_MARK * a * a * a + FLARE_LABEL * b * b * b
		left.append(path[i] + nrm * w * 0.5)
		right.append(path[i] - nrm * w * 0.5)
	var poly := left.duplicate()
	for i in range(n - 1, -1, -1):
		poly.append(right[i])
	o.draw_colored_polygon(poly, col)
	o.draw_polyline(left, col, 1.0, true)
	o.draw_polyline(right, col, 1.0, true)


func _bezier(a: Vector2, b: Vector2, c: Vector2, d: Vector2, u: float) -> Vector2:
	var v := 1.0 - u
	return a * v * v * v + b * 3 * v * v * u + c * 3 * v * u * u + d * u * u * u


func _tab(o: Control, at_top: Vector2, text: String, col: Color) -> void:
	var w := font_bold.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, 16).x
	var r := Rect2(at_top + Vector2(-w * 0.5 - 16, -2), Vector2(w + 32, 32))
	_round_rect(o, r, 10.0, col, true)
	o.draw_string(font_bold, r.position + Vector2(16, 22), text, HORIZONTAL_ALIGNMENT_LEFT, -1, 16, Style.PAPER)


## A label hung under `at` (the card's bottom): the policy's name and its step count.
func _tab_under(o: Control, at: Vector2, text: String, sub: String, col: Color) -> Rect2:
	var w := maxf(font_bold.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x,
		font.get_string_size(sub, HORIZONTAL_ALIGNMENT_LEFT, -1, 12).x)
	var r := Rect2(at + Vector2(-w * 0.5 - 14, 0), Vector2(w + 28, 52 if sub != "" else 32))
	r.position.x = maxf(r.position.x, INSET + 10)
	_round_rect(o, r, 10.0, col, true)
	o.draw_string(font_bold, r.position + Vector2(14, 21), text, HORIZONTAL_ALIGNMENT_LEFT, -1, 14, Style.PAPER)
	if sub != "":
		o.draw_string(font, r.position + Vector2(14, 41), sub, HORIZONTAL_ALIGNMENT_LEFT, -1, 12, Style.PAPER)
	return r


func _round_rect(o: Control, r: Rect2, rad: float, col: Color, filled: bool, width := 2.0) -> void:
	var sb := StyleBoxFlat.new()
	sb.set_corner_radius_all(int(rad))
	sb.anti_aliasing = true
	if filled:
		sb.bg_color = col
	else:
		sb.draw_center = false
		sb.border_color = col
		sb.set_border_width_all(int(width))
	o.draw_style_box(sb, r)


# ------------------------------------------------------------------ input

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed:
		match event.keycode:
			KEY_LEFT:
				_pick(slot_i, posmod(task_i - 1, tasks.size()))
			KEY_RIGHT:
				_pick(slot_i, posmod(task_i + 1, tasks.size()))
			KEY_Q, KEY_COMMA:
				_pick(posmod(slot_i - 1, slots.size()), task_i)
			KEY_E, KEY_PERIOD:
				_pick(posmod(slot_i + 1, slots.size()), task_i)
			KEY_UP, KEY_W:
				_pick_sit(_sit_of(task_i) - 1)
			KEY_DOWN, KEY_S:
				_pick_sit(_sit_of(task_i) + 1)
			KEY_SPACE:
				paused = not paused
			KEY_R:
				t = 0.0
			KEY_BRACKETLEFT:
				speed = maxf(speed * 0.5, 0.125)
			KEY_BRACKETRIGHT:
				speed = minf(speed * 2.0, 4.0)
			KEY_C:
				show_card = not show_card
				if card:
					card.visible = show_card
			KEY_ESCAPE:
				get_tree().quit()
	elif event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT:
			if event.pressed and _click(event.position):
				return
			dragging = event.pressed
		elif event.button_index == MOUSE_BUTTON_WHEEL_UP and event.pressed:
			cam_dist = maxf(cam_dist * 0.9, 1.5)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN and event.pressed:
			cam_dist = minf(cam_dist * 1.1, 20.0)
	elif event is InputEventMouseMotion and not dragging:
		mouse = event.position
	elif event is InputEventMouseMotion and dragging:
		cam_yaw += event.relative.x * 0.008
		cam_pitch = clampf(cam_pitch - event.relative.y * 0.006, -1.4, 0.3)


## A click near a policy mark (over the boxes) or a task mark (in or under them).
func _click(p: Vector2) -> bool:
	if rungs.is_empty():
		return false
	for k in chip_rects.size():
		if (chip_rects[k] as Rect2).has_point(p):
			_pick_sit(k)
			return true
	var top := _box_rect(0).position.y
	if absf(p.y - (top - 10)) < 16:
		var best := -1
		var bd := 14.0
		for i in slots.size():
			var d := absf(_slot_x(slots[i]) - p.x)
			if d < bd:
				bd = d
				best = i
		if best >= 0:
			_pick(best, task_i)
			return true
	if p.y > top and p.y < _screen().y - INSET:
		var best := -1
		var bd := 14.0
		for i in tasks.size():
			var d := absf(_task_x(i) - p.x)
			if d < bd:
				bd = d
				best = i
		if best >= 0:
			_pick(slot_i, best)
			return true
	return false


func _pick_sit(k: int) -> void:
	var n := _situations(task_i).size()
	if n < 2:
		return
	sit_i[task_i] = posmod(k, n)
	_show()


## The tour's way in (tour.gd "call"): show policy TICK (a tick key, aliases too) at TASK
## ("stage" or "stage:type"), situation SIT.
func tour_select(tick: String, task: String, sit := 0) -> void:
	var si := slot_i
	for i in slots.size():
		if tick in slots[i]["keys"]:
			si = i
	var ti := -1
	for i in tasks.size():
		if task == "%s:%s" % [tasks[i][0], tasks[i][1]]:
			ti = i
	for i in tasks.size():
		if ti < 0 and task == tasks[i][0]:
			ti = i
	ti = ti if ti >= 0 else task_i
	sit_i[ti] = sit
	slot_i = -1
	_pick(si, ti)


func _pick(si: int, ti: int) -> void:
	if si == slot_i and ti == task_i:
		return
	slot_i = si
	task_i = ti
	_show()
