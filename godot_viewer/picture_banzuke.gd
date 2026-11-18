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
## The centre column: four gyoji facing straight out, top to bottom, each dressed
## in the colours of one of the top four wrestlers' kesho (their skin and robe
## are that wrestler's kesho ink and apron: Style.gyoji_skin / gyoji_robe of the
## wrestler's skin) and named after them (banzuke_data.gyoji_names), gunbai in hand.
##
## It is drawn with an orthographic camera into its own viewport at --size; the
## rows stand at different depths (lower rows nearer) only so one row's shadows
## fall behind the next instead of on it. The bodies are the roster's
## (data/museum_bodies.json), posed as in the dohyo-iri (makuuchi_dohyo_iri.gd).
##
##   godot --path godot_viewer res://picture_banzuke.tscn -- [--shot=/abs/out.png]
##       [--size=1800x2400] [--seed=N] [--titles=Y,O]
##
## --seed / --titles as text_banzuke.gd (a made-up order while no basho has run).

const Data = preload("res://banzuke_data.gd")
const Ink = preload("res://banzuke_ink.gd")
const Style = preload("res://style.gd")
const Posed = preload("res://posed_wrestler.gd")
const Kesho = preload("res://kesho_mawashi.gd")
const Figure = preload("res://announcer_figure.gd")
const Rig = preload("res://announcer_rig.gd")
const GyojiPoses = preload("res://announcer_poses.gd")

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
const GYOJI_SCALE := 1.15
const GUNBAI_SIZE := 0.5       # m
const GUNBAI_GRIP := 0.31      # share of the art from its centre down to the grip (gyoji.gd)
## Hands low on the back of the belt (makuuchi_dohyo_iri.gd).
const HANDS_BEHIND := {
	"hand_l": ["self", "mawashi", 142.0, -0.45, 0.07],
	"hand_r": ["self", "mawashi", -142.0, -0.45, 0.07],
}

var page_size := Vector2i(1800, 2400)
var vp: SubViewport
var cam: Camera3D
var overlay: Control
var shadows: Control
var labels: Array = []         # [world point at the head, name, rank, scale, side (+1 east / -1 west / 0)]
var feet: Array = []           # [world point, scale]
var top_y := 0.0
var side_x := {}               # "east" / "west" -> middle of that side (m)
var shot := ""
var _frames := 0


func _ready() -> void:
	var seed := 1
	var titles := [0, 0]
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--size="):
			var p := arg.substr(7).split("x")
			page_size = Vector2i(int(p[0]), int(p[1]))
		elif arg.begins_with("--seed="):
			seed = int(arg.substr(7))
		elif arg.begins_with("--titles="):
			var p := arg.substr(9).split(",")
			titles = [int(p[0]), int(p[1]) if p.size() > 1 else 0]
	var path := ProjectSettings.globalize_path("res://").path_join("../data/museum_bodies.json").simplify_path()
	var bodies: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))["wrestlers"]
	var entries := Data.entries(seed, titles, bodies.keys())

	var bg := ColorRect.new()
	bg.color = Color("3b3637")
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	vp = SubViewport.new()
	vp.size = page_size
	vp.own_world_3d = true
	vp.msaa_3d = Viewport.MSAA_4X
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	_build_page()
	var world := Node3D.new()
	vp.add_child(world)

	# the two sides, row by row
	var sides := Data.sides(entries)
	var rows_h := {}
	var split := {"east": _first_row(sides["east"]), "west": _first_row(sides["west"])}
	var n_rows := 1 + ceili(maxf(sides["east"].size() - split["east"], sides["west"].size() - split["west"]) / float(PER_ROW))
	for side in ["east", "west"]:
		rows_h[side] = _lay_side(world, sides[side], side, bodies, split[side], n_rows)
	var height := maxf(rows_h["east"], rows_h["west"])
	# the gyoji down the middle, spread over the same height
	var top4 := entries.slice(0, 4)
	var names := Data.gyoji_names(top4)
	var step := height / maxi(top4.size(), 1)
	for i in top4.size():
		var e: Dictionary = top4[i]
		var y := -step * (i + 1) + (step - ROW_H) * 0.5
		_add_gyoji(world, Vector3(0.0, y, i * ROW_DEPTH), bodies[e["id"]], names[i], i)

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
	vp.add_child(cam)
	cam.current = true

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
	shadows.queue_redraw()
	if shot != "" and _frames == 8:
		vp.get_texture().get_image().save_png(shot)
		get_tree().quit()


# ---------------------------------------------------------------------- figures

## How many of a side stand in the first row: its sanyaku, made up to FIRST_ROW
## with the top maegashira when there are fewer.
func _first_row(list: Array) -> int:
	var n := 0
	for e in list:
		n += 1 if e["group"] != "maegashira" else 0
	return mini(maxi(n, FIRST_ROW), list.size())


## One side: the first `first` in the top row, the rest dealt over the other
## rows (`n_rows` in all, the same both sides), fuller rows first; each row
## spread evenly across SIDE_W, the highest rank at the outer edge. Returns the
## height the rows take (m).
func _lay_side(world: Node3D, list: Array, side: String, bodies: Dictionary, first: int, n_rows: int) -> float:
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
		var gap := (SIDE_W - total) / row.size()
		var x := outer
		for e in row:
			var wslot := SLOT * _scale(e) + gap
			x -= sign * wslot / 2.0
			_add_wrestler(world, e, bodies[e["id"]], Vector3(x, y, k * ROW_DEPTH), sign)
			x -= sign * wslot / 2.0
	return -y


func _scale(e: Dictionary) -> float:
	var s: float = SCALE[e["group"]]
	if e["group"] == "maegashira":
		s -= MAE_STEP * (int(e["num"]) - 1)
	return s


func _add_wrestler(world: Node3D, e: Dictionary, entry: Dictionary, at: Vector3, sign: float) -> void:
	var geoms: Array = []
	for g in entry["geoms"]:
		geoms.append((g as Dictionary).duplicate(true))
	var data := {"geoms": geoms}
	Style.recolor(data)
	var look: Dictionary = data["looks"]["a_"]
	var holder := Node3D.new()
	world.add_child(holder)
	var w = Posed.new()
	w.build(entry, "a_", geoms)
	holder.add_child(w)
	# facing the viewer (+z), turned toward the centre
	w.place({"at": Vector2.ZERO, "yaw": -90.0 - sign * TURN, "reach": HANDS_BEHIND,
		"pole_hand_l": Vector3(-1.0, -0.35, 0.45), "pole_hand_r": Vector3(-1.0, -0.35, -0.45)})
	w.reach(null)
	var skin: Color = look["skin"]
	var k = Kesho.new()
	# fitted standing on y = 0 (it measures the hem from there), then moved
	k.fit(w, look["belt"], Style.gyoji_robe([skin]), Style.gyoji_skin([skin]), e["kanji"])
	var s := _scale(e)
	holder.transform = Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * s), at)
	var head: Node3D = w.parts["head"]
	labels.append([head.global_position, e["kanji"], Data.rank_kanji(e), s, sign])
	feet.append([at, s])


func _add_gyoji(world: Node3D, at: Vector3, entry: Dictionary, name: String, i: int) -> void:
	var geoms: Array = []
	for g in entry["geoms"]:
		geoms.append((g as Dictionary).duplicate(true))
	var data := {"geoms": geoms}
	Style.recolor(data)
	var look: Dictionary = data["looks"]["a_"]
	var skin: Color = look["skin"]
	var holder := Node3D.new()
	world.add_child(holder)
	var f = Figure.new()
	f.skin = Style.gyoji_skin([skin])
	f.robe = Style.gyoji_robe([skin])
	holder.add_child(f)
	var poses := Rig.load_all(GyojiPoses.POSES)
	var p: PackedVector3Array = poses["stand"]["p"]
	f.set_pose(p)
	# the gunbai upright in the right hand, in the wrestler's mawashi colour
	var g := Sprite3D.new()
	var tex_path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/gunbai.png").simplify_path()
	var img := Image.load_from_file(tex_path)
	img.fix_alpha_edges()
	g.texture = ImageTexture.create_from_image(img)
	g.pixel_size = GUNBAI_SIZE / img.get_width()
	g.modulate = (look["belt"] as Color).lightened(0.15)
	g.shaded = false
	g.double_sided = true
	g.alpha_cut = SpriteBase3D.ALPHA_CUT_DISCARD
	g.position = p[Rig.HAND_R] + Vector3(-0.02, GUNBAI_SIZE * GUNBAI_GRIP, 0.05)
	f.add_child(g)
	holder.transform = Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * GYOJI_SCALE), at)
	var head: Vector3 = holder.transform * p[Rig.HEAD]
	# the name on the side away from the gunbai (in the right hand: screen left)
	labels.append([head, name, "", GYOJI_SCALE * 0.85, 1.0])
	feet.append([at, GYOJI_SCALE * 0.7])


# ---------------------------------------------------------------------- the page

func _build_page() -> void:
	var paper_layer := CanvasLayer.new()
	paper_layer.layer = -1
	vp.add_child(paper_layer)
	var paper := ColorRect.new()
	paper.color = Ink.PAPER
	paper.size = Vector2(page_size)
	paper_layer.add_child(paper)
	shadows = Control.new()
	shadows.size = Vector2(page_size)
	shadows.draw.connect(_draw_shadows)
	paper_layer.add_child(shadows)
	var env := WorldEnvironment.new()
	env.environment = Style.environment(true)
	env.environment.background_mode = Environment.BG_CANVAS
	env.environment.background_canvas_max_layer = -1
	vp.add_child(env)
	var sun := Style.sun(-40.0, 25.0)
	sun.directional_shadow_max_distance = 200.0
	vp.add_child(sun)
	var top := CanvasLayer.new()
	top.layer = 1
	vp.add_child(top)
	var grain := ColorRect.new()
	grain.size = Vector2(page_size)
	grain.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	gm.set_shader_parameter("grain", 0.04)
	gm.set_shader_parameter("vignette", 0.0)
	grain.material = gm
	top.add_child(grain)
	overlay = Control.new()
	overlay.size = Vector2(page_size)
	overlay.draw.connect(_draw_overlay)
	top.add_child(overlay)


func _px_per_m() -> float:
	return page_size.y / cam.size


## Soft shadows on the paper under every pair of feet.
func _draw_shadows() -> void:
	if cam == null:
		return
	var k := _px_per_m()
	for f in feet:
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
	overlay.draw_rect(Rect2(m, m, W - 2.0 * m, H - 2.0 * m), Ink.INK, false, 6.0 * u)
	overlay.draw_rect(Rect2(m, m, W - 2.0 * m, H - 2.0 * m).grow(-12.0 * u), Ink.INK, false, 2.0 * u)
	# headings: 東 / 西 over their sides, 番付 over the gyoji
	var hy := cam.unproject_position(Vector3(0, top_y + HEAD_H * 0.4, 0)).y
	var hs := int(HEAD_H * 0.62 * k)
	for side in side_x:
		var at := cam.unproject_position(Vector3(side_x[side], 0, 0))
		Ink.across(overlay, Data.SIDE_KANJI[side], Vector2(at.x, hy), hs, Ink.INK, 1.3)
	Ink.across(overlay, "番付", Vector2(W / 2.0, hy), int(hs * 0.7), Ink.INK, 1.0)
	var line_y := cam.unproject_position(Vector3(0, top_y - HEAD_H * 0.08, 0)).y
	overlay.draw_line(Vector2(m + 12.0 * u, line_y), Vector2(W - m - 12.0 * u, line_y), Ink.INK, 3.0 * u)
	for l in labels:
		var s: float = l[3]
		var head := cam.unproject_position(l[0])
		var cw := NAME_W * s * k
		var x: float = head.x + float(l[4]) * NAME_OUT * s * k
		var text: String = l[1]
		var n := maxi(text.length(), 1)
		var top := head.y - 0.3 * s * k
		var name_h := cw * 1.08 * n
		var weight := 0.2 + (s - 1.0) * 4.0
		Ink.vertical(overlay, text, Rect2(x - cw / 2.0, top, cw, name_h), Ink.INK, weight, 0.95, 1.0)
		if l[2] != "":
			var rw := cw * 0.62
			var rank: String = l[2]
			Ink.vertical(overlay, rank, Rect2(x - rw / 2.0, top + name_h + cw * 0.15, rw, rw * 1.02 * rank.length()),
				Color(Ink.INK, 0.75), 0.0, 0.95, 1.0)
