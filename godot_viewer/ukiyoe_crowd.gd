extends Control
## The crowd banzuke: the whole roster as one ukiyo-e mass, after the Meiji group prints of a whole banzuke
## (docs/ukiyoe.md "The crowd banzuke"), printed as the portraits are (ukiyoe_portrait.gd).
##
## Figures are the portraits' (data/ukiyoe/<id>.png from `scripts\ukiyoe.py --export`: each wrestler in their
## personality's pose, on the roster's one scale; meta.json gives each one's box and head), packed into one
## rectangle in rows of `per_row`, top ranks in the front row at the bottom and the rest stacked up behind,
## each row a little smaller and jittered off any grid. Bodies may hide each other; heads may not: figures are
## placed front to back, each moved about its spot until its head (cranium to chin, out to HEAD_GUARD) and its name stamp land
## where no figure already placed (in front of it) reaches, then drawn back to front.
##
## Printed as one sheet (ukiyoe_print.gdshaderinc, one seed, one grain over the page: `print_u`): the paper,
## a panel behind the crowd in PANEL (ukiyoe_bg.gdshader's sky block as an opaque pigment, a bokashi
## lightening downward, inside its rough margin), every figure through ukiyoe_figure.gdshader (thinning,
## grain, warp, bitten edge, veil) at its place on the page. Names: a stamp (ukiyoe_stamp.gd, the portrait's
## seal and symbol box) in a pale tint of the stable's hue on the shoulder away from the face, the shikona
## kanji down it near charcoal in the stable's hue; in two strips the same stamps in rank order (the upper
## half of the heads' along the top, the rest along the bottom), each with the English name in bold stacked capitals, at most two columns (three words or more join where the two
## come out most even), held to the stamp's width so names stand apart.
##
##   res://ukiyoe_crowd.tscn -- [--seed=N] [--per-row=N] [--flat] [--shot=F:\abs\out.png]
##
## The page is drawn in its own viewport (`vp`, `page_size` set by the layout) and, alone, hung as a scroll
## that unrolls (unfurl.gd; `--flat` shows it flat); N / B step the seed. Embedded (`embedded` set before
## adding it; poster_pages.gd): just the page, in `vp`.

const Roster = preload("res://roster_data.gd")
const Data = preload("res://banzuke_data.gd")
const BanzukeInk = preload("res://banzuke_ink.gd")
const UkiyoeBg = preload("res://ukiyoe_bg.gd")
const Portrait = preload("res://ukiyoe_portrait.gd")
const Stamp = preload("res://ukiyoe_stamp.gd")
const Style = preload("res://style.gd")

const FIG_K := 0.6             # page px per portrait px (the portraits' 1080 x 1440 canvas)
const U := FIG_K * 1080.0 / 1122.0   # the page's print scale: the figures' grain as on their portraits
const CROP_PAD := 8            # portrait px kept round a figure's box (its soft edge)
const ROW_STEP := 0.30         # rows rise by this share of a figure's height (about head and shoulders)
const DEPTH_SHRINK := 0.97     # each row back is this much smaller
const SLOT := 0.58             # figures in a row this share of a figure's width apart
const JITTER := Vector2(0.22, 0.25)   # a spot wanders up to this share of the slot (x) / row step (y) either way
const ATTEMPTS := 300          # spots tried per figure, the search widening as they fail
const HEAD_GUARD := 1.12       # the head kept clear out to this many head radii, from the cranium to the chin
const CHIN_MAX := 1.7          # the chin (meta.json "chin") at most this many head radii below the cranium's centre
const TAG_W := 0.78            # name stamp's width, head radii
const TAG_AT := Vector2(-0.80, 0.15)  # its top right from the head's centre, head radii, for a face turned right
const TAG_TURN := 0.05         # radians a stamp turns at most
const TINT := Vector2(0.5, 0.87)      # the stamps' OK HSL saturation, lightness: a pale tint of the stable's hue
const KANJI_LIGHT := 0.24      # the kanji's OKLab lightness (near charcoal) ...
const KANJI_CHROMA := 0.45     # ... and OK HSL saturation, in the stable's hue
const HEADER_STACK := 4.0      # the English by a strip's stamp: at most this many stamp heights
const ENG_COL_GAP := 0.15      # the gap between one name's two columns, in letter sizes
const ENG_WEIGHT := 0.9        # the English's bold (FontVariation embolden)
const HEADER_SHARE := 0.78     # a strip's stamp's width, a share of its column
const STRIP_GAP := 0.2         # between a strip's stamp and its English, stamp widths
const FRAME := 56.0            # page px round everything
const PANEL := Color("cedbcf") # the panel's pigment, before the wash
const WASH := 0.35           # the figures: every colour this share toward the paper (a lightly inked page) ...
const WASH_GREY := 0.45        # ... and this share toward its own grey first (ukiyoe_figure.gdshader wash)
const REGRADE := 1.0           # the look pass's top-to-foot gradient laid on again over the wash (ukiyoe_figure regrade)
const PAPER_WASH := Vector2(0.5, 0.1)   # the paper to match: OK HSL saturation times x, lightness + y
const PANEL_WASH := Vector2(1.0, 0.01)    # the panel's: as saturated, lightness + this (capped at 0.97: near white)
const PANEL_ROUGH := Vector2(0.014, 8.0)  # its edge: how far it wanders (share of its short side), its rag (px at 1122)
const PANEL_FADE := 1.89        # the bokashi: ink 1 - y^curve over this share of the panel's height (> 1: never gone)
const PANEL_IN := 0.45         # the panel's edge, this share of FRAME in from the page's
const GRID := 4.0              # page px per cell of the placement mask
# the top four gyoji (data/ukiyoe/gyoji/, `scripts\ukiyoe.py --gyoji top --export`, each in their seat's pose) stand
# off the crowd's corners, beside it rather than over or under it: by seat, the side (1 right, -1 left) and whether
# at the front (their feet on the front row's ground) or the back (their head level with the top heads, as small as
# the row they stand by); each faces in (mirrored if drawn the other way) and slides in behind the crowd's edge at
# their height as far as their head and name stamp stay clear of it, at most GYOJI_TUCK of their width; # the crowd's edge at their height, drawn behind it
const CORNERS := [[1, true], [-1, true], [1, false], [-1, false]]
const GYOJI_TUCK := 0.5
const GYOJI_STAMP := Vector2(0.0, 0.87)     # the gyoji's stamps: OK HSL saturation, lightness (a pale grey) ...
const GYOJI_KANJI := 0.24                   # ... and their kanji's lightness (charcoal)
const GYOJI_HOUSES := ["木村", "式守"]          # the gyoji's houses, left off their stamps (the English has them)
const GYOJI_TAG_K := 1.0                    # their stamps' width against a wrestler's
const Dress = preload("res://gyoji_dress.gd")

var seed := 1
var per_row := 5
var embedded := false
var page_size := Vector2i(1800, 2400)
var vp: SubViewport            # the page
var page: Control
var shot := ""
var flat := false
var placed: Array = []         # front to back: {id, rect (page), head (centre, r), tag (Rect2), turn}
var gyoji_placed: Array = []   # the gyoji off the corners: {fig (gyoji_figures'), rect (page), k}
var _frames := 0
var _ink_mats: Array = []
var _scroll: Node


func _ready() -> void:
	for arg in (PackedStringArray() if embedded else OS.get_cmdline_user_args()):
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--seed="):
			seed = int(arg.substr(7))
		elif arg.begins_with("--per-row="):
			per_row = maxi(1, int(arg.substr(10)))
		elif arg == "--flat":
			flat = true
	if not embedded:
		set_anchors_preset(Control.PRESET_FULL_RECT)
		var bg := ColorRect.new()
		bg.color = Color("3b3637")
		bg.set_anchors_preset(Control.PRESET_FULL_RECT)
		add_child(bg)
	vp = SubViewport.new()
	vp.disable_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	_build()


func _build() -> void:
	for c in vp.get_children():
		c.queue_free()
	_ink_mats.clear()
	page = Control.new()
	page.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vp.add_child(page)
	_lay_out()
	vp.size = page_size
	page.size = Vector2(page_size)
	_frames = 0
	if embedded:
		return
	if _scroll:
		_scroll.queue_free()
		_scroll = null
	for c in get_children():
		if c is TextureRect:
			c.queue_free()
	if not flat and shot == "":
		_scroll = load("res://unfurl.gd").new()
		_scroll.style = "kakejiku"
		add_child(_scroll)
		_scroll.poster_from(vp, 6)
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
	if shot != "" and _frames == 6:
		vp.get_texture().get_image().save_png(shot)
		get_tree().quit()


func _unhandled_input(event: InputEvent) -> void:
	if embedded or not (event is InputEventKey and event.pressed):
		return
	if event.keycode == KEY_N or event.keycode == KEY_B:
		seed += 1 if event.keycode == KEY_N else -1
		print("ukiyoe_crowd: seed %d" % seed)
		_build()


# ---------------------------------------------------------------------- figures

## Each wrestler's figure, cropped to its box and at FIG_K: {id: {img, head (centre, r), ground, centre}}.
static func figures(ids: Array) -> Dictionary:
	var meta := Portrait.meta()
	var ws: Dictionary = meta.get("wrestlers", {})
	var canvas_w := float(meta.get("size", [1080, 1440])[0])
	var ground := float(meta.get("ground", 1382.4))
	var out := {}
	for id in ids:
		var e: Dictionary = ws.get(id, {})
		var img := Portrait.figure_image(id, true)      # whole: a crowd shows the arm a card's frame cuts
		if img == null or not e.has("head"):
			push_warning("ukiyoe_crowd: no figure or head for %s (run scripts\\ukiyoe.py --export)" % id)
			continue
		var box: Array = e["figure"]             # the canvas's px; the picture's are `fr` on
		var f: Array = e.get("frame", [0, 0])
		var fr := Vector2(float(f[0]), float(f[1]))
		var r := Rect2i(Vector2i(int(box[0]) + int(fr.x) - CROP_PAD, int(box[1]) + int(fr.y) - CROP_PAD),
			Vector2i(int(box[2]) - int(box[0]) + 1 + 2 * CROP_PAD, int(box[3]) - int(box[1]) + 1 + 2 * CROP_PAD))
		r = r.intersection(Rect2i(Vector2i.ZERO, img.get_size()))
		var fig := img.get_region(r)
		fig.convert(Image.FORMAT_RGBA8)
		# the clear background is black: shrinking bleeds it only into the dark outline
		fig.resize(maxi(1, roundi(r.size.x * FIG_K)), maxi(1, roundi(r.size.y * FIG_K)), Image.INTERPOLATE_LANCZOS)
		var h: Array = e["head"]
		var hc := Vector2(float(h[0]), float(h[1])) + fr
		var ch: Array = e.get("chin", [h[0], h[1]])
		var chin := (Vector2(float(ch[0]), float(ch[1])) + fr - hc).limit_length(CHIN_MAX * float(h[2]))
		out[id] = {"img": fig, "head": (hc - Vector2(r.position)) * FIG_K, "chin": chin * FIG_K,
			"r": float(h[2]) * FIG_K, "ground": (ground + fr.y - r.position.y) * FIG_K,
			"centre": (canvas_w * 0.5 + fr.x - r.position.x) * FIG_K,
			"box": Vector2(float(box[1]) + fr.y - r.position.y, float(box[3]) + fr.y - r.position.y) / r.size.y}
	return out


## Today's top gyoji's figures, as figures()'s (head, chin, r, ground, centre at FIG_K) plus `mask` (their main robe
## block, cut the same way), `g` (gyoji_dress.gd's entry: their seat's look), `box` (the figure's top and bottom in
## the crop, a share of its height) and each one's corner (CORNERS), mirrored to face in: an Array, by seat.
static func gyoji_figures() -> Array:
	var meta := Portrait.meta(true)
	var es: Dictionary = meta.get("gyoji", {})
	var ground := float(meta.get("ground", 1382.4))
	var canvas_w := float(meta.get("size", [1080, 1440])[0])
	var led = load("res://canon_ledger.gd").shared()
	var out := []
	for g in Dress.active(int(led.now().x)).slice(0, CORNERS.size()):
		var id: String = Portrait.GYOJI + str(g["id"])
		var e: Dictionary = es.get(str(g["id"]), {})
		var img := Portrait.figure_image(id, true)
		if img == null or not e.has("head"):
			push_warning("ukiyoe_crowd: no figure for gyoji %s (run scripts\\ukiyoe.py --gyoji top --export)" % g["id"])
			continue
		var corner: Array = CORNERS[out.size()]
		var box: Array = e["figure"]
		var f: Array = e.get("frame", [0, 0])
		var fr := Vector2(float(f[0]), float(f[1]))
		var r := Rect2i(Vector2i(int(box[0]) + int(fr.x) - CROP_PAD, int(box[1]) + int(fr.y) - CROP_PAD),
			Vector2i(int(box[2]) - int(box[0]) + 1 + 2 * CROP_PAD, int(box[3]) - int(box[1]) + 1 + 2 * CROP_PAD))
		r = r.intersection(Rect2i(Vector2i.ZERO, img.get_size()))
		var flip := int(e.get("faces", -1)) != -int(corner[0])     # facing in: the right side's face left
		var cut := func(im: Image, fmt: int) -> Image:
			var c := im.get_region(r)
			c.convert(fmt)
			c.resize(maxi(1, roundi(r.size.x * FIG_K)), maxi(1, roundi(r.size.y * FIG_K)), Image.INTERPOLATE_LANCZOS)
			if flip:
				c.flip_x()
			return c
		var fig: Image = cut.call(img, Image.FORMAT_RGBA8)
		var m := Portrait.figure_image(id, true, {}, "_robe")
		var mask: Image = cut.call(m, Image.FORMAT_L8) if m != null else null
		var h: Array = e["head"]
		var hc := Vector2(float(h[0]), float(h[1])) + fr - Vector2(r.position)
		var ch: Array = e.get("chin", [h[0], h[1]])
		var chin := (Vector2(float(ch[0]), float(ch[1])) + fr - Vector2(r.position) - hc).limit_length(CHIN_MAX * float(h[2]))
		var centre := canvas_w * 0.5 + fr.x - r.position.x
		if flip:
			hc.x = r.size.x - hc.x
			chin.x = -chin.x
			centre = r.size.x - centre
		out.append({"img": fig, "mask": mask, "g": g, "corner": corner, "head": hc * FIG_K, "chin": chin * FIG_K,
			"r": float(h[2]) * FIG_K, "ground": (ground + fr.y - r.position.y) * FIG_K, "centre": centre * FIG_K,
			"box": Vector2(float(box[1]) + fr.y - r.position.y, float(box[3]) + fr.y - r.position.y) / r.size.y,
			"px_m": float(meta.get("px_per_cm", 6.45)) * 100.0 * FIG_K})
	return out


## A gyoji's given name in kanji: their name's kanji less the house's (木村 / 式守, their English name's first word,
## which the English keeps).
static func given_kanji(g: Dictionary) -> String:
	var k := str(g.get("kanji", ""))
	for house in GYOJI_HOUSES:
		if k.begins_with(house) and k.length() > house.length():
			return k.substr(house.length())
	return k


## The stamp's size for `n` kanji at width `w` (the portrait seal's proportions).
static func stamp_size(w: float, n: int) -> Vector2:
	return Vector2(w, w * (0.18 + 0.86 * maxi(n, 1)))


## A name's stamp colours: a wrestler's stable's (stamp_colours), a gyoji's grey.
static func entry_colours(e: Dictionary) -> Array:
	if e.get("gyoji", false):
		return [Color.from_ok_hsl(0.0, GYOJI_STAMP.x, GYOJI_STAMP.y), Color.from_ok_hsl(0.0, 0.0, GYOJI_KANJI)]
	return stamp_colours(Roster.load_entry("stables", str(e["stable_id"])))


## A pale tint of the stable's hue (the stamps) and the kanji's near charcoal in it.
static func stamp_colours(stable: Dictionary) -> Array:
	var h := Color.from_hsv(fposmod(float(stable.get("hue", 0.1)), 1.0), 0.8, 0.9).ok_hsl_h
	return [Color.from_ok_hsl(h, TINT.x, TINT.y), Color.from_ok_hsl(h, KANJI_CHROMA, KANJI_LIGHT)]


# ---------------------------------------------------------------------- layout

func _lay_out() -> void:
	var entries := Data.entries()
	var roster := Data.load_roster()
	var ids: Array = []
	for e in entries:
		ids.append(e["id"])
	var figs := figures(ids)
	entries = entries.filter(func(e): return figs.has(e["id"]))
	if entries.is_empty():
		push_warning("ukiyoe_crowd: no figures (run scripts\\ukiyoe.py --export)")
		return
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var hs: Array = []
	var ws: Array = []
	for id in figs:
		hs.append(figs[id]["ground"])
		ws.append(figs[id]["img"].get_width())
	hs.sort()
	ws.sort()
	var fig_h: float = hs[hs.size() / 2]
	var fig_w: float = ws[ws.size() / 2]
	var rows: Array = []
	for i in range(0, entries.size(), per_row):
		rows.append(entries.slice(i, i + per_row))
	var slot := SLOT * fig_w
	var width := slot * per_row + fig_w * 0.2
	var M := fig_w                      # working margin: the edge figures stay whole
	var row_step := ROW_STEP * fig_h
	var H := fig_h + row_step * (rows.size() - 1) + fig_h * 0.15
	var W := width + 2.0 * M
	var gw := ceili(W / GRID)
	var gh := ceili(H / GRID)
	var covered := PackedByteArray()
	covered.resize(gw * gh)
	placed.clear()
	for ri in rows.size():
		var row: Array = rows[ri]
		var k := pow(DEPTH_SHRINK, ri)
		var ground := H - fig_h * 0.04 - row_step * ri
		# odd rows sit half a slot over, and a short row is centred
		var x_first := M + width / 2.0 - slot * (row.size() - 1) / 2.0 \
			+ (slot * 0.5 if ri % 2 == 1 and row.size() == per_row else 0.0)
		var order := range(row.size())
		order.sort_custom(func(a, b): return absf(a - (row.size() - 1) / 2.0) < absf(b - (row.size() - 1) / 2.0))
		for i in order:
			var e: Dictionary = row[i]
			var f: Dictionary = figs[e["id"]]
			var w: Dictionary = roster.get(e["id"], {})
			var hr: float = f["r"] * k
			var face := -1.0 if str(w.get("handedness", "")) == "left" else 1.0   # left-handers are drawn mirrored
			var tag := stamp_size(TAG_W * hr, str(e["kanji"]).length())
			var size: Vector2 = Vector2(f["img"].get_size()) * k
			var best := []
			for attempt in ATTEMPTS:
				var spread := 1.0 + attempt / 60.0      # widen the search the longer it fails
				var dx := rng.randf_range(-1, 1) * JITTER.x * slot * spread
				var dy := rng.randf_range(-1, 1) * JITTER.y * row_step * spread
				var at := Vector2(x_first + i * slot + dx - f["centre"] * k, ground + dy - f["ground"] * k)
				var c: Vector2 = at + f["head"] * k
				var g := hr * HEAD_GUARD
				if c.y - g < 0.0 or c.x < M or c.x >= M + width:
					continue
				# the stamp on the shoulder away from the face
				var corner := c + Vector2(TAG_AT.x * face, TAG_AT.y) * hr
				var t_rect := Rect2(Vector2(corner.x - tag.x if face > 0.0 else corner.x, corner.y), tag)
				var clash := _clash(covered, gw, gh, c, c + f["chin"] * k, g, t_rect)
				var score := clash * 10.0 + Vector2(dx / slot, dy / row_step).length()
				if best.is_empty() or score < best[0]:
					best = [score, at, c, t_rect]
				if clash == 0 and attempt > 20:
					break
			if best.is_empty():
				push_warning("ukiyoe_crowd: no spot for %s" % e["id"])
				continue
			if best[0] >= 10.0:
				push_warning("ukiyoe_crowd: %s's head or stamp partly covered (%d cells)" % [e["id"], int(best[0] / 10.0)])
			_cover(covered, gw, gh, f["img"], best[1], k)
			placed.append({"entry": e, "fig": f, "rect": Rect2(best[1], size), "head": best[2], "r": hr,
				"tag": best[3], "turn": rng.randf_range(-TAG_TURN, TAG_TURN)})
	# the mass's extent: the columns any figure covers, the top head's guard to the bottom
	var x0 := gw
	var x1 := 0
	for y in gh:
		for x in gw:
			if covered[y * gw + x]:
				x0 = mini(x0, x)
				x1 = maxi(x1, x)
	var top := INF
	for p in placed:
		top = minf(top, p["head"].y - p["r"] * HEAD_GUARD)
	var mass := Rect2(Vector2(x0 * GRID, top), Vector2((x1 + 1 - x0) * GRID, H - top))
	gyoji_placed = _place_gyoji(covered, gw, gh, mass, H - fig_h * 0.04, row_step)
	var content := mass                 # the crowd and the gyoji beside it
	for q in gyoji_placed:
		content = content.merge(Rect2(q["rect"].position.x, mass.position.y, q["rect"].size.x, 1.0))
	var strip_x: float = FRAME                 # the strips span the crowd and the gyoji

	# the names in two strips, each in the order: the upper half of the heads along the top (stamps over their
	# English), the rest along the bottom (English over the stamps, bottom-aligned on them), a stamp per column
	var half := ceili(placed.size() / 2.0)
	var by_y := placed.duplicate()
	by_y.sort_custom(func(a, b): return a["head"].y < b["head"].y)
	var upper := {}
	for p in by_y.slice(0, half):
		upper[p["entry"]["id"]] = true
	var strips := [[], []]
	for e in entries:
		strips[0 if upper.has(e["id"]) else 1].append(e)
	# the gyoji's names at the strips' ends, as they stand: the back ones' on top, the front ones' below, each
	# at their own side's end
	for q in gyoji_placed:
		var strip: Array = strips[1 if q["fig"]["corner"][1] else 0]
		if q["fig"]["corner"][0] < 0:
			strip.push_front(q["entry"])
		else:
			strip.push_back(q["entry"])
	var n_cols := maxi(strips[0].size(), strips[1].size())
	var col := content.size.x / n_cols
	var hb_w := col * HEADER_SHARE
	var strip_h: Array = [0.0, 0.0]
	var names: Array = [[], []]         # per strip: [entry, stamp size, English layout]
	var tallest := 0.0                  # the tallest stamp: English any taller is squished to it
	for e in entries:
		tallest = maxf(tallest, stamp_size(hb_w, str(e["kanji"]).length()).y)
	for k in 2:
		for e in strips[k]:
			var b := stamp_size(hb_w * (GYOJI_TAG_K if e.get("gyoji", false) else 1.0), str(e["kanji"]).length())
			var eng := english_layout(str(e["shikona"]), hb_w, HEADER_STACK * b.y, tallest)
			names[k].append([e, b, eng])
			strip_h[k] = maxf(strip_h[k], b.y + STRIP_GAP * hb_w + eng["height"])
	var gap := 2.0 * FRAME * PANEL_IN       # the panel's edge halfway between a strip and the crowd
	var crowd_top: float = FRAME + strip_h[0] + gap
	var crowd_bottom := crowd_top + mass.size.y
	var shift := Vector2(FRAME, crowd_top) - Vector2(content.position.x, mass.position.y)
	page_size = Vector2i(ceili(content.size.x + 2.0 * FRAME), ceili(crowd_bottom + gap + strip_h[1] + FRAME))
	for p in placed:
		p["rect"].position += shift
		p["head"] += shift
		p["tag"].position += shift
	for q in gyoji_placed:
		q["rect"].position += shift
		q["head"] += shift
		q["tag"].position += shift
	var strip_rng := RandomNumberGenerator.new()
	strip_rng.seed = seed + 7
	var stamps: Array = []              # [entry, rect, turn, salt] for the strips' stamps
	var english: Array = []             # [layout, top centre]
	for k in 2:
		var col_k: float = content.size.x / maxi(names[k].size(), 1)   # each strip spans the page: its gyoji at the ends
		for i in names[k].size():
			var e: Dictionary = names[k][i][0]
			var b: Vector2 = names[k][i][1]
			var eng: Dictionary = names[k][i][2]
			var cx: float = strip_x + (i + 0.5) * col_k
			var gap_e := STRIP_GAP * hb_w
			if k == 0:
				stamps.append([e, Rect2(Vector2(cx - b.x / 2.0, FRAME), b), strip_rng.randf_range(-TAG_TURN, TAG_TURN) * 0.5, "/top"])
				english.append([eng, Vector2(cx, FRAME + b.y + gap_e), 0.0])
			else:
				var bottom := page_size.y - FRAME
				stamps.append([e, Rect2(Vector2(cx - b.x / 2.0, bottom - b.y), b), strip_rng.randf_range(-TAG_TURN, TAG_TURN) * 0.5, "/bottom"])
				english.append([eng, Vector2(cx, bottom - b.y - gap_e - eng["height"]), 1.0])

	# paper and the panel: one sheet, both washed to match the figures
	var paper := washed(UkiyoeBg.PAPER, PAPER_WASH)
	var panel_ink := washed(PANEL, PANEL_WASH)
	var sheet_seed := float(hash("ukiyoe_crowd/%d" % seed) % 10000) / 100.0
	var bg := ColorRect.new()
	bg.size = Vector2(page_size)
	bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var bm := ShaderMaterial.new()
	bm.shader = load("res://ukiyoe_bg.gdshader")
	var inset := FRAME * PANEL_IN
	var panel := Rect2(inset, crowd_top - inset, page_size.x - 2.0 * inset, crowd_bottom - crowd_top + 2.0 * inset)
	bm.set_shader_parameter("print_px", Vector2(page_size))
	bm.set_shader_parameter("print_u", U)
	bm.set_shader_parameter("seed", sheet_seed)
	bm.set_shader_parameter("paper", paper)
	bm.set_shader_parameter("sky_rect", Vector4(panel.position.x, panel.position.y, panel.size.x, panel.size.y))
	bm.set_shader_parameter("sky_pigment", Vector4(panel_ink.r, panel_ink.g, panel_ink.b, 1.0))
	bm.set_shader_parameter("sky_fade", PANEL_FADE)
	bm.set_shader_parameter("margin", 0.0)
	bm.set_shader_parameter("edge_rough", PANEL_ROUGH.x)
	bm.set_shader_parameter("edge_rag", PANEL_ROUGH.y)
	bg.material = bm
	page.add_child(bg)

	# the back gyoji, behind the crowd's edge; the figures, back to front; the front gyoji before them
	for q in gyoji_placed:
		if not q["fig"]["corner"][1]:
			page.add_child(_print_figure(q["fig"]["img"], q["rect"], paper, sheet_seed, q["fig"]["box"], q))
	for j in range(placed.size() - 1, -1, -1):
		var p: Dictionary = placed[j]
		page.add_child(_print_figure(p["fig"]["img"], p["rect"], paper, sheet_seed, p["fig"]["box"]))
	for q in gyoji_placed:
		if q["fig"]["corner"][1]:
			page.add_child(_print_figure(q["fig"]["img"], q["rect"], paper, sheet_seed, q["fig"]["box"], q))

	# the name stamps, over every figure
	var stamp_mat := _ink_material(0.1, 0.22, 0.55, paper.darkened(0.08))
	for p in placed + gyoji_placed:
		var e: Dictionary = p["entry"]
		var s := NameStamp.new()
		s.crowd = self
		s.kanji = str(e["kanji"])
		s.colours = entry_colours(e)
		s.sd = hash(str(e["id"]) + "/stamp")
		s.position = p["tag"].position
		s.size = p["tag"].size
		s.pivot_offset = p["tag"].size * 0.5
		s.rotation = p["turn"]
		s.mouse_filter = Control.MOUSE_FILTER_IGNORE
		s.material = stamp_mat
		page.add_child(s)

	# the strips: their stamps and English
	for st in stamps:
		var e: Dictionary = st[0]
		var r: Rect2 = st[1]
		var s := NameStamp.new()
		s.crowd = self
		s.kanji = str(e["kanji"])
		s.colours = entry_colours(e)
		s.sd = hash(str(e["id"]) + st[3])
		s.position = r.position
		s.size = r.size
		s.pivot_offset = r.size * 0.5
		s.rotation = st[2]
		s.mouse_filter = Control.MOUSE_FILTER_IGNORE
		s.material = stamp_mat
		page.add_child(s)
	var eng := English.new()
	eng.crowd = self
	eng.size = Vector2(page_size)
	eng.mouse_filter = Control.MOUSE_FILTER_IGNORE
	eng.names = english
	eng.material = _ink_material(0.12, 0.2, 0.5, paper.darkened(0.08))
	page.add_child(eng)


## A figure printed on the page at `rect` (ukiyoe_figure.gdshader, washed as the page); `gy` a placed gyoji's entry:
## their rank's robe pattern laid flat on their robe, as on their portrait (ukiyoe_portrait.gd _robe_pattern).
func _print_figure(img: Image, rect: Rect2, paper: Color, sheet_seed: float, span: Vector2, gy := {}) -> TextureRect:
	var r := TextureRect.new()
	r.texture = ImageTexture.create_from_image(img)
	r.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	r.stretch_mode = TextureRect.STRETCH_SCALE
	r.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR
	r.position = rect.position
	r.size = rect.size
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var fm := ShaderMaterial.new()
	fm.shader = load("res://ukiyoe_figure.gdshader")
	fm.set_shader_parameter("paper", paper)
	fm.set_shader_parameter("wash", WASH)
	fm.set_shader_parameter("wash_grey", WASH_GREY)
	fm.set_shader_parameter("print_px", rect.size)
	fm.set_shader_parameter("page_at", rect.position)
	fm.set_shader_parameter("print_u", U)
	fm.set_shader_parameter("seed", sheet_seed)
	fm.set_shader_parameter("regrade", REGRADE)
	fm.set_shader_parameter("robe_span", span)
	var f: Dictionary = gy.get("fig", {})
	if f.get("mask") != null:
		var lk := Dress.look(f["g"])
		if int(lk["pattern"]) > 0:
			var mask: Image = f["mask"]
			mask.generate_mipmaps()
			fm.set_shader_parameter("robe_mask", ImageTexture.create_from_image(mask))
			fm.set_shader_parameter("robe_pattern", int(lk["pattern"]))
			for k in ["pat_top", "pat_bottom", "pat_alt"]:
				fm.set_shader_parameter("robe_" + k, (lk[k] as Color).lerp(Portrait.PY_PAPER, Portrait.PATTERN_TO_PAPER))
			fm.set_shader_parameter("robe_cell", float(lk["cell"]))
			fm.set_shader_parameter("robe_stroke", float(lk["stroke"]))
			fm.set_shader_parameter("robe_seed", float(lk["seed"]))
			fm.set_shader_parameter("robe_px_m", float(f["px_m"]) * float(gy["k"]))
	r.material = fm
	return r


## The gyoji beside the crowd (gyoji_figures, CORNERS), in the crowd's frame before the page's shift: the front ones
## on `front_ground`, the back ones with their head's guard at the mass's top and the size of the row they stand by;
## each slid in behind the crowd's edge at their height (`covered`: the crowd's cells) as far as their head and name
## stamp stay clear, at most GYOJI_TUCK of their width. [{fig, rect, k, head, tag, entry}].
func _place_gyoji(covered: PackedByteArray, gw: int, gh: int, mass: Rect2, front_ground: float, row_step: float) -> Array:
	var out := []
	# the crowd's heads and name stamps, which the front gyoji (standing before the crowd) must leave clear
	var heads := PackedByteArray()
	heads.resize(gw * gh)
	for p in placed:
		var g: float = p["r"] * HEAD_GUARD
		var chin: Vector2 = p["head"] + p["fig"]["chin"] * (p["r"] / p["fig"]["r"])
		var t: Rect2 = p["tag"]
		var lo := Vector2(minf(minf(p["head"].x, chin.x) - g, t.position.x), minf(minf(p["head"].y, chin.y) - g, t.position.y))
		var hi := Vector2(maxf(maxf(p["head"].x, chin.x) + g, t.end.x), maxf(maxf(p["head"].y, chin.y) + g, t.end.y))
		for y in range(maxi(int(lo.y / GRID), 0), mini(int(hi.y / GRID) + 1, gh)):
			for x in range(maxi(int(lo.x / GRID), 0), mini(int(hi.x / GRID) + 1, gw)):
				var q := Vector2((x + 0.5) * GRID, (y + 0.5) * GRID)
				if q.distance_squared_to(Geometry2D.get_closest_point_to_segment(q, p["head"], chin)) <= g * g or t.has_point(q):
					heads[y * gw + x] = 1
	for f in gyoji_figures():
		var side: int = f["corner"][0]
		var k := 1.0
		var y: float = front_ground - f["ground"]
		if not f["corner"][1]:
			for _i in 3:                    # the row they stand by sets their size; their size, where they stand
				y = mass.position.y - (f["head"].y - f["r"] * HEAD_GUARD) * k
				var ri := maxf((front_ground - (y + f["ground"] * k)) / row_step, 0.0)
				k = pow(DEPTH_SHRINK, ri)
		var size: Vector2 = Vector2(f["img"].get_size()) * k
		# the crowd's edge over their height
		var edge := INF if side < 0 else -INF
		for gy in range(clampi(int(y / GRID), 0, gh), clampi(int((y + size.y) / GRID) + 1, 0, gh)):
			for gx in gw:
				var x := gx if side < 0 else gw - 1 - gx
				if covered[gy * gw + x]:
					edge = minf(edge, x * GRID) if side < 0 else maxf(edge, (x + 1) * GRID)
					break
		if is_inf(edge):
			edge = mass.position.x if side < 0 else mass.end.x
		# slid in from just outside the edge while the head (and its name stamp) stay clear of the crowd
		var hr: float = f["r"] * k
		var face := -side                   # facing in
		var tag := stamp_size(TAG_W * GYOJI_TAG_K * hr, given_kanji(f["g"]).length())
		var x0 := 0.0
		var at_head := Vector2.ZERO
		var t_rect := Rect2()
		var tuck := GYOJI_TUCK
		while tuck >= 0.0:
			x0 = edge + tuck * size.x - size.x if side < 0 else edge - tuck * size.x
			at_head = Vector2(x0, y) + f["head"] * k
			var corner := at_head + Vector2(TAG_AT.x * face, TAG_AT.y) * hr
			t_rect = Rect2(Vector2(corner.x - tag.x if face > 0 else corner.x, corner.y), tag)
			if f["corner"][1]:              # in front: their body leaves the crowd's heads and stamps clear
				if _cover(heads, gw, gh, f["img"], Vector2(x0, y), k, true) == 0 \
						and _clash(heads, gw, gh, at_head, at_head, 0.0, t_rect) == 0:
					break
			elif _clash(covered, gw, gh, at_head, at_head + f["chin"] * k, hr * HEAD_GUARD, t_rect) == 0:
				break
			tuck -= 0.02
		out.append({"fig": f, "rect": Rect2(Vector2(x0, y), size), "k": k, "head": at_head, "tag": t_rect,
			"turn": (float(hash(str(f["g"]["id"])) % 1000) / 500.0 - 1.0) * TAG_TURN,
			"entry": {"id": Portrait.GYOJI + str(f["g"]["id"]), "shikona": str(f["g"].get("name", "")),
				"kanji": given_kanji(f["g"]), "gyoji": true}})
	return out


## `c` washed as the page is: OK HSL saturation times w.x, lightness + w.y.
static func washed(c: Color, w: Vector2) -> Color:
	return Color.from_ok_hsl(c.ok_hsl_h, c.ok_hsl_s * w.x, minf(c.ok_hsl_l + w.y, 0.97))


## Covered cells within `g` of the head's segment (cranium centre `c` to `chin`) or in rect `t`.
static func _clash(covered: PackedByteArray, gw: int, gh: int, c: Vector2, chin: Vector2, g: float, t: Rect2) -> int:
	var n := 0
	var lo := Vector2(minf(minf(c.x, chin.x) - g, t.position.x), minf(minf(c.y, chin.y) - g, t.position.y))
	var hi := Vector2(maxf(maxf(c.x, chin.x) + g, t.end.x), maxf(maxf(c.y, chin.y) + g, t.end.y))
	for y in range(maxi(int(lo.y / GRID), 0), mini(int(hi.y / GRID) + 1, gh)):
		for x in range(maxi(int(lo.x / GRID), 0), mini(int(hi.x / GRID) + 1, gw)):
			if not covered[y * gw + x]:
				continue
			var q := Vector2((x + 0.5) * GRID, (y + 0.5) * GRID)
			if q.distance_squared_to(Geometry2D.get_closest_point_to_segment(q, c, chin)) <= g * g or t.has_point(q):
				n += 1
	return n


## Marks the cells figure `img` at `at`, scaled by k, covers; with `count`, marks nothing and counts the marked
## cells it would cover.
static func _cover(covered: PackedByteArray, gw: int, gh: int, img: Image, at: Vector2, k: float, count := false) -> int:
	var n := 0
	var m := img.duplicate() as Image
	var mw := maxi(1, roundi(img.get_width() * k / GRID))
	var mh := maxi(1, roundi(img.get_height() * k / GRID))
	m.resize(mw, mh, Image.INTERPOLATE_BILINEAR)
	var data := m.get_data()
	var ox := roundi(at.x / GRID)
	var oy := roundi(at.y / GRID)
	for y in mh:
		var gy := oy + y
		if gy < 0 or gy >= gh:
			continue
		for x in mw:
			var gx := ox + x
			if gx >= 0 and gx < gw and data[(y * mw + x) * 4 + 3] > 127:
				if count:
					n += covered[gy * gw + gx]
				else:
					covered[gy * gw + gx] = 1
	return n


## The English name's columns (at most two: three words or more join where the two come out most even),
## letters stacked, sized so the longest column fits `max_h` and both fit `w`, then squished down to `squish_h`
## if taller (the letters keep their width): {cols, px (letter size), sy (vertical scale), height}.
static func english_layout(name: String, w: float, max_h: float, squish_h := INF) -> Dictionary:
	var words := Array(name.to_upper().replace("-", " ").split(" ", false))
	var cols: Array = words
	if words.size() > 2:
		var best := 1
		var best_len := INF
		for k in range(1, words.size()):
			var l := maxf(" ".join(PackedStringArray(words.slice(0, k))).length(),
				" ".join(PackedStringArray(words.slice(k))).length())
			if l < best_len:
				best_len = l
				best = k
		cols = [" ".join(PackedStringArray(words.slice(0, best))), " ".join(PackedStringArray(words.slice(best)))]
	var longest := 1
	for c in cols:
		longest = maxi(longest, str(c).length())
	var px := maxi(6, int(minf(max_h / longest, w / (cols.size() + ENG_COL_GAP * (cols.size() - 1)))))
	var sy := minf(1.0, squish_h / (px * longest))
	return {"cols": cols, "px": px, "sy": sy, "height": px * longest * sy}


func _ink_material(thin: float, skip: float, rough: float, thin_ink: Color) -> ShaderMaterial:
	var m := Stamp.ink_material(thin, skip, rough, thin_ink)
	_ink_mats.append(m)
	return m


## banzuke_ink's grain in screen px, kept to the page's print.
func update_ink_scale(ci: CanvasItem) -> void:
	var k := Stamp.ink_scale(ci, U)
	for m in _ink_mats:
		(m as ShaderMaterial).set_shader_parameter("scale", k)


## A name stamp: the stable-tinted box, the kanji down it.
class NameStamp extends Control:
	var crowd
	var kanji := ""
	var colours: Array = [Color.WHITE, Color.BLACK]
	var sd := 0

	func _draw() -> void:
		crowd.update_ink_scale(self)
		Stamp.rough_box(self, size, colours[0], sd, crowd.U)
		var inner := Rect2(Vector2.ZERO, size).grow(-size.x * 0.12)
		BanzukeInk.vertical(self, kanji, inner, colours[1], 0.6, 0.98, 1.6, 0.5, -0.06, true)


## The strips' English names: [layout, top centre, align] each, bold stacked capitals; a shorter column
## sits at the top (align 0) or the bottom (1) of the name's longest.
class English extends Control:
	var crowd
	var names: Array = []

	func _draw() -> void:
		crowd.update_ink_scale(self)
		var f := BanzukeInk.font(crowd.ENG_WEIGHT)
		var cap := BanzukeInk.cap_height(f)
		for n in names:
			var lay: Dictionary = n[0]
			var at: Vector2 = n[1]
			var px: int = lay["px"]
			var cols: Array = lay["cols"]
			var col_w: float = px * (1.0 + crowd.ENG_COL_GAP)
			var x0: float = at.x - col_w * (cols.size() - 1) / 2.0
			var longest := 0
			for c in cols:
				longest = maxi(longest, str(c).length())
			for i in cols.size():
				var col := str(cols[i])
				var sy: float = lay.get("sy", 1.0)
				var drop: float = (longest - col.length()) * px * sy * float(n[2])
				for j in col.length():
					if col[j] == " ":
						continue
					var cw := f.get_char_size(col.unicode_at(j), px).x
					# each letter drawn round its cell's centre, squished by sy
					var mid: float = at.y + drop + (j + 0.5) * px * sy
					draw_set_transform(Vector2(x0 + i * col_w, mid), 0.0, Vector2(1.0, sy))
					draw_char(f, Vector2(-cw / 2.0, cap * px / 2.0), col[j], px, BanzukeInk.INK)
				draw_set_transform(Vector2.ZERO)
