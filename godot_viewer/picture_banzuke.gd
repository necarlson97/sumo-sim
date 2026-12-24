extends Control
## The picture banzuke: a poster of the whole roster in their kesho-mawashi,
## laid out as the text banzuke (text_banzuke.gd) is. East is the right half and
## West the left, each side filling rows from the top, its highest rank at the
## outer edge. Higher ranks are drawn bigger (SCALE), so the sanyaku fill the
## first rows with fewer to a row. Everyone stands with their hands clasped behind
## their back, turned TURN degrees from the viewer toward the centre, their
## shikona written down beside the head on the side away from the centre with the
## rank below it in small.
##
## The centre column: at its head the hosting stable's icon over its arena's
## name (banzuke_data.host for the coming basho; English only for now), then the
## first four gyoji of data/gyoji.json (banzuke_data.gyoji) facing straight out,
## top to bottom, each in their own skin and robe colours, gunbai in hand.
##
## It is drawn with an orthographic camera into its own viewport at --size; the
## rows stand at different depths (lower rows nearer) only so one row's shadows
## fall behind the next instead of on it. The bodies are the roster's
## (data/museum_bodies.json), posed as in the dohyo-iri (makuuchi_dohyo_iri.gd).
##
## English (the default, inked; --kanji for the kanji poster, rendered): shikona in
## heavy capitals written down beside the heads (letters stacked, as
## text_banzuke.gd's English sheet), all the same weight, in a column that may
## run down to the feet; the rank across under the feet, as wide as the
## wrestler, heavier the higher it is (banzuke_data.strength); the gyoji's
## names in a plain weight. Over the top EAST and WEST fill the head's height,
## BY YOUR LEAVE over BANZUKE N (the coming basho) between them.
##
## Inked (`inked`, on with English; --inked / --no-inked either way): printed, not rendered. The figures are
## drawn in a viewport of their own on a transparent background, every toon
## material flattened to a hard two-tone split (no hatching, grain or rim, hard
## shadows: _flatten), and that render laid on the paper through
## banzuke_print.gdshader (patchy thinning, specks, rough edges); the lettering
## and rules go through banzuke_ink.gdshader with wobbling rules and a few
## spatters, as on the text banzuke. No soft shadows under the feet.
##
## The gyoji are sized against the wrestlers: their heads stand GYOJI_HEIGHT of
## an unscaled wrestler's (the roster's mean), whatever the figure's own size.
##
##   godot --path godot_viewer res://picture_banzuke.tscn -- [--shot=/abs/out.png]
##       [--size=1800x2400] [--titles=Y,O] [--kanji] [--inked|--no-inked] [--seed=N]
##       [--mode=kesho|poses|ukiyoe]
##
## --titles as text_banzuke.gd (a preview of the top of the order with titles).
## Shown, it hangs as a scroll that unrolls (unfurl.gd, kakejiku); --flat shows
## the page flat instead.
##
## Modes (`mode`, --mode=): "kesho" (the default, above); "poses", each wrestler in their
## stat card's pose (poses.gd for_wrestler, as the "a_" card picks it; still in kesho-mawashi);
## "ukiyoe", every wrestler and gyoji as their ukiyo-e portrait's figure (data/ukiyoe/, from
## `scripts\ukiyoe.py --export`, cut as the crowd banzuke cuts them: ukiyoe_crowd.gd figures /
## gyoji_figures) laid on the page at the same spots and sizes, feet on the row's ground, printed
## through ukiyoe_figure.gdshader (lightly washed, as the crowd banzuke), each turned to face the
## centre (mirrored where its chin points out); a gyoji with no exported figure stands in 3D.
##
## Embedded (`embedded`, set before adding it; picture_shuffle.gd extends
## it): no command line, nothing shown (the page is `vp`'s texture); `preset`
## entries and `basho_preset` (the basho fought before) stand in for the
## files'. `part` "frame" draws the overlay's frame, heading, arena and gyoji
## names only, "columns" the wrestlers' names and ranks only.

const Data = preload("res://banzuke_data.gd")
const Ink = preload("res://banzuke_ink.gd")
const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const Kesho = preload("res://kesho_mawashi.gd")
const Figure = preload("res://announcer_figure.gd")
const Rig = preload("res://announcer_rig.gd")
const GyojiPoses = preload("res://announcer_poses.gd")
const GyojiDress = preload("res://gyoji_dress.gd")
const Poses = preload("res://poses.gd")
const Roster = preload("res://roster_data.gd")
const Crowd = preload("res://ukiyoe_crowd.gd")
const UkiyoePortrait = preload("res://ukiyoe_portrait.gd")

const SIDE_W := 4.3            # m of row per side
const SLOT := 0.86             # m of row a wrestler takes, at scale 1
const ROW_H := 2.35            # m from one row's feet to the next's, at scale 1
const CENTER_W := 1.5          # m, the gyoji's column
const MARGIN := 0.35           # m round the figures
const HEAD_H := 1.25           # m above the top row for the heading
const ROW_DEPTH := 3.0         # m each row stands nearer the camera than the one above
const TURN := 32.0             # degrees each wrestler is turned toward the centre
const SCALE := {"yokozuna": 1.22, "ozeki": 1.16, "sekiwake": 1.1, "komusubi": 1.06, "maegashira": 1.0}
const PER_ROW := 5             # wrestlers to a row at most, below the first
const FIRST_ROW := 4           # at least this many in the first row
const MAE_STEP := 0.008        # a maegashira is this much smaller per place down
const NAME_W := 0.17           # m, the shikona's column width at scale 1 ...
const NAME_OUT := 0.34         # ... its middle this far out from the head
const OUTER_PAD := 0.22       # m each row keeps clear at its outer end, for the outermost name
const GYOJI_HEIGHT := 0.9     # a gyoji's head height, of an unscaled wrestler's (~1.68 m against ~1.85)
## Hands low on the back of the belt (makuuchi_dohyo_iri.gd).
const HANDS_BEHIND := {
	"hand_l": ["self", "mawashi", 142.0, -0.45, 0.07],
	"hand_r": ["self", "mawashi", -142.0, -0.45, 0.07],
}

## Inked: the shade the toon materials take in their darker tone (multiplies the lit colour).
const PRINT_SHADE := Color(0.62, 0.60, 0.74)
const PRINT_OUTLINE := 0.75    # outlines pulled this far from their hue toward the ink
const SPATTERS := 7
const PRINT_SUN_YAW := 62.0    # degrees: inked, the light comes well round to the side, so each body shows a shaded side
const EN_NAME_BOLD := 2.2      # the Latin face's emboldening: every shikona ...
const EN_RANK_BOLD := Vector2(0.7, 2.8)   # ... the ranks, last maegashira .. yokozuna ...
const EN_GYOJI_BOLD := 0.35    # ... the gyoji's names
const EN_HEAD_BOLD := 1.6      # ... the heading
const UK_WASH := Vector2(0.3, 0.4)   # ukiyoe: the figures this share toward the paper, and toward their own grey first
const UK_SCALE := 0.9         # ukiyoe: the figures this much smaller than the 3D wrestlers they stand in for
const UK_FACING := 3.0         # px (portrait): a chin this far off the head's centre says which way the face turns

@export var english := true      # --kanji: the kanji poster
@export var inked := true        # follows english unless --inked / --no-inked

var page_size := Vector2i(1800, 2400)
var vp: SubViewport            # the page (2D)
var fig_vp: SubViewport        # the figures (3D), laid on the page
var cam: Camera3D
var overlay: Control
var shadows: Control
var labels: Array = []         # [world point at the head, name, rank, scale, side (+1 east / -1 west / 0), strength, feet, slot width (m)]
var feet: Array = []           # [world point, scale]
var top_y := 0.0
var side_x := {}               # "east" / "west" -> middle of that side (m)
var shot := ""
var seed := 1
var _frames := 0
var _head_heights: Array = []  # each wrestler's head height (m) before their rank's scale
var _faces := {}
var basho := 1                 # the coming basho (the one this banzuke is for)
var host := {}                 # its hosting stable
var gyoji_top := -INF           # m, the top of the highest gyoji's head
var embedded := false
var preset: Array = []
var basho_preset := -1
var part := "all"              # what the overlay draws: "all", "frame" or "columns"
var world: Node3D
var mode := "kesho"            # "kesho", "poses" or "ukiyoe" (see above)
var prints: Control            # ukiyoe: the figures' layer on the page
var _prints: Array = []        # ukiyoe: [figure (ukiyoe_crowd.gd figures'), feet (world), scale, gyoji figure or {}, standing height (cm)]
var _uk_figs := {}             # ukiyoe: id -> figure
var _uk_px_m := 1.0            # ukiyoe: a figure image's px per metre (scale 1)


func _ready() -> void:
	var titles := [0, 0]
	var ink_arg = null
	for arg in (PackedStringArray() if embedded else OS.get_cmdline_user_args()):
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--size="):
			var p := arg.substr(7).split("x")
			page_size = Vector2i(int(p[0]), int(p[1]))
		elif arg.begins_with("--titles="):
			var p := arg.substr(9).split(",")
			titles = [int(p[0]), int(p[1]) if p.size() > 1 else 0]
		elif arg == "--kanji":
			english = false
		elif arg == "--inked":
			ink_arg = true
		elif arg == "--no-inked":
			ink_arg = false
		elif arg.begins_with("--seed="):
			seed = int(arg.substr(7))
		elif arg.begins_with("--mode="):
			mode = arg.substr(7)
	if not mode in ["kesho", "poses", "ukiyoe"]:
		push_warning("picture_banzuke: unknown --mode=%s, using kesho" % mode)
		mode = "kesho"
	inked = english if ink_arg == null else bool(ink_arg)
	var path := ProjectSettings.globalize_path("res://").path_join("../data/museum_bodies.json").simplify_path()
	var bodies: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))["wrestlers"]
	var entries := preset if not preset.is_empty() else Data.entries(titles, bodies.keys())
	basho = (basho_preset if basho_preset >= 0 else Data.last_basho()) + 1
	host = Data.host(Data.load_stables(), basho)
	if mode == "ukiyoe":
		_uk_figs = Crowd.figures(entries.map(func(e): return e["id"]))
		_uk_px_m = float(UkiyoePortrait.meta().get("px_per_cm", 6.45)) * 100.0 * Crowd.FIG_K

	if not embedded:
		var bg := ColorRect.new()
		bg.color = Color("3b3637")
		bg.set_anchors_preset(Control.PRESET_FULL_RECT)
		add_child(bg)
	fig_vp = SubViewport.new()
	fig_vp.size = page_size
	fig_vp.own_world_3d = true
	fig_vp.transparent_bg = true
	fig_vp.msaa_3d = Viewport.MSAA_4X
	fig_vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(fig_vp)
	vp = SubViewport.new()
	vp.size = page_size
	vp.disable_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	_build_page()
	world = Node3D.new()
	fig_vp.add_child(world)
	# the print look draws its own outlines (_flatten pulls the hulls toward the ink), so
	# its figures are built with plain hulls rather than ink (ink_auto.gd)
	var ink_was := Style.ink_on
	Style.ink_on = Style.ink_on and not inked
	var height := _populate(entries, bodies)
	# the gyoji down the middle, the last level with the bottom row, ROW_H
	# apart as the rows are; the arena fills the column above them. English:
	# packed tighter (EN_GYOJI_STEP) and lower (EN_GYOJI_DROP) for a bigger arena
	var gyoji := Data.gyoji(4)
	var g_figs := {}
	if mode == "ukiyoe":
		for f in Crowd.gyoji_figures():
			g_figs[str(f["g"]["id"])] = f
	var g_step := ROW_H * (EN_GYOJI_STEP if english else 1.0)
	var g_low := -height - (EN_GYOJI_DROP if english else 0.0)
	for i in gyoji.size():
		var g: Dictionary = gyoji[i]
		var y := g_low + (gyoji.size() - 1 - i) * g_step
		var name := str(g["name"]).to_upper() if english else str(g["kanji"])
		if g_figs.has(str(g.get("id", ""))):
			_add_gyoji_print(g_figs[str(g["id"])], Vector3(0.0, y, i * ROW_DEPTH), name)
		else:
			_add_gyoji(world, Vector3(0.0, y, i * ROW_DEPTH), g, name, i)
	Style.ink_on = ink_was
	if inked:
		_flatten(world)

	# camera: fit the poster to the page
	var w := 2.0 * (SIDE_W + CENTER_W / 2.0 + MARGIN)
	var h := height + HEAD_H + MARGIN
	var aspect := float(page_size.x) / page_size.y
	cam = Camera3D.new()
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	cam.size = maxf(h, w / aspect)
	cam.near = 0.1
	cam.far = 200.0
	cam.position = Vector3(0.0, HEAD_H - h / 2.0, 80.0)
	top_y = HEAD_H * 0.15
	fig_vp.add_child(cam)
	cam.current = true
	_lay_prints()
	_built()
	if embedded:
		return

	if not "--flat" in OS.get_cmdline_user_args():     # hung as a scroll that unrolls (unfurl.gd)
		var scroll = load("res://unfurl.gd").new()
		scroll.style = "kakejiku"
		add_child(scroll)
		scroll.poster_from(vp, 9)
		return
	var show := TextureRect.new()
	show.texture = vp.get_texture()
	show.set_anchors_preset(Control.PRESET_FULL_RECT)
	show.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	show.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	show.offset_left = 16
	show.offset_top = 16
	show.offset_right = -16
	show.offset_bottom = -16
	add_child(show)


func _process(_delta: float) -> void:
	_frames += 1
	overlay.queue_redraw()
	if shadows:
		shadows.queue_redraw()
	if shot != "" and _frames == 8:
		vp.get_texture().get_image().save_png(shot)
		get_tree().quit()


# ---------------------------------------------------------------------- figures

## Lay `entries` out and add every wrestler; returns the rows' height (m).
func _populate(entries: Array, bodies: Dictionary) -> float:
	var placed := _layout(entries)
	for p in placed["slots"]:
		_add_wrestler(world, p[0], bodies[p[0]["id"]], p[1], p[2], p[3])
	return placed["height"]


## Called once the poster is built and the camera placed.
func _built() -> void:
	pass


## Where everyone stands: {"slots": [[entry, feet (world), sign (+1 east), slot
## width (m)], ...], "height": the rows' height (m)}. The two sides row by row.
func _layout(entries: Array) -> Dictionary:
	var sides := Data.sides(entries)
	var split := {"east": _first_row(sides["east"]), "west": _first_row(sides["west"])}
	var n_rows := 1 + ceili(maxf(sides["east"].size() - split["east"], sides["west"].size() - split["west"]) / float(PER_ROW))
	var slots := []
	var height := 0.0
	for side in ["east", "west"]:
		height = maxf(height, _lay_side(slots, sides[side], side, split[side], n_rows))
	return {"slots": slots, "height": height}


## How many of a side stand in the first row: its sanyaku, made up to FIRST_ROW
## with the top maegashira when there are fewer.
func _first_row(list: Array) -> int:
	var n := 0
	for e in list:
		n += 1 if e["group"] != "maegashira" else 0
	return mini(maxi(n, FIRST_ROW), list.size())


## One side: the first `first` in the top row, the rest dealt over the other
## rows (`n_rows` in all, the same both sides), fuller rows first; each row
## spread evenly across SIDE_W, the highest rank at the outer edge; each
## placed into `slots` (see _layout). Returns the height the rows take (m).
func _lay_side(slots: Array, list: Array, side: String, first: int, n_rows: int) -> float:
	var sign := 1.0 if side == "east" else -1.0
	var outer := sign * (CENTER_W / 2.0 + SIDE_W)
	side_x[side] = sign * (CENTER_W / 2.0 + SIDE_W / 2.0)
	var rows: Array = [list.slice(0, first)]
	var rest := list.slice(first)
	var left := n_rows - 1
	while left > 0:
		var take := ceili(rest.size() / float(left))
		rows.append(rest.slice(0, take))
		rest = rest.slice(take)
		left -= 1
	var y := 0.0
	for k in rows.size():
		var row: Array = rows[k]
		if row.is_empty():
			continue
		var big: float = row.map(func(e): return _scale(e)).max()
		y -= ROW_H * big
		var total: float = row.map(func(e): return SLOT * _scale(e)).reduce(func(a, b): return a + b, 0.0)
		var gap := (SIDE_W - OUTER_PAD - total) / row.size()
		var x := outer - sign * OUTER_PAD
		for e in row:
			var wslot := SLOT * _scale(e) + gap
			x -= sign * wslot / 2.0
			slots.append([e, Vector3(x, y, k * ROW_DEPTH), sign, wslot])
			x -= sign * wslot / 2.0
	return -y


func _scale(e: Dictionary) -> float:
	var s: float = SCALE[e["group"]]
	if e["group"] == "maegashira":
		s -= MAE_STEP * (int(e["num"]) - 1)
	return s


## `slot`: the width of row (m) they stand in. Returns their holder (metas
## "head": the head node, "head_h": its height over the feet at scale 1).
func _add_wrestler(into: Node3D, e: Dictionary, entry: Dictionary, at: Vector3, sign: float, slot: float) -> Node3D:
	if mode == "ukiyoe" and _uk_figs.has(e["id"]):
		_add_print(e, at, sign, slot)
		return null
	var geoms: Array = []
	for g in entry["geoms"]:
		geoms.append((g as Dictionary).duplicate(true))
	var data := {"geoms": geoms}
	Style.recolor(data)
	var look: Dictionary = data["looks"]["a_"]
	var holder := Node3D.new()
	into.add_child(holder)
	var w = Posed.new()
	w.build(entry, "a_", geoms)
	holder.add_child(w)
	# facing the viewer (+z), turned toward the centre
	if mode == "poses":
		w.place(_card_pose(str(e["id"]), -90.0 - sign * TURN))
	else:
		w.place({"at": Vector2.ZERO, "yaw": -90.0 - sign * TURN, "reach": HANDS_BEHIND,
			"pole_hand_l": Vector3(-1.0, -0.35, 0.45), "pole_hand_r": Vector3(-1.0, -0.35, -0.45)})
	w.reach(null)
	var skin: Color = look["skin"]
	var k = Kesho.new()
	# fitted standing on y = 0 (it measures the hem from there), then moved
	k.fit(w, look["belt"], Style.gyoji_robe([skin]), Style.gyoji_skin([skin]), e["kanji"], str(e["stable_id"]))
	var s := _scale(e)
	holder.transform = Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * s), at)
	var head: Node3D = w.parts["head"]
	_head_heights.append((head.global_position.y - at.y) / s)
	holder.set_meta("head", head)
	holder.set_meta("head_h", _head_heights[-1])
	labels.append(_label_for(e, head.global_position, s, sign, at, slot))
	feet.append([at, s, false])
	return holder


## Poses mode: posed_wrestler.gd's place() spec for the wrestler's card pose (as their "a_"
## card picks it), facing `yaw`, resting on the clay.
func _card_pose(id: String, yaw: float) -> Dictionary:
	var name := Poses.for_wrestler(Roster.load_entry("wrestlers", id), id + "a_")
	var pose: Dictionary = Poses.table().get(name, {})
	var j := {}
	for part in pose:
		if part != "pelvis_shift":
			j[part] = pose[part]
	return {"at": Vector2.ZERO, "yaw": yaw, "j": j, "shift": pose.get("pelvis_shift", Vector3.ZERO)}


## Ukiyoe: a wrestler's figure, its feet at `at`, facing the centre; their label and feet
## as _add_wrestler's.
func _add_print(e: Dictionary, at: Vector3, sign: float, slot: float) -> void:
	var f: Dictionary = _uk_facing(_uk_figs[e["id"]], -int(sign))
	var s := _scale(e)
	var head := _print_head(f, at, s * UK_SCALE)
	_head_heights.append((head.y - at.y) / s)
	labels.append(_label_for(e, head, s, sign, at, slot))
	feet.append([at, s, false])
	var stands := float(UkiyoePortrait.meta().get("wrestlers", {}).get(e["id"], {}).get("stands_cm", 0.0))
	_prints.append([f, at, s * UK_SCALE, {}, stands])


## Ukiyoe: a gyoji's figure (ukiyoe_crowd.gd gyoji_figures') at `at`, facing screen left (the
## name on the right, as _add_gyoji's), on the wrestlers' scale.
func _add_gyoji_print(f: Dictionary, at: Vector3, name: String) -> void:
	f = _uk_facing(f, -1).duplicate()
	f["centre"] = (f["img"] as Image).get_width() * 0.5     # the figure centred in the column, whatever its pose
	var head := _print_head(f, at, UK_SCALE)
	gyoji_top = maxf(gyoji_top, head.y + 1.1 * float(f["r"]) * UK_SCALE / _uk_px_m)
	labels.append([head, name, "", 1.0, 1.0, 0.0, at, CENTER_W])
	feet.append([at, 0.7, true])
	_prints.append([f, at, UK_SCALE, f, 0.0])


## A figure turned to face `dir` (+1 screen right, -1 left), mirrored if its chin points the
## other way (a near-frontal face is left as drawn).
func _uk_facing(f: Dictionary, dir: int) -> Dictionary:
	var off: float = (f["chin"] as Vector2).x
	if absf(off) < UK_FACING * Crowd.FIG_K or signf(off) == float(dir):
		return f
	var g := f.duplicate()
	var w := float((f["img"] as Image).get_width())
	var img: Image = (f["img"] as Image).duplicate()
	img.flip_x()
	g["img"] = img
	if f.get("mask") != null:
		var m: Image = (f["mask"] as Image).duplicate()
		m.flip_x()
		g["mask"] = m
	g["head"] = Vector2(w - f["head"].x, f["head"].y)
	g["chin"] = Vector2(-f["chin"].x, f["chin"].y)
	g["centre"] = w - float(f["centre"])
	return g


## The world point of a figure's head's centre, its feet at `at`, at scale `s`.
func _print_head(f: Dictionary, at: Vector3, s: float) -> Vector3:
	var h: Vector2 = f["head"]
	return at + Vector3((h.x - float(f["centre"])) / _uk_px_m * s, (float(f["ground"]) - h.y) / _uk_px_m * s, 0.0)


## Ukiyoe, once the camera is placed: every figure on the page, the rows further back first and,
## within a row, the taller poses (meta.json "stands_cm") behind the lower ones.
func _lay_prints() -> void:
	if _prints.is_empty():
		return
	_prints.sort_custom(func(a, b): return a[1].z < b[1].z if a[1].z != b[1].z else a[4] > b[4])
	var k := _px_per_m()
	var px1 := k * UK_SCALE / _uk_px_m
	for p in _prints:
		var f: Dictionary = p[0]
		var img: Image = f["img"]
		var s: float = p[2]
		var px := k * s / _uk_px_m         # page px per figure image px
		var foot := cam.unproject_position(p[1])
		var rect := Rect2(foot - Vector2(float(f["centre"]), float(f["ground"])) * px, Vector2(img.get_size()) * px)
		prints.add_child(_print_figure(f, rect, px, px1, p[3]))


## A figure printed on the page at `rect` (ukiyoe_figure.gdshader, lightly washed); `gy` a
## gyoji's figure: their rank's robe pattern on their robe (as ukiyoe_crowd.gd _print_figure).
## `px`: page px per figure px; `px1` the same at scale 1, which sets the one grain of the sheet.
func _print_figure(f: Dictionary, rect: Rect2, px: float, px1: float, gy: Dictionary) -> TextureRect:
	var img: Image = (f["img"] as Image).duplicate()
	img.generate_mipmaps()
	var r := TextureRect.new()
	r.texture = ImageTexture.create_from_image(img)
	r.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	r.stretch_mode = TextureRect.STRETCH_SCALE
	r.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	r.position = rect.position
	r.size = rect.size
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var fm := ShaderMaterial.new()
	fm.shader = load("res://ukiyoe_figure.gdshader")
	fm.set_shader_parameter("paper", Ink.PAPER)
	fm.set_shader_parameter("wash", UK_WASH.x)
	fm.set_shader_parameter("wash_grey", UK_WASH.y)
	fm.set_shader_parameter("print_px", rect.size)
	fm.set_shader_parameter("page_at", rect.position)
	fm.set_shader_parameter("print_u", Crowd.U * px1)
	fm.set_shader_parameter("seed", float(seed))
	fm.set_shader_parameter("regrade", Crowd.REGRADE)
	fm.set_shader_parameter("robe_span", f["box"])
	if f.get("mask") != null and not gy.is_empty():
		var lk := GyojiDress.look(gy["g"])
		if int(lk["pattern"]) > 0:
			var mask: Image = (f["mask"] as Image).duplicate()
			mask.generate_mipmaps()
			fm.set_shader_parameter("robe_mask", ImageTexture.create_from_image(mask))
			fm.set_shader_parameter("robe_pattern", int(lk["pattern"]))
			for key in ["pat_top", "pat_bottom", "pat_alt"]:
				fm.set_shader_parameter("robe_" + key, (lk[key] as Color).lerp(UkiyoePortrait.PY_PAPER, UkiyoePortrait.PATTERN_TO_PAPER))
			fm.set_shader_parameter("robe_cell", float(lk["cell"]))
			fm.set_shader_parameter("robe_stroke", float(lk["stroke"]))
			fm.set_shader_parameter("robe_seed", float(lk["seed"]))
			fm.set_shader_parameter("robe_px_m", float(f["px_m"]) * px)
	r.material = fm
	return r


## A wrestler's label (see `labels`), `alpha` its ink's opacity.
func _label_for(e: Dictionary, head: Vector3, s: float, sign: float, at: Vector3, slot: float, alpha := 1.0) -> Array:
	if english:
		return [head, str(e["shikona"]).to_upper(), _rank_en(e), s, sign, Data.strength(e), at, slot, alpha]
	return [head, e["kanji"], Data.rank_kanji(e), s, sign, 0.0, at, slot, alpha]


## One gyoji (a data/gyoji.json entry) standing at `at`, in the `slot`th pose.
func _add_gyoji(into: Node3D, at: Vector3, gy: Dictionary, name: String, slot := -1) -> void:
	var holder := Node3D.new()
	into.add_child(holder)
	var lk := GyojiDress.look(gy)     # their rank's robe pattern and gunbai rim
	var f = Figure.new()
	f.skin = lk["skin"]
	f.robe = lk["robe"]
	f.face_info = {"eyes": lk["eyes"], "mouth": lk["mouth"], "name": "gyoji"}
	holder.add_child(f)
	var poses := Rig.load_all(GyojiPoses.POSES)
	var kind: String = GyojiDress.BANZUKE_POSES[slot % 4] if slot >= 0 else "stand"
	if not poses.has(kind):
		kind = "stand"
	var p: PackedVector3Array = poses[kind]["p"]
	f.set_pose(p, poses[kind]["look"])
	f.dress(lk)
	# the gunbai in the right hand (gunbai.gdshader, as in replays, its paper outline off),
	# its face to the viewer, held as the pose holds it
	var g := GyojiDress.posed_gunbai(lk)
	f.add_child(g)
	var fan_top := GyojiDress.hold_gunbai(g, p, kind)
	# sized against the wrestlers (their mean head height at scale 1)
	var mean := 1.6
	if not _head_heights.is_empty():
		mean = _head_heights.reduce(func(a, b): return a + b, 0.0) / _head_heights.size()
	var gs := GYOJI_HEIGHT * mean / maxf((poses["stand"]["p"] as PackedVector3Array)[Rig.HEAD].y, 0.1)   # one size, whatever the pose
	holder.transform = Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * gs), at)
	var head: Vector3 = holder.transform * p[Rig.HEAD]
	gyoji_top = maxf(gyoji_top, maxf(head.y + 0.16 * gs, (holder.transform * fan_top).y))
	# the name on the side away from the gunbai (in the right hand: screen left)
	labels.append([head, name, "", gs, 1.0, 0.0, at, CENTER_W])
	feet.append([at, gs * 0.7, true])


# ---------------------------------------------------------------------- the page

func _build_page() -> void:
	# the figures' light, in their own world
	var env := WorldEnvironment.new()
	env.environment = Style.environment(true)
	fig_vp.add_child(env)
	var sun := Style.sun(-40.0, PRINT_SUN_YAW if inked else 25.0)
	sun.directional_shadow_max_distance = 200.0
	if inked:
		# no cast shadows: the two tones come from the light's angle alone. Hard
		# cast shadows banded the bodies in rings where their overlapping parts
		# (chest, belly rolls) meet, however the map was biased.
		sun.shadow_enabled = false
	fig_vp.add_child(sun)

	# the page: paper, (shadows,) the figures, grain, lettering
	var paper := ColorRect.new()
	paper.color = Ink.PAPER
	paper.size = Vector2(page_size)
	vp.add_child(paper)
	if not inked:
		shadows = Control.new()
		shadows.size = Vector2(page_size)
		shadows.draw.connect(_draw_shadows)
		vp.add_child(shadows)
	var figures := TextureRect.new()
	figures.texture = fig_vp.get_texture()
	figures.size = Vector2(page_size)
	if inked:
		var pm := ShaderMaterial.new()
		pm.shader = load("res://banzuke_print.gdshader")
		pm.set_shader_parameter("scale", page_size.x / 1800.0)
		figures.material = pm
	vp.add_child(figures)
	if mode == "ukiyoe":
		prints = Control.new()
		prints.size = Vector2(page_size)
		prints.mouse_filter = Control.MOUSE_FILTER_IGNORE
		vp.add_child(prints)
	var grain := ColorRect.new()
	grain.size = Vector2(page_size)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	gm.set_shader_parameter("grain", 0.05 if inked else 0.04)
	gm.set_shader_parameter("vignette", 0.0)
	grain.material = gm
	vp.add_child(grain)
	overlay = Control.new()
	overlay.size = Vector2(page_size)
	overlay.draw.connect(_draw_overlay)
	if inked:
		var ink := ShaderMaterial.new()
		ink.shader = load("res://banzuke_ink.gdshader")
		ink.set_shader_parameter("scale", page_size.x / 1800.0)
		overlay.material = ink
	vp.add_child(overlay)


## Inked: every toon-family material under `root` made hard two-tone (no soft
## ramp, hatching, grain or rim; shade PRINT_SHADE), outlines pulled toward the
## ink. They are Style's shared materials; nothing else in this scene uses them.
func _flatten(root: Node) -> void:
	var seen := {}
	var stack: Array[Node] = [root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		stack.append_array(n.get_children())
		if not n is GeometryInstance3D:
			continue
		var mats: Array = [n.material_override, n.material_overlay]
		if n is MeshInstance3D and n.mesh:
			for i in n.mesh.get_surface_count():
				mats.append(n.get_surface_override_material(i))
				mats.append(n.mesh.surface_get_material(i))
		for m in mats:
			while m is ShaderMaterial and not seen.has(m):
				seen[m] = true
				_flatten_material(m)
				m = m.next_pass


func _flatten_material(m: ShaderMaterial) -> void:
	if m.shader == null:
		return
	if m.shader.resource_path.ends_with("outline.gdshader") or m.shader.resource_path.ends_with("outline_through.gdshader"):
		var c: Color = m.get_shader_parameter("color")
		m.set_shader_parameter("color", c.lerp(Ink.INK, PRINT_OUTLINE))
		return
	var names := {}
	for u in m.shader.get_shader_uniform_list():
		names[u["name"]] = true
	var flat := {"softness": 0.004, "hatch": 0.0, "grain": 0.0, "rim": 0.0, "shadow_depth": 1.0, "shade": PRINT_SHADE}
	for key in flat:
		if names.has(key):
			m.set_shader_parameter(key, flat[key])


func _px_per_m() -> float:
	return page_size.y / cam.size


## Soft shadows on the paper under every pair of feet.
func _draw_shadows() -> void:
	if cam == null:
		return
	var k := _px_per_m()
	for f in feet:
		if (part == "frame" and not f[2]) or (part == "columns" and f[2]):
			continue
		var c := cam.unproject_position(f[0])
		shadows.draw_set_transform(c, 0.0, Vector2(1.0, 0.22))
		for j in 4:
			shadows.draw_circle(Vector2.ZERO, k * f[1] * (0.42 - j * 0.07), Color(Ink.INK, 0.05))
	shadows.draw_set_transform(Vector2.ZERO)


## Names by the heads, the side headings, the frame.
func _draw_overlay() -> void:
	if cam == null:
		return
	var k := _px_per_m()
	var W := float(page_size.x)
	var H := float(page_size.y)
	var u := W / 1800.0
	var m := W * 0.025
	var frame := Rect2(m, m, W - 2.0 * m, H - 2.0 * m)
	var line_y := cam.unproject_position(Vector3(0, top_y - HEAD_H * 0.08, 0)).y
	if part == "columns":
		pass
	elif inked:
		Ink.box(overlay, frame, Ink.INK, 7.0 * u, 1.2 * u, 1)
		Ink.box(overlay, frame.grow(-14.0 * u), Ink.INK, 2.0 * u, 1.0 * u, 2)
		Ink.rule(overlay, Vector2(m + 14.0 * u, line_y), Vector2(W - m - 14.0 * u, line_y), Ink.INK, 3.0 * u, u, 11)
		if not english:
			Ink.spatter(overlay, frame.grow(m * 0.5), SPATTERS, u, seed)
	else:
		overlay.draw_rect(frame, Ink.INK, false, 6.0 * u)
		overlay.draw_rect(frame.grow(-12.0 * u), Ink.INK, false, 2.0 * u)
		overlay.draw_line(Vector2(m + 12.0 * u, line_y), Vector2(W - m - 12.0 * u, line_y), Ink.INK, 3.0 * u)
	if english:
		_overlay_en(k, m + 14.0 * u, line_y)
		return
	# headings: 東 / 西 over their sides, 番付 over the gyoji
	var hy := cam.unproject_position(Vector3(0, top_y + HEAD_H * 0.4, 0)).y
	var hs := int(HEAD_H * 0.62 * k)
	if part != "columns":
		for side in side_x:
			var at := cam.unproject_position(Vector3(side_x[side], 0, 0))
			Ink.across(overlay, Data.SIDE_KANJI[side], Vector2(at.x, hy), hs, Ink.INK, 1.3)
		Ink.across(overlay, "番付", Vector2(W / 2.0, hy), int(hs * 0.7), Ink.INK, 1.0)
	for l in labels:
		if not _drawn_now(l[2] == ""):
			continue
		var s: float = l[3]
		var head := cam.unproject_position(l[0])
		var cw := NAME_W * s * k
		var x: float = head.x + float(l[4]) * NAME_OUT * s * k
		var text: String = l[1]
		var n := maxi(text.length(), 1)
		var top := head.y - 0.3 * s * k
		var name_h := cw * 1.08 * n
		var weight := 0.2 + (s - 1.0) * 4.0
		var a: float = l[8] if l.size() > 8 else 1.0
		Ink.vertical(overlay, text, Rect2(x - cw / 2.0, top, cw, name_h), Color(Ink.INK, a), weight, 0.95, 1.0)
		if l[2] != "":
			var rw := cw * 0.62
			var rank: String = l[2]
			Ink.vertical(overlay, rank, Rect2(x - rw / 2.0, top + name_h + cw * 0.15, rw, rw * 1.02 * rank.length()),
				Color(Ink.INK, 0.75 * a), 0.0, 0.95, 1.0)


# ---------------------------------------------------------------------- English

const EN_NAME_W := 0.15        # m (at scale 1), the shikona's column width: the size most names are written at
const EN_NAME_OUT := 0.40      # m, its middle out from the head
const EN_RANK_CAP := 0.13      # m, the rank's capitals under the feet (smaller if wider than the wrestler)
const EN_ICON := 0.95          # m, the host stable's icon (at most)
const EN_ARENA_W := 1.0        # m, the arena's stacked letters' column (at most)
const EN_GYOJI_STEP := 0.7     # the gyoji's spacing, of ROW_H
const EN_GYOJI_DROP := 0.1     # m the lowest gyoji stands below the bottom row's feet
const HEAD_BANZUKE := 0.5      # share of the heading's height BANZUKE N may take
const HEAD_ICONS := 0.2        # ... the row of every stable's icon over it
const HEAD_LEAVE := 0.17       # ... and BY YOUR LEAVE over that
const EN_ARENA_PAD := 14.0     # px (at 1800 across) inside the arena's box
const HEAD_MID := 0.3          # share of the heading's width kept for BY YOUR LEAVE / BANZUKE N at least
const HEAD_GAP := 5.0          # px (at 1800 across) between the heading's words and the frame / each other


## The heading, between the frame's sides and `head_top` / `head_bot` (page
## px), every word HEAD_GAP from what's around it by the ink it actually lays
## down: WEST and EAST as tall as the head, at its outer ends; BANZUKE N
## filling the room between them, on the bottom; BY YOUR LEAVE filling what's
## left above it. Then each shikona written down beside its head (letters
## stacked), the rank across under the feet, and the arena over the gyoji.
func _overlay_en(k: float, head_top: float, head_bot: float) -> void:
	var W := float(page_size.x)
	var u := W / 1800.0
	var gap := HEAD_GAP * u
	var m := W * 0.025 + 14.0 * u           # the inner frame line
	var box := Rect2(m + gap, head_top + gap, W - 2.0 * (m + gap), head_bot - head_top - 2.0 * gap)
	if part != "columns":
		_heading_en(box, gap, k, head_bot)
	var written: Array = []        # each wrestler's shikona: the ink's rect on the page
	for l in labels:
		if not _drawn_now(l[2] == ""):
			continue
		_label_en(l, k, written)
	if inked and part != "frame":
		_name_spatters(written)


## Whether a label (a gyoji's, or a wrestler's) is drawn in the current part.
func _drawn_now(gyoji: bool) -> bool:
	return part == "all" or (part == "frame") == gyoji


## WEST / EAST, BY YOUR LEAVE, the stables, BANZUKE N, and the arena.
func _heading_en(box: Rect2, gap: float, k: float, head_bot: float) -> void:
	var big := _bold(EN_HEAD_BOLD)
	var west := _fit_ink(big, "WEST", Vector2(INF, box.size.y))
	var east := _fit_ink(big, "EAST", Vector2(INF, box.size.y))
	# full height, condensed if need be so BANZUKE N keeps HEAD_MID of the width
	var side_w := box.size.x * (1.0 - HEAD_MID) / 2.0 - gap
	var wr := _place_ink(west, Vector2(box.position.x, box.position.y), Vector2(0, 0), side_w)
	var er := _place_ink(east, Vector2(box.end.x, box.position.y), Vector2(1, 0), side_w)
	var mid := Rect2(wr.end.x + gap, box.position.y, er.position.x - wr.end.x - 2.0 * gap, box.size.y)
	# BY YOUR LEAVE / every stable's icon / BANZUKE N, as a block centred in the middle
	var l1 := _fit_ink(_bold(EN_HEAD_BOLD * 0.4), "BY YOUR LEAVE", Vector2(mid.size.x, mid.size.y * HEAD_LEAVE))
	var side := _stable_side(Vector2(mid.size.x, mid.size.y * HEAD_ICONS))
	var l2 := _fit_ink(big, "BANZUKE %d" % basho, Vector2(mid.size.x, mid.size.y * HEAD_BANZUKE))
	var h1: float = (l1[3] as Rect2).size.y
	var h2: float = (l2[3] as Rect2).size.y
	var space := minf(gap * 2.0, (mid.size.y - h1 - side - h2) / 2.0)
	var y := mid.get_center().y - (h1 + side + h2 + 2.0 * space) / 2.0
	_place_ink(l1, Vector2(mid.get_center().x, y), Vector2(0.5, 0))
	y += h1 + space
	_stable_row(Vector2(mid.get_center().x, y), side)
	y += side + space
	_place_ink(l2, Vector2(mid.get_center().x, y), Vector2(0.5, 0))
	_arena_en(k, head_bot)


## One label: a shikona down beside the head and, a wrestler's, the rank
## across under the feet (its ink rect added to `written`).
func _label_en(l: Array, k: float, written: Array) -> void:
	var s: float = l[3]
	var head := cam.unproject_position(l[0])
	var foot := cam.unproject_position(l[6])
	var cw := EN_NAME_W * s * k
	var x: float = head.x + float(l[4]) * EN_NAME_OUT * s * k
	var top := head.y - 0.12 * s * k
	var gyoji: bool = l[2] == ""
	var ink := Color(Ink.INK, l[8] if l.size() > 8 else 1.0)
	if not gyoji:
		# as Ink.vertical lays it: cells 0.82 of a letter 1.05 x the column, squashed to fit
		var used := minf(str(l[1]).length() * cw * 1.05 * 0.82, foot.y - top)
		written.append(Rect2(x - cw / 2.0, top, cw, used))
	var bot: float = foot.y - (0.15 * s * k if gyoji else 0.0)   # gyoji: clear of the next one's name
	Ink.vertical(overlay, l[1], Rect2(x - cw / 2.0, top, cw, bot - top), ink, 0.0, 1.05, 1.0, 0.0,
		-0.18, false, _bold(EN_GYOJI_BOLD if gyoji else EN_NAME_BOLD))
	if not gyoji:
		var f := _bold(lerpf(EN_RANK_BOLD.x, EN_RANK_BOLD.y, l[5]))
		var px := _fit_px(f, l[2], EN_RANK_CAP * s * k, float(l[7]) * k * 0.9)
		Ink.across(overlay, l[2], foot + Vector2(0, 0.17 * s * k + _cap_drop(f, px)), px, ink, 0.0, f)


## Inked: the spatters flicked off the brush as names were written: SPATTERS
## names (seeded), each with one spatter landing on or just beside a letter.
func _name_spatters(written: Array) -> void:
	if written.is_empty():
		return
	var u := page_size.x / 1800.0
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var order := range(written.size())
	for i in range(order.size() - 1, 0, -1):     # seeded shuffle: no name twice
		var j := rng.randi_range(0, i)
		var t = order[i]
		order[i] = order[j]
		order[j] = t
	for i in mini(SPATTERS, order.size()):
		var r: Rect2 = written[order[i]]
		var at := Vector2(r.get_center().x + rng.randf_range(-0.7, 0.7) * r.size.x, r.position.y + rng.randf() * r.size.y)
		var area := Rect2(at - Vector2(r.size.x, r.size.x) * 0.25, Vector2(r.size.x, r.size.x) * 0.5)
		Ink.spatter(overlay, area, 1, u, seed * 1000 + i)


## The side of each icon in a row of every stable's (by id) fitting `fit` (px).
func _stable_side(fit: Vector2) -> float:
	var n := maxi(Data.load_stables().size(), 1)
	return minf(fit.y, fit.x / (n + (n - 1) * 0.4))


## That row, `side` px icons 0.4 of one apart, its top centred on `at`.
func _stable_row(at: Vector2, side: float) -> void:
	var stables := Data.load_stables()
	var g := side * 0.4
	var x := at.x - (side * stables.size() + g * (stables.size() - 1)) / 2.0
	for st in stables:
		var icon := Ink.stable_icon(str(st.get("id", "")))
		if icon:
			overlay.draw_texture_rect(icon, Rect2(x, at.y, side, side), false, Ink.INK)
		x += side + g


## The hosting stable's icon over its arena's name, the letters stacked, filling
## the centre column from the heading's rule at `y0` (page px) down to the gyoji,
## in a ruled box hanging from that rule.
func _arena_en(k: float, y0: float) -> void:
	var W := float(page_size.x)
	var u := W / 1800.0
	var gap := 12.0 * u
	var pad := EN_ARENA_PAD * u
	var bottom := cam.unproject_position(Vector3(0, gyoji_top, 0)).y - gap
	var bw := maxf(EN_ICON, EN_ARENA_W) * k + 2.0 * pad
	Ink.box(overlay, Rect2(W / 2.0 - bw / 2.0, y0, bw, bottom - y0), Ink.INK, 3.0 * u, u, 17)
	bottom -= pad
	var icon := Ink.stable_icon(str(host.get("id", "")))
	var y := y0 + pad
	if icon:
		var side := EN_ICON * k
		overlay.draw_texture_rect(icon, Rect2(W / 2.0 - side / 2.0, y, side, side), false, Ink.INK)
		y += side + gap
	var text := str(host.get("arena", "")).to_upper()
	var n := maxi(text.length(), 1)
	# letters as big as fill the height (Ink.vertical: a cell is 0.82 of a
	# letter's 1.05 x the column), no wider than EN_ARENA_W; spread if capped
	var h := bottom - y
	var cw := minf(h / (n * 0.82 * 1.05), EN_ARENA_W * k)
	Ink.vertical(overlay, text, Rect2(W / 2.0 - cw / 2.0, y, cw, h), Ink.INK, 0.0, 1.05, 1.0, 0.0, -0.18, true,
		_bold(EN_HEAD_BOLD * 0.75))


## `text` in `face` sized so the ink it lays down fills `fit` (px; INF: no
## limit that way) as far as it may: [face, text, px, ink rect at that px
## relative to the drawing origin (left end of the baseline)].
func _fit_ink(face: Font, text: String, fit: Vector2) -> Array:
	var ref := 200
	var r := _ink_rect(face, text, ref)
	var k := minf(fit.x / r.size.x if fit.x < INF else INF, fit.y / r.size.y)
	var px := maxi(int(ref * k), 6)
	return [face, text, px, _ink_rect(face, text, px)]


## Draw a _fit_ink result with its ink's `anchor` (0..1 across its rect) at
## `at`, condensed across if its ink would be wider than `max_w`; returns the
## ink's rect on the page.
func _place_ink(f: Array, at: Vector2, anchor: Vector2, max_w := INF) -> Rect2:
	var r: Rect2 = f[3]
	var sx := minf(1.0, max_w / r.size.x)
	var ink := Rect2(at - Vector2(r.size.x * sx, r.size.y) * anchor, Vector2(r.size.x * sx, r.size.y))
	var origin := ink.position - Vector2(r.position.x * sx, r.position.y)
	overlay.draw_set_transform(origin, 0.0, Vector2(sx, 1.0))
	overlay.draw_string(f[0], Vector2.ZERO, f[1], HORIZONTAL_ALIGNMENT_LEFT, -1, f[2], Ink.INK)
	overlay.draw_set_transform(Vector2.ZERO)
	return ink


## The rect of ink `text` lays down in `face` at `px`, relative to the left end
## of its baseline (from the rasterised glyphs' own bounds).
func _ink_rect(face: Font, text: String, px: int) -> Rect2:
	var ts := TextServerManager.get_primary_interface()
	var rid: RID = face.get_rids()[0]
	var size := Vector2i(px, 0)
	var x := 0.0
	var out := Rect2()
	var first := true
	for i in text.length():
		var c := text.unicode_at(i)
		var adv := face.get_char_size(c, px).x       # also rasterises the glyph
		var g := ts.font_get_glyph_index(rid, px, c, 0)
		ts.font_render_glyph(rid, size, g)
		var gs := ts.font_get_glyph_size(rid, size, g)
		if gs.x > 0.0 and gs.y > 0.0:
			var gr := Rect2(Vector2(x, 0) + ts.font_get_glyph_offset(rid, size, g), gs)
			out = gr if first else out.merge(gr)
			first = false
		x += adv
	if first:
		return Rect2(0, -px * 0.7, maxf(x, 1.0), px * 0.7)
	return out


## The size `face` writes `text` at for capitals `cap` px tall, made smaller if
## it would run wider than `max_w`.
func _fit_px(face: Font, text: String, cap: float, max_w: float) -> int:
	var px := maxi(int(cap / Ink.cap_height(face)), 6)
	var w := face.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, px).x
	if w > max_w:
		px = maxi(int(px * max_w / w), 6)
	return px


## Ink.across centres a line's em box; this moves the capitals' middle onto the point.
func _cap_drop(face: Font, px: int) -> float:
	var em_mid := (face.get_ascent(px) - face.get_descent(px)) / 2.0
	return Ink.cap_height(face) * px / 2.0 - em_mid


func _rank_en(e: Dictionary) -> String:
	var g := str(e["group"]).to_upper()
	return "%s %d" % [g, int(e["num"])] if e["group"] == "maegashira" else g


## The Latin face (the brush face's capitals) emboldened by `b`.
func _bold(b: float) -> Font:
	var key := snappedf(b, 0.05)
	if not _faces.has(key):
		var fv := FontVariation.new()
		fv.base_font = Ink.FONT
		fv.variation_embolden = key
		_faces[key] = fv
	return _faces[key]
