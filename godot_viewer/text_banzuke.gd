extends Control
## The text banzuke: every wrestler's shikona in kanji on one printed sheet, in
## the manner of the real one (Negishi-style lettering, here the viewer's brush
## face). Ranks are told by place, size and weight, not labels:
##
##   * East is the right half, West the left; each side starts at its outer edge
##     with its top rank and works in toward the centre (read right to left on
##     the East side, as Japanese is written).
##   * Three tiers (TIERS): the sanyaku and the upper maegashira at the top,
##     each tier below shorter and with more, narrower columns, so the lettering
##     shrinks down the banzuke as it does through a real one's divisions.
##   * Within a tier a column's width goes with its rank (yokozuna widest, then
##     ozeki, sekiwake, komusubi, maegashira a little narrower each place down),
##     and so do its characters' size and stroke weight (banzuke_ink.gd).
##   * Each column, top down: the stable (where a real banzuke has the
##     birthplace; data/kanji.json "stables"), the rank (横綱, 大関, 関脇, 小結;
##     the first maegashira of a tier 前頭, the rest 同, "the same"), and the
##     shikona filling the rest, stretched or squashed to fit.
##   * The centre column: 蒙御免 above; the four gyoji (banzuke_data.gyoji_names)
##     in the top tier, 番付 and the basho in the middle, 千穐万歳大々叶 at the foot.
##   * Printed by hand: lettering and rules go through banzuke_ink.gdshader (ink
##     thinning in broad patches, paper specks, rough edges), the rules wobble a
##     little, and a few ink spatters land on the sheet (seeded by --seed).
##
## English (text_banzuke_en.tscn sets `english`): the same sheet with the
## shikona, stables, ranks and centre words in English capitals, in a Latin
## display face (--font=PATH, else EN_FONT). Higher ranks differ from lower far
## more than in the kanji sheet: each rank's strength (_strength, 1 yokozuna ..
## 0 the last maegashira) sets the face's weight axis if it has one ("wght"),
## else its emboldening from EN_THIN to EN_HEAVY. --layout=stacked (letters
## upright one under another, as kanji are) or rotated (turned a quarter, read
## top to bottom like a book's spine). The maegashira after the first in a tier
## have a ditto mark for their rank.
##
## The ranks come from banzuke_data.gd (data/banzuke.json, else the wrestler
## files, else a seeded order).
##
##   godot --path godot_viewer res://text_banzuke.tscn -- [--shot=/abs/out.png]
##       [--size=1800x2400] [--seed=N] [--titles=Y,O] [--font=/abs/face.ttf] [--layout=stacked|rotated]
##
## --titles gives the top of a made-up order (no basho run yet) Y yokozuna and
## O ozeki. The sheet is drawn at --size in its own viewport and shown fitted to
## the window; --shot saves it at that size and quits.

const Data = preload("res://banzuke_data.gd")
const Ink = preload("res://banzuke_ink.gd")

## Each tier: [share of a side's wrestlers down to its end, share of the body's height].
const TIERS := [[0.29, 0.38], [0.62, 0.33], [1.0, 0.29]]
const CENTER_W := 0.13         # of the frame's width
const STABLE_H := 0.13         # of a column's height: the stable ...
const RANK_H := 0.17           # ... the rank, and the name below
## Column weight per rank group (width, size and stroke all follow it); a
## maegashira loses MAE_STEP per place down.
const WEIGHT := {"yokozuna": 1.5, "ozeki": 1.38, "sekiwake": 1.24, "komusubi": 1.16, "maegashira": 1.0}
const MAE_STEP := 0.012
const EN_FONT := "res://fonts/YujiSyuku-Regular.ttf"
const EN_THIN := -0.3          # emboldening of the weakest rank (faces with no weight axis) ...
const EN_HEAVY := 1.6          # ... and the strongest
const EN_WEIGHT := Vector2(100, 900)   # the weight axis's range used, within the face's own
const SPATTERS := 9            # ink spatters over the sheet (banzuke_ink.spatter)

var page_size := Vector2i(1800, 2400)
var vp: SubViewport
var page: Control
var entries: Array = []
var sides := {}
var basho := 0
var shot := ""
var _frames := 0
var seed := 1
@export var english := false
var layout := "stacked"
var en_font: Font
var _wght := Vector2.ZERO      # the face's weight axis (min, max), or zero
var _faces := {}


func _ready() -> void:
	var titles := [0, 0]
	var font_path := EN_FONT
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
		elif arg.begins_with("--font="):
			font_path = arg.substr(7)
		elif arg.begins_with("--layout="):
			layout = arg.substr(9)
		elif arg == "--english":
			english = true
	if english:
		_load_font(font_path)
	entries = Data.entries(seed, titles)
	sides = Data.sides(entries)
	var b = Data._json(Data.data_dir().path_join("banzuke.json"))
	basho = int(b.get("basho", 0)) if b is Dictionary else 0

	var bg := ColorRect.new()
	bg.color = Color("3b3637")
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	vp = SubViewport.new()
	vp.size = page_size
	vp.disable_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	var paper := ColorRect.new()
	paper.color = Ink.PAPER
	paper.size = Vector2(page_size)
	vp.add_child(paper)
	var grain := ColorRect.new()
	grain.size = Vector2(page_size)
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	gm.set_shader_parameter("grain", 0.05)
	gm.set_shader_parameter("vignette", 0.0)
	grain.material = gm
	vp.add_child(grain)
	page = Control.new()
	page.size = Vector2(page_size)
	page.draw.connect(_draw_page)
	var ink := ShaderMaterial.new()
	ink.shader = load("res://banzuke_ink.gdshader")
	ink.set_shader_parameter("scale", page_size.x / 1800.0)
	page.material = ink
	vp.add_child(page)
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
	if shot != "" and _frames == 4:
		vp.get_texture().get_image().save_png(shot)
		get_tree().quit()


# ---------------------------------------------------------------------- the sheet

func _draw_page() -> void:
	var W := float(page_size.x)
	var H := float(page_size.y)
	var u := W / 1800.0                       # line widths and gaps scale with the sheet
	var m := W * 0.035
	var frame := Rect2(m, m, W - 2.0 * m, H - 2.0 * m)
	Ink.box(page, frame, Ink.INK, 7.0 * u, 1.2 * u, 1)
	var inner := frame.grow(-14.0 * u)
	Ink.box(page, inner, Ink.INK, 2.0 * u, 1.0 * u, 2)

	var head_h := inner.size.y * 0.085
	var body := Rect2(inner.position + Vector2(0, head_h), Vector2(inner.size.x, inner.size.y - head_h))
	var cw := inner.size.x * CENTER_W
	var half := (inner.size.x - cw) / 2.0
	var west := Rect2(body.position, Vector2(half, body.size.y))
	var center := Rect2(body.position + Vector2(half, 0), Vector2(cw, body.size.y))
	var east := Rect2(body.position + Vector2(half + cw, 0), Vector2(half, body.size.y))

	# the head: 西 and 東 over their halves, 蒙御免 over the centre
	Ink.rule(page, Vector2(inner.position.x, body.position.y), Vector2(inner.end.x, body.position.y), Ink.INK, 3.0 * u, u, 11)
	var hp := int(head_h * 0.78)
	if english:
		var big := _face(1.0)
		var hpx := int(head_h * 0.62 / Ink.cap_height(big))
		Ink.across(page, "EAST", Vector2(east.end.x - east.size.x * 0.22, inner.position.y + head_h * 0.5), hpx, Ink.INK, 0.0, big, east.size.x * 0.4)
		Ink.across(page, "WEST", Vector2(west.position.x + west.size.x * 0.22, inner.position.y + head_h * 0.5), hpx, Ink.INK, 0.0, big, west.size.x * 0.4)
		Ink.across(page, "BY YOUR LEAVE", Vector2(center.get_center().x, inner.position.y + head_h * 0.5), int(hpx * 0.45), Ink.INK, 0.0, _face(0.6), east.size.x * 0.7)
	else:
		_head_ja(east, west, center, inner, head_h, hp)
	_body(inner, body, center, east, west, frame, m, u)


func _head_ja(east: Rect2, west: Rect2, center: Rect2, inner: Rect2, head_h: float, hp: int) -> void:
	Ink.vertical(page, "東", Rect2(east.end.x - head_h * 1.05, inner.position.y, head_h, head_h), Ink.INK, 1.4, 0.8, 1.0)
	Ink.vertical(page, "西", Rect2(west.position.x + head_h * 0.05, inner.position.y, head_h, head_h), Ink.INK, 1.4, 0.8, 1.0)
	Ink.across(page, "蒙御免", Vector2(center.get_center().x, inner.position.y + head_h * 0.5), int(hp * 0.62), Ink.INK, 1.0)


func _body(inner: Rect2, body: Rect2, center: Rect2, east: Rect2, west: Rect2, frame: Rect2, m: float, u: float) -> void:

	var ys := [body.position.y]
	for t in TIERS:
		ys.append(ys[-1] + body.size.y * t[1])
	for k in range(1, TIERS.size()):
		for r in [west, east]:
			Ink.rule(page, Vector2(r.position.x, ys[k]), Vector2(r.end.x, ys[k]), Ink.INK, 3.0 * u, u, 20 + k * 2 + int(r.position.x > center.position.x))
	Ink.rule(page, center.position, Vector2(center.position.x, center.end.y), Ink.INK, 3.0 * u, u, 31)
	Ink.rule(page, Vector2(center.end.x, center.position.y), center.end, Ink.INK, 3.0 * u, u, 32)

	var pad := 10.0 * u
	for side in ["east", "west"]:
		var r: Rect2 = east if side == "east" else west
		var list: Array = sides[side]
		var start := 0
		for k in TIERS.size():
			var end := list.size() if k == TIERS.size() - 1 else roundi(list.size() * TIERS[k][0])
			var tr := Rect2(r.position.x + pad, ys[k] + pad, r.size.x - 2.0 * pad, ys[k + 1] - ys[k] - 2.0 * pad)
			_columns(list.slice(start, end), tr, side == "east")
			start = end
	_center(center, ys, u)
	Ink.spatter(page, frame.grow(m * 0.5), SPATTERS, u, seed)


## One tier of one side: columns from the outer edge in, widths by rank weight.
func _columns(list: Array, r: Rect2, from_right: bool) -> void:
	if list.is_empty():
		return
	var weights: Array = list.map(func(e): return _weight(e))
	var total: float = weights.reduce(func(a, b): return a + b, 0.0)
	var x := r.end.x if from_right else r.position.x
	var mae_seen := false
	for i in list.size():
		var e: Dictionary = list[i]
		var w: float = r.size.x * weights[i] / total
		var col := Rect2(x - w if from_right else x, r.position.y, w, r.size.y)
		x += -w if from_right else w
		var rank := Data.rank_kanji(e, false)
		if english:
			rank = str(e["group"]).to_upper()
		if e["group"] == "maegashira":
			if mae_seen:
				rank = '"' if english else "同"
			mae_seen = true
		if english:
			_column_en(e, col, rank)
		else:
			_column(e, col, weights[i], rank)


func _weight(e: Dictionary) -> float:
	var w: float = WEIGHT[e["group"]]
	if e["group"] == "maegashira":
		w -= MAE_STEP * (int(e["num"]) - 1)
	return w


## One wrestler's column: stable, rank, shikona.
func _column(e: Dictionary, col: Rect2, weight: float, rank: String) -> void:
	var h := col.size.y
	var y := col.position.y
	var stroke := 0.1 + (weight - 0.8) * 1.4     # heavier for the higher ranks
	var stable_r := Rect2(col.position.x + col.size.x * 0.27, y, col.size.x * 0.46, h * STABLE_H)
	Ink.vertical(page, e["stable"], stable_r, Ink.INK, -0.1, 0.92, 1.0, 0.5, 0.0, false)
	y += h * STABLE_H
	var rank_r := Rect2(col.position.x + col.size.x * 0.17, y, col.size.x * 0.66, h * RANK_H)
	Ink.vertical(page, rank, rank_r, Ink.INK, stroke * 0.6, 0.92, 1.0, 0.5, 0.0, rank.length() > 1)
	y += h * RANK_H
	var name_r := Rect2(col.position.x, y + h * 0.01, col.size.x, col.end.y - y - h * 0.01)
	Ink.vertical(page, e["kanji"], name_r, Ink.INK, stroke, 0.94, 2.0)


## The centre, tier by tier: the gyoji; 番付 and the basho; the closing words.
func _center(c: Rect2, ys: Array, u: float) -> void:
	var pad := 12.0 * u
	var rows := []
	for k in ys.size() - 1:
		rows.append(Rect2(c.position.x + pad, ys[k] + pad, c.size.x - 2.0 * pad, ys[k + 1] - ys[k] - 2.0 * pad))
	if english:
		_center_en(rows)
		return
	var top: Rect2 = rows[0]
	var head_h := top.size.y * 0.1
	Ink.vertical(page, "行司", Rect2(top.get_center().x - top.size.x * 0.2, top.position.y, top.size.x * 0.4, head_h), Ink.INK, 0.6, 0.9, 1.0)
	var names := Data.gyoji_names(entries.slice(0, 4))
	var gw := top.size.x / maxi(names.size(), 1)
	for i in names.size():
		# the senior gyoji on the right, as East is
		var x := top.end.x - (i + 1) * gw
		var heavy := 0.9 - i * 0.25
		var shrink := 1.0 - i * 0.06
		var r := Rect2(x + gw * (1.0 - shrink) / 2.0, top.position.y + head_h * 1.25, gw * shrink, (top.size.y - head_h * 1.25) * shrink)
		Ink.vertical(page, names[i], r, Ink.INK, heavy, 0.86, 1.25, 0.0, 0.08, false)
	var mid: Rect2 = rows[1]
	var bw := mid.size.x * 0.62
	Ink.vertical(page, "番付", Rect2(mid.get_center().x - bw / 2.0, mid.position.y, bw, mid.size.y * 0.55), Ink.INK, 1.2, 0.95, 1.3)
	var basho_txt := "第%s場所" % Data.kanji_number(basho + 1)
	Ink.vertical(page, basho_txt, Rect2(mid.get_center().x - bw * 0.22, mid.position.y + mid.size.y * 0.6, bw * 0.44, mid.size.y * 0.4), Ink.INK, 0.2, 0.9, 1.0, 0.5, 0.1, false)
	var low: Rect2 = rows[2]
	Ink.vertical(page, "千穐万歳大々叶", Rect2(low.get_center().x - bw * 0.33, low.position.y, bw * 0.66, low.size.y), Ink.INK, 0.8, 0.9, 1.1, 0.5, 0.0, false)


# ---------------------------------------------------------------------- English

func _load_font(path: String) -> void:
	var f := FontFile.new()
	var bytes := FileAccess.get_file_as_bytes(path)
	f.data = bytes
	if bytes.is_empty():
		push_warning("text_banzuke: can't load %s, using the brush face" % path)
		en_font = Ink.FONT
		return
	en_font = f
	var tag := TextServerManager.get_primary_interface().name_to_tag("wght")
	var axes: Dictionary = f.get_supported_variation_list()
	if axes.has(tag):
		var a: Vector3i = axes[tag]
		_wght = Vector2(maxf(a.x, EN_WEIGHT.x), minf(a.y, EN_WEIGHT.y))


## The English face at strength `t` (0 lightest .. 1 heaviest).
func _face(t: float) -> Font:
	var k := snappedf(clampf(t, 0.0, 1.0), 0.05)
	if not _faces.has(k):
		var fv := FontVariation.new()
		fv.base_font = en_font
		if _wght != Vector2.ZERO:
			fv.variation_opentype = {TextServerManager.get_primary_interface().name_to_tag("wght"): lerpf(_wght.x, _wght.y, k)}
		else:
			fv.variation_embolden = lerpf(EN_THIN, EN_HEAVY, k)
		_faces[k] = fv
	return _faces[k]


## 1 yokozuna .. down to 0 for the last maegashira.
func _strength(e: Dictionary) -> float:
	match e["group"]:
		"yokozuna":
			return 1.0
		"ozeki":
			return 0.86
		"sekiwake":
			return 0.74
		"komusubi":
			return 0.65
	return clampf(0.52 - 0.031 * (int(e["num"]) - 1), 0.0, 1.0)


## Write Latin `text` down `r` in the chosen layout.
func _en(text: String, r: Rect2, face: Font, share := 1.0, align := 0.0) -> void:
	if layout == "rotated":
		Ink.spine(page, text, r, face, Ink.INK, share * 0.8, align, 0.62, 0.04)
	else:
		# capitals are narrower than kanji and shorter than their em: drawn a
		# little over the width and packed closer
		Ink.vertical(page, text, r, Ink.INK, 0.0, share * 1.05, 1.25, align, -0.18, false, face)


func _column_en(e: Dictionary, col: Rect2, rank: String) -> void:
	var t := _strength(e)
	var h := col.size.y
	var y := col.position.y
	_en(str(e["stable_name"]).to_upper(), Rect2(col.position.x + col.size.x * 0.3, y, col.size.x * 0.4, h * STABLE_H), _face(0.1), 1.0, 0.5)
	y += h * STABLE_H
	_en(rank, Rect2(col.position.x + col.size.x * 0.2, y, col.size.x * 0.6, h * RANK_H), _face(t * 0.8), 1.0, 0.5)
	y += h * RANK_H
	_en(str(e["shikona"]).to_upper(), Rect2(col.position.x, y + h * 0.01, col.size.x, col.end.y - y - h * 0.01), _face(t), 0.92, 0.0)


func _center_en(rows: Array) -> void:
	var top: Rect2 = rows[0]
	var head_h := top.size.y * 0.12
	_en("GYOJI", Rect2(top.get_center().x - top.size.x * 0.17, top.position.y, top.size.x * 0.34, head_h), _face(0.6), 1.0, 0.5)
	var names := Data.gyoji_names_en(entries.slice(0, 4))
	var gw := top.size.x / maxi(names.size(), 1)
	for i in names.size():
		var x := top.end.x - (i + 1) * gw
		var shrink := 1.0 - i * 0.06
		var r := Rect2(x + gw * (1.0 - shrink) / 2.0, top.position.y + head_h * 1.2, gw * shrink, (top.size.y - head_h * 1.2) * shrink)
		_en(names[i], r, _face(0.8 - i * 0.2), 0.9, 0.0)
	var mid: Rect2 = rows[1]
	var bw := mid.size.x * 0.6
	_en("BANZUKE", Rect2(mid.get_center().x - bw / 2.0, mid.position.y, bw, mid.size.y * 0.62), _face(1.0), 1.0, 0.5)
	_en("BASHO %d" % (basho + 1), Rect2(mid.get_center().x - bw * 0.2, mid.position.y + mid.size.y * 0.66, bw * 0.4, mid.size.y * 0.34), _face(0.2), 1.0, 0.5)
	var low: Rect2 = rows[2]
	_en("FULL HOUSES FOREVER", Rect2(low.get_center().x - bw * 0.3, low.position.y, bw * 0.6, low.size.y), _face(0.7), 1.0, 0.5)
