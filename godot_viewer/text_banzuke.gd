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
##   * The centre column: 蒙御免 above; the four gyoji (data/gyoji.json, banzuke_data.gyoji)
##     in the top tier; the elders (年寄: each stable's master, roster_data.gd
##     stablemaster's shikona_kanji) in the middle, the hosting stable's first; at the foot
##     千穐万歳大々叶 between the basho with its host's hall (第N場所於...,
##     banzuke_data.host) and 吉日, "an auspicious day", the date a real one gives.
##   * Printed by hand: lettering and rules go through banzuke_ink.gdshader (ink
##     thinning in broad patches, paper specks, rough edges), the rules wobble a
##     little, and a few ink spatters land on the sheet (seeded by --seed).
##
## English (the default; --kanji for the kanji sheet): the same sheet with the
## shikona, stables, ranks and centre words in English capitals, in a Latin
## display face (--font=PATH, else EN_FONT). Higher ranks differ from lower far
## more than in the kanji sheet: each rank's strength (_strength, 1 yokozuna ..
## 0 the last maegashira) sets the face's weight axis if it has one ("wght"),
## else its emboldening from EN_THIN to EN_HEAVY. --layout=stacked (letters
## upright one under another, as kanji are) or rotated (turned a quarter, read
## top to bottom like a book's spine). The maegashira after the first in a tier
## have a ditto mark (〃, two brush strokes filling the rank's slot) for their rank. The head reads BY YOUR LEAVE over BANZUKE;
## the elders have their stable's icon over their names, and the host's icon
## heads BASHO N AT THE ... HALL. Above the rank, in place of the stable's
## name, its icon: assets/stables/<stable id>.png, drawn as an ink silhouette
## (only its alpha counts), else banzuke_ink.gd's STABLE_ICON.
##
## The ranks come from banzuke_data.gd (the wrestler files' "rank").
##
##   godot --path godot_viewer res://text_banzuke.tscn -- [--shot=/abs/out.png]
##       [--size=1800x2400] [--seed=N] [--titles=Y,O] [--font=/abs/face.ttf] [--layout=stacked|rotated]
##
## --titles gives the top of the order Y yokozuna and O ozeki, as a preview. The sheet is drawn at --size in its own viewport and shown fitted to
## the window; --shot saves it at that size and quits.
## Shown, it hangs as a scroll that unrolls (unfurl.gd, kakejiku); --flat shows
## the page flat instead.
##
## Embedded (`embedded`, set before adding it; makuuchi_dohyo_iri.gd's banzuke
## card): no command line, nothing shown; the sheet is drawn once at
## `page_size`, then `texture` (mipmapped, the viewport freed) and `columns`
## (each wrestler's column on the page, by id, in page pixels) are filled in
## and `drawn` is emitted.
##
## For transitions (banzuke_shuffle.gd), an embedded sheet can draw only a
## `part`: "frame" (paper, rules, head, centre, spatters: everything but the
## wrestlers' columns) or "columns" (only those, on a transparent page), and
## take its order from `preset` (entries, banzuke_data.entries_from_order)
## and its basho from `basho_preset`, in place of the wrestler files'.

signal drawn

const Data = preload("res://banzuke_data.gd")
const Ink = preload("res://banzuke_ink.gd")
const Roster = preload("res://roster_data.gd")

## Each tier: [share of a side's wrestlers down to its end, share of the body's height].
const TIERS := [[0.29, 0.38], [0.62, 0.33], [1.0, 0.29]]
const CENTER_W := 0.13         # of the frame's width
const STABLE_H := 0.13         # of a column's height: the stable ...
const RANK_H := 0.17           # ... the rank, and the name below
## Column weight per rank group (width, size and stroke all follow it); a
## maegashira loses MAE_STEP per place down.
const WEIGHT := {"yokozuna": 1.5, "ozeki": 1.38, "sekiwake": 1.24, "komusubi": 1.16, "maegashira": 1.0}
const MAE_STEP := 0.012
const EN_ICON_H := 0.085       # of an English column's height: the stable's icon ...
const EN_RANK_H := 0.22        # ... the rank ...
const EN_GAP := 0.02           # ... a gap, and the shikona below
const EN_FONT := "res://fonts/YujiSyuku-Regular.ttf"
const EN_THIN := -0.3          # emboldening of the weakest rank (faces with no weight axis) ...
const EN_HEAVY := 1.6          # ... and the strongest
const EN_WEIGHT := Vector2(100, 900)   # the weight axis's range used, within the face's own
const DITTO := "〃"            # an English maegashira's rank after the first in a tier (drawn by Ink.ditto)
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
@export var english := true      # --kanji: the kanji sheet
var layout := "stacked"
var embedded := false
var columns := {}              # id -> Rect2 of their column on the page
var part := "all"              # embedded: "all", "frame" (no columns) or "columns" (only those)
var preset: Array = []         # embedded: the entries to draw, in place of the files'
var basho_preset := -1         # embedded: the basho fought before this sheet's, in place of the files'
var texture: Texture2D         # embedded: the finished sheet
var en_font: Font
var _wght := Vector2.ZERO      # the face's weight axis (min, max), or zero
var _faces := {}


func _ready() -> void:
	var titles := [0, 0]
	var font_path := EN_FONT
	var args: PackedStringArray = PackedStringArray() if embedded else OS.get_cmdline_user_args()
	for arg in args:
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
		elif arg == "--kanji":
			english = false
	if english:
		_load_font(font_path)
	entries = preset if not preset.is_empty() else Data.entries(titles)
	sides = Data.sides(entries)
	basho = basho_preset if basho_preset >= 0 else Data.last_basho()

	if not embedded:
		var bg := ColorRect.new()
		bg.color = Color("3b3637")
		bg.set_anchors_preset(Control.PRESET_FULL_RECT)
		add_child(bg)
	vp = SubViewport.new()
	vp.size = page_size
	vp.disable_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	vp.transparent_bg = part == "columns"
	add_child(vp)
	if part != "columns":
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
	if embedded:
		return
	if not "--flat" in OS.get_cmdline_user_args():     # hung as a scroll that unrolls (unfurl.gd)
		var scroll = load("res://unfurl.gd").new()
		scroll.style = "kakejiku"
		add_child(scroll)
		scroll.poster_from(vp, 5)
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
	if embedded and _frames == 4:
		var img := vp.get_texture().get_image()
		img.generate_mipmaps()
		texture = ImageTexture.create_from_image(img)
		vp.queue_free()
		vp = null
		set_process(false)
		drawn.emit()
		return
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
	var inner := frame.grow(-14.0 * u)
	if part != "columns":
		Ink.box(page, frame, Ink.INK, 7.0 * u, 1.2 * u, 1)
		Ink.box(page, inner, Ink.INK, 2.0 * u, 1.0 * u, 2)

	var head_h := inner.size.y * 0.085
	var body := Rect2(inner.position + Vector2(0, head_h), Vector2(inner.size.x, inner.size.y - head_h))
	var cw := inner.size.x * CENTER_W
	var half := (inner.size.x - cw) / 2.0
	var west := Rect2(body.position, Vector2(half, body.size.y))
	var center := Rect2(body.position + Vector2(half, 0), Vector2(cw, body.size.y))
	var east := Rect2(body.position + Vector2(half + cw, 0), Vector2(half, body.size.y))

	if part == "columns":
		_body(inner, body, center, east, west, frame, m, u)
		return
	# the head: 西 and 東 over their halves, 蒙御免 over the centre
	Ink.rule(page, Vector2(inner.position.x, body.position.y), Vector2(inner.end.x, body.position.y), Ink.INK, 3.0 * u, u, 11)
	var hp := int(head_h * 0.78)
	if english:
		var big := _face(1.0)
		var hpx := int(head_h * 0.62 / Ink.cap_height(big))
		# EAST / WEST as big as the head allows, filling their halves up to BANZUKE
		var side_px := int(head_h * 0.8 / Ink.cap_height(big))
		Ink.across(page, "EAST", Vector2(east.end.x - east.size.x * 0.36, inner.position.y + head_h * 0.52), side_px, Ink.INK, 0.0, big, east.size.x * 0.66)
		Ink.across(page, "WEST", Vector2(west.position.x + west.size.x * 0.36, inner.position.y + head_h * 0.52), side_px, Ink.INK, 0.0, big, west.size.x * 0.66)
		Ink.across(page, "BY YOUR LEAVE", Vector2(center.get_center().x, inner.position.y + head_h * 0.24), int(hpx * 0.3), Ink.INK, 0.0, _face(0.4), east.size.x * 0.7)
		Ink.across(page, "BANZUKE", Vector2(center.get_center().x, inner.position.y + head_h * 0.62), int(hpx * 0.62), Ink.INK, 0.0, big, east.size.x * 0.9)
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
	var frame_part := part != "columns"
	for k in range(1, TIERS.size()):
		if not frame_part:
			break
		for r in [west, east]:
			Ink.rule(page, Vector2(r.position.x, ys[k]), Vector2(r.end.x, ys[k]), Ink.INK, 3.0 * u, u, 20 + k * 2 + int(r.position.x > center.position.x))
	if frame_part:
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
	if frame_part:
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
		columns[e["id"]] = col
		x += -w if from_right else w
		if part == "frame":
			continue
		var rank := Data.rank_kanji(e, false)
		if english:
			rank = str(e["group"]).to_upper()
		if e["group"] == "maegashira":
			if mae_seen:
				rank = DITTO if english else "同"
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
	var names: Array = Data.gyoji().map(func(g): return str(g["kanji"]))
	var gw := top.size.x / maxi(names.size(), 1)
	for i in names.size():
		# the senior gyoji on the right, as East is
		var x := top.end.x - (i + 1) * gw
		var heavy := 0.9 - i * 0.25
		var shrink := 1.0 - i * 0.06
		var r := Rect2(x + gw * (1.0 - shrink) / 2.0, top.position.y + head_h * 1.25, gw * shrink, (top.size.y - head_h * 1.25) * shrink)
		Ink.vertical(page, names[i], r, Ink.INK, heavy, 0.86, 1.25, 0.0, 0.08, false)
	_elders(rows[1])
	_closing(rows[2])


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


## 1 yokozuna .. down to 0 for the last maegashira (banzuke_data.strength).
func _strength(e: Dictionary) -> float:
	return Data.strength(e)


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
	# the stable's icon, square, as wide as it may be
	var side := minf(col.size.x * 0.72, h * EN_ICON_H)
	var icon := _stable_icon(str(e["stable_id"]))
	if icon:
		page.draw_texture_rect(icon, Rect2(col.get_center().x - side / 2.0, y + (h * EN_ICON_H - side) / 2.0, side, side), false, Ink.INK)
	y += h * EN_ICON_H
	var rank_r := Rect2(col.position.x + col.size.x * 0.18, y, col.size.x * 0.64, h * EN_RANK_H)
	if rank == DITTO:
		# the ditto mark fills the whole slot, a little in from its ends
		Ink.ditto(page, rank_r.grow_individual(col.size.x * 0.06, -h * EN_RANK_H * 0.06, col.size.x * 0.06, -h * EN_RANK_H * 0.04), Ink.INK, t)
	else:
		_en(rank, rank_r, _face(t * 0.8), 1.0, 0.5)
	y += h * (EN_RANK_H + EN_GAP)
	_en(str(e["shikona"]).to_upper(), Rect2(col.position.x, y, col.size.x, col.end.y - y), _face(t), 0.92, 0.0)


## A stable's icon as an ink-stamp silhouette (banzuke_ink.gd stable_icon).
func _stable_icon(id: String) -> Texture2D:
	return Ink.stable_icon(id)


func _center_en(rows: Array) -> void:
	var top: Rect2 = rows[0]
	# GYOJI written across, as wide as the column, then the four names filling
	# what's left, the senior one on the right
	var head_face := _face(0.6)
	var head_px := int(top.size.y * 0.05 / Ink.cap_height(head_face))
	var head_h := head_px * Ink.cap_height(head_face) * 1.9
	Ink.across(page, "GYOJI", Vector2(top.get_center().x, top.position.y + head_h * 0.4), head_px, Ink.INK, 0.0, head_face, top.size.x)
	var names: Array = Data.gyoji().map(func(g): return str(g["name"]).to_upper())
	var gw := top.size.x / maxi(names.size(), 1)
	for i in names.size():
		var r := Rect2(top.end.x - (i + 1) * gw, top.position.y + head_h, gw, top.size.y - head_h)
		Ink.vertical(page, names[i], r, Ink.INK, 0.0, 1.0, 3.0, 0.0, -0.18, true, _face(0.8 - i * 0.2))
	_elders(rows[1])
	_closing(rows[2])


# ---------------------------------------------------------------------- the elders, the closing

## The stablemasters (Roster.stablemaster: today's, from the stable's "masters"), under 年寄 / ELDERS: one column
## each, the host stable's first (on the right) and heaviest; in English each
## topped by its stable's icon.
func _elders(r: Rect2) -> void:
	var list := Data.load_stables()
	var host := Data.host(list, basho + 1)
	list.erase(host)
	list.push_front(host)
	var head_h: float
	if english:
		var hf := _face(0.6)
		var hpx := int(r.size.y * 0.05 / Ink.cap_height(hf))
		head_h = hpx * Ink.cap_height(hf) * 1.9
		Ink.across(page, "ELDERS", Vector2(r.get_center().x, r.position.y + head_h * 0.4), hpx, Ink.INK, 0.0, hf, r.size.x)
	else:
		head_h = r.size.y * 0.12
		Ink.vertical(page, "年寄", Rect2(r.get_center().x - r.size.x * 0.17, r.position.y, r.size.x * 0.34, head_h), Ink.INK, 0.6, 0.9, 1.0)
		head_h *= 1.15
	# English: one row of columns; kanji names are short, so two rows of wider ones
	var per_row := list.size() if english else ceili(list.size() / 2.0)
	var n_rows := ceili(list.size() / float(per_row))
	var cw := r.size.x / maxi(per_row, 1)
	var rh := (r.size.y - head_h) / n_rows
	for i in list.size():
		var st: Dictionary = list[i]
		var col := Rect2(r.end.x - (i % per_row + 1) * cw, r.position.y + head_h + (i / per_row) * rh, cw, rh)
		var heavy := 0.7 if i == 0 else 0.25
		if english:
			var icon := _stable_icon(str(st["id"]))
			var side := cw * 0.86
			if icon:
				page.draw_texture_rect(icon, Rect2(col.get_center().x - side / 2.0, col.position.y, side, side), false, Ink.INK)
			col = Rect2(col.position.x, col.position.y + side * 1.15, col.size.x, col.size.y - side * 1.15)
			Ink.vertical(page, str(Roster.stablemaster(str(st["id"])).get("shikona", "")).to_upper(), col, Ink.INK, 0.0, 0.86, 3.0, 0.0, -0.18, true, _face(heavy))
		else:
			Ink.vertical(page, str(Roster.stablemaster(str(st["id"])).get("shikona_kanji", "")), col.grow_individual(-cw * 0.08, -rh * 0.04, -cw * 0.08, -rh * 0.04), Ink.INK, heavy, 0.9, 1.8, 0.5, 0.1, true)


## The foot of the centre: the closing words (千穐万歳大々叶 / FULL HOUSES
## FOREVER) heavy in the middle, the basho and its host's hall on the right, and
## "written on an auspicious day" (吉日) on the left.
func _closing(r: Rect2) -> void:
	var host := Data.host(Data.load_stables(), basho + 1)
	var side_w := r.size.x * 0.26
	var mid_w := r.size.x - 2.0 * side_w
	var right := Rect2(r.end.x - side_w, r.position.y, side_w, r.size.y)
	var mid := Rect2(r.position.x + side_w, r.position.y, mid_w, r.size.y)
	var left := Rect2(r.position.x, r.position.y, side_w, r.size.y)
	if english:
		var icon := _stable_icon(str(host.get("id", "")))
		var s := side_w * 0.9
		if icon:
			page.draw_texture_rect(icon, Rect2(right.get_center().x - s / 2.0, right.position.y, s, s), false, Ink.INK)
		right = Rect2(right.position.x, right.position.y + s * 1.15, right.size.x, right.size.y - s * 1.15)
		var where := "BASHO %d  AT THE %s" % [basho + 1, str(host.get("arena", "")).to_upper()]
		Ink.vertical(page, where, right, Ink.INK, 0.0, 1.0, 1.6, 0.0, -0.18, true, _face(0.25))
		Ink.vertical(page, "FULL HOUSES FOREVER", mid.grow_individual(-mid_w * 0.1, 0, -mid_w * 0.1, 0), Ink.INK, 0.0, 1.0, 1.6, 0.5, -0.18, true, _face(0.75))
		Ink.vertical(page, "WRITTEN ON AN AUSPICIOUS DAY", left, Ink.INK, 0.0, 1.0, 1.6, 0.0, -0.18, true, _face(0.1))
	else:
		var where := "第%s場所於%s" % [Data.kanji_number(basho + 1), str(host.get("arena_kanji", ""))]
		Ink.vertical(page, where, right.grow_individual(-side_w * 0.1, 0, -side_w * 0.1, 0), Ink.INK, 0.15, 0.9, 1.2, 0.0, 0.1, false)
		Ink.vertical(page, "千穐万歳大々叶", mid.grow_individual(-mid_w * 0.12, 0, -mid_w * 0.12, 0), Ink.INK, 0.8, 0.9, 1.1, 0.5, 0.0, false)
		Ink.vertical(page, "吉日", left.grow_individual(-side_w * 0.1, 0, -side_w * 0.1, 0), Ink.INK, 0.15, 0.9, 1.0, 1.0, 0.1, false)
