extends RefCounted
## The gyoji as people (data/gyoji.json) and how their rank dresses them.
##
## Ranks are sumo/gyoji.py's (its twin; change both): never stored, the gyoji
## active at a day, earliest `debut` first (ties in file order, none past their
## `retired`), hold seats 0, 1, ...; seats 0-1 tate, 2-4 sanyaku, the rest
## makuuchi. A training replay names its gyoji in meta "gyoji" as a list, from the lowest rank up
## (sumo/gyoji.py training_meta). A honbasho replay names its bout's gyoji in meta "gyoji" (the bout's
## prestige picked them). A gyoji named by none (older replays, nobody serving) is the
## anonymous gyoji (seat -1): colours triadic to the wrestlers, solid robe, plain gunbai.
##
## The seat dresses them (`look`):
##   * the robe's pattern (robe_pattern.gdshaderinc, on each robe part's own toon
##     material), bolder the higher the seat: PATTERNS from the end, seat 0 confetti;
##   * the pattern's colour a shade of the robe's own, `pat_dl` lighter in OK
##     lightness (darker on a light robe; confetti's three shapes each a close step
##     further, CONFETTI_STEP), its
##     hue drifting from the robe's at the head by `pat_turn` toward the tertiary
##     (the hue furthest from skin and robe) at the feet;
##   * every line one weight, `stroke` m (a gyoji's own, within STROKE_SPREAD of it,
##     never under STROKE_MIN), all over the body;
##   * the gunbai's rim and handle in the rank's tassel colours, after real gyoji's:
##     the senior tate purple, the second purple and white, sanyaku red, makuuchi
##     red and white (gunbai.gdshader rim_*): in place of the art's paper outline
##     (`rim_out`), or as a band inside it; the middle the gyoji's own "gunbai".
## The knobs are static vars so a lab can try others (gyoji_lab.gd --dl= --turn= ...).

const Style = preload("res://style.gd")
const Data = preload("res://banzuke_data.gd")
const CanonTime = preload("res://canon_time.gd")

const TATE := 2
const SANYAKU := 3
# robe patterns by boldness, as robe_pattern.gdshaderinc numbers them (sumo/gyoji.py PATTERNS)
const PATTERNS := ["solid", "small_dots", "triangles", "chevrons", "squiggles", "large_dots",
	"seigaiha", "ichimatsu", "confetti"]
const CELLS := [0.1, 0.12, 0.12, 0.11, 0.15, 0.13, 0.17, 0.10, 0.13]   # m, each pattern's cell
const STROKE_MIN := 0.018               # m: no line thinner
const STROKE_SPREAD := 0.3               # a gyoji's line weight: stroke x 1 .. 1 + this, by their id
const CONFETTI_STEP := 1.4             # confetti's squiggles pat_dl x this from the robe, its triangles halfway (dots x 1)
static var pat_dl := 0.09                # OK lightness between the robe and its pattern
static var pat_turn := 0.06              # turns of hue the pattern drifts, head to toe, toward the tertiary
static var stroke := 0.02                # m, the thinnest gyoji's lines
static var rim_out := true               # the gunbai's rim is its outline (else a band inside the paper one)
static var rim_split := 2                # its two colours: 0 radial dashes, 1 dashes along the contour (rim_dashes), 2 left / right
static var rim_dashes := 6               # dashes (pairs) round the contour
const DASH_RES := 256                    # px, the contour bake's square
static var _dash_tex: ImageTexture = null
const PURPLE := Color("8a5fc4")
const RED := Color("e45a48")
const RIM_W := 0.035                     # art uv: the rim's band


## Every gyoji in data/gyoji.json, in file order.
static func roster() -> Array:
	var d = Data._json(Data.data_dir().path_join("gyoji.json"))
	return (d.get("gyoji", []) as Array) if d is Dictionary else []


## The gyoji serving on day number `day`, most senior first, each a copy with
## "seat" and "rank" added.
static func active(day: int) -> Array:
	var on: Array = []
	var all := roster()
	for i in all.size():
		var g: Dictionary = all[i]
		var debut := CanonTime.parse(str(g.get("debut", "0-01-01")))
		if debut > day or (g.has("retired") and CanonTime.parse(str(g["retired"])) <= day):
			continue
		on.append([debut, i, g])
	on.sort_custom(func(a, b): return a[0] < b[0] or (a[0] == b[0] and a[1] < b[1]))
	var out: Array = []
	for k in on.size():
		var g: Dictionary = (on[k][2] as Dictionary).duplicate()
		g["seat"] = k
		g["rank"] = rank_of(k)
		out.append(g)
	return out


## Today's (CanonLedger now()) top `n`, as the banzukes show them.
static func top(n: int) -> Array:
	var led = load("res://canon_ledger.gd").shared()
	return active(int(led.now().x)).slice(0, n)


## The gyoji a replay's meta names (meta "gyoji"), at its bout's instant, or {} for none. `which`: the
## replay's gyoji (gyoji.gd which: 0 the gyoji, 1 a jolting stage's staff gyoji); a honbasho bout names one
## (a string), a training replay a list from the lowest rank up (sumo/gyoji.py training_meta).
static func of_meta(meta: Dictionary, which := 0) -> Dictionary:
	var named = meta.get("gyoji", "")
	var id := ""
	if named is Array:
		id = str(named[which]) if which < named.size() else ""
	elif which == 0 and named != null:
		id = str(named)
	if id == "":
		return {}
	var led = load("res://canon_ledger.gd").shared()
	for g in active(int(led.at_meta(meta).x)):
		if g["id"] == id:
			return g
	for g in roster():     # (named but not serving then: unranked, still themselves)
		if g["id"] == id:
			var c: Dictionary = (g as Dictionary).duplicate()
			c["seat"] = -1
			c["rank"] = ""
			return c
	return {}


static func rank_of(seat: int) -> String:
	if seat < 0:
		return ""
	return "tate" if seat < TATE else ("sanyaku" if seat < TATE + SANYAKU else "makuuchi")


static func pattern_of(seat: int) -> int:
	return 0 if seat < 0 else maxi(PATTERNS.size() - 1 - seat, 1)


## Everything a gyoji's figure wears: "skin", "robe", "gunbai" (the fan's middle), and
## for a seat "pattern" (PATTERNS index), "cell", "pat_top" / "pat_bottom" / "pat_alt",
## "seed", "stroke", "rim" / "rim_alt" (Colors; equal: one colour). `g` a roster entry (with
## "seat" from active(); none: unranked, solid).
static func look(g: Dictionary) -> Dictionary:
	var skin := Color(str(g.get("skin", "#ffab8a")))
	var robe := Color(str(g.get("robe", "#3d4f7a")))
	var seat := int(g.get("seat", -1))
	var out := {"skin": skin, "robe": robe, "gunbai": Color(str(g.get("gunbai", "#ffe08a"))), "pattern": pattern_of(seat),
		"eyes": str(g.get("eyes", "gyoji")), "mouth": str(g.get("mouth", "gyoji"))}   # face art: data/gyoji.json's face_pool
	var rank := rank_of(seat)
	if out["pattern"] == 0:
		return out
	var h := robe.ok_hsl_h
	var sat := robe.ok_hsl_s
	var up := 1.0 if robe.ok_hsl_l < 0.6 else -1.0
	var toward := fposmod(tertiary(skin, robe) - h + 0.5, 1.0) - 0.5     # the short way to the tertiary
	var l := clampf(robe.ok_hsl_l + up * pat_dl, 0.05, 0.95)
	out["pat_top"] = Color.from_ok_hsl(h, sat, l)
	out["pat_bottom"] = Color.from_ok_hsl(fposmod(h + signf(toward) * minf(absf(toward), pat_turn), 1.0), sat, l)
	out["pat_alt"] = Color.from_ok_hsl(h, sat, clampf(robe.ok_hsl_l + up * pat_dl * CONFETTI_STEP, 0.05, 0.95))
	out["cell"] = CELLS[out["pattern"]]
	var id_hash := hash(str(g.get("id", "")))
	out["seed"] = float(id_hash % 1000) / 10.0
	out["stroke"] = maxf(stroke * (1.0 + STROKE_SPREAD * float((id_hash >> 10) % 100) / 99.0), STROKE_MIN)
	match seat:
		0:
			out["rim"] = PURPLE
			out["rim_alt"] = PURPLE
		1:
			out["rim"] = PURPLE
			out["rim_alt"] = Style.PAPER
		_:
			out["rim"] = RED
			out["rim_alt"] = RED if rank == "sanyaku" else Style.PAPER
	return out


## The tertiary hue (OK, turns) for this skin and robe: the hue furthest from both
## (opposite their mean on the OK hue wheel; a quarter turn from the robe when they
## are opposite).
static func tertiary(skin: Color, robe: Color) -> float:
	var mean := Vector2.from_angle(TAU * skin.ok_hsl_h) + Vector2.from_angle(TAU * robe.ok_hsl_h)
	var h := mean.angle() / TAU + 0.5 if mean.length() > 0.3 else robe.ok_hsl_h + 0.25
	return fposmod(h, 1.0)


# each limb's outer side (robe_u0) from its +X (limb_bases): the elbows bend about the
# wearer's right, the knees about their left, so the left arm's and right leg's outer side is -X
const LIMB_U0 := [PI, PI, 0.0, 0.0, 0.0, 0.0, PI, PI]


## Lay look `lk`'s pattern on a gyoji's robe as a garment (robe_pattern.gdshaderinc):
## `limbs` the 8 capsules along their Y in LIMBS order (left arm, right arm, left leg,
## right leg; upper segment then lower, the lower starting where the upper ends),
## placed by limb_bases; `torso` side-to-side capsules (Y across, X up) at rest
## heights `heights` (m). Each part gets its own material. Solid looks leave them be.
static func dress(limbs: Array, torso: Array, heights: Array, lk: Dictionary) -> void:
	if int(lk.get("pattern", 0)) == 0:
		return
	var parts: Array = []
	var before := 0.0
	for k in limbs.size():
		var cap = (limbs[k] as MeshInstance3D).mesh
		var r: float = cap.radius if cap is CapsuleMesh else 0.05
		var seg: float = (cap.height - 2.0 * r) if cap is CapsuleMesh else 0.3
		if k % 2 == 0:
			before = 0.0
		parts.append([limbs[k], 0, r, 0.0, LIMB_U0[k % LIMB_U0.size()], -(before + seg / 2.0)])
		before += seg
	for k in torso.size():
		var cap = (torso[k] as MeshInstance3D).mesh
		var r: float = cap.radius if cap is CapsuleMesh else 0.1
		var c: float = (cap.height / 2.0 - r) if cap is CapsuleMesh else 0.05
		parts.append([torso[k], 1, r, c, 0.0, heights[k] if k < heights.size() else 0.0])
	for e in parts:
		var m := Style.own_material(e[0])
		if m == null:
			continue
		m.set_shader_parameter("robe_pattern", lk["pattern"])
		m.set_shader_parameter("robe_pat_top", lk["pat_top"])
		m.set_shader_parameter("robe_pat_bottom", lk["pat_bottom"])
		m.set_shader_parameter("robe_pat_alt", lk["pat_alt"])
		m.set_shader_parameter("robe_cell", lk["cell"])
		m.set_shader_parameter("robe_stroke", lk["stroke"])
		m.set_shader_parameter("robe_seed", lk["seed"])
		m.set_shader_parameter("robe_map", e[1])
		m.set_shader_parameter("robe_r", e[2])
		m.set_shader_parameter("robe_c", e[3])
		m.set_shader_parameter("robe_u0", e[4])
		m.set_shader_parameter("robe_shift", Vector2(0.0, e[5]))


## The bases for the 8 limb capsules (LIMBS order, `limbs` [a, b, ...] point
## indices into `p`; capsules along their Y from a to b): each limb's two segments
## turned about their own axes so +X lies along the chain's bending axis (upper x
## lower), the same for both, so the robe's pattern runs on across the elbow or knee.
## `left` the wearer's left: a straight limb (no bend to read) eases to it for the
## legs and away from it for the arms, as they bend, and a bend the other way is
## turned to agree, so a pattern never flips round.
static func limb_bases(p: PackedVector3Array, limbs: Array, left: Vector3) -> Array:
	var out: Array = []
	for k in range(0, limbs.size(), 2):
		var a: Vector3 = p[limbs[k][0]]
		var b: Vector3 = p[limbs[k][1]]
		var c: Vector3 = p[limbs[k + 1][1]]
		var fb := -left if k < 4 else left
		var u := b - a
		var l := c - b
		var nb := u.cross(l)
		var scale := maxf(u.length() * l.length(), 1e-6)
		if nb.dot(fb) < 0.0:
			nb = -nb
		var w := clampf(nb.length() / scale / 0.25, 0.0, 1.0)     # (0.25: sin of ~15 deg of bend)
		nb = (nb / scale) * w + fb * (1.0 - w)
		for seg in [u, l]:
			var y: Vector3 = (seg as Vector3).normalized() if (seg as Vector3).length() > 1e-6 else Vector3.UP
			var x := nb - y * y.dot(nb)
			if x.length() < 1e-4:
				x = Vector3.RIGHT.cross(y)
			x = x.normalized()
			out.append(Basis(x, y, x.cross(y)))
	return out


## The gunbai's rim for look `lk` on a gunbai mesh (gunbai.gdshader): none for the anonymous.
static func gunbai_rim(mi: GeometryInstance3D, lk: Dictionary) -> void:
	var on := lk.has("rim")
	mi.set_instance_shader_parameter("rim_w", RIM_W if on else 0.0)
	mi.set_instance_shader_parameter("rim_out", 1.0 if on and rim_out else 0.0)
	mi.set_instance_shader_parameter("rim_split", float(rim_split))
	if on:
		mi.set_instance_shader_parameter("rim_color", lk["rim"])
		mi.set_instance_shader_parameter("rim_alt", lk["rim_alt"])


## Posed figures' gunbai (announcer_figure.gd: the banzukes, the pose library): the
## banzuke's four gyoji poses, most senior first (announcer_poses.gd "gyoji_*", tagged
## "gyoji", edited in the pose library's Announcer tab, which draws the fan too), and how
## each holds the fan: [the forearm's share of the tip's direction, the rest of it] in
## the figure's frame, its face turned to the viewer (+Z), so a hand moved carries it.
const BANZUKE_POSES := ["gyoji_declare", "gyoji_hakkeyoi", "gyoji_ready", "gyoji_bow"]
const GUNBAI_HOLD := {
	"gyoji_declare": [0.6, Vector3.UP],              # the winner's name called: raised high to their side
	"gyoji_hakkeyoi": [0.4, Vector3.UP],             # arm out level, the fan swept up and out
	"gyoji_ready": [0.0, Vector3(-0.3, 1.0, 0.2)],   # held up by the shoulder, as before the charge
	"gyoji_bow": [0.0, Vector3(-0.35, -1.0, 0.2)],   # a bow, the fan hanging from the hand
}
const POSED_GUNBAI := 0.5       # m, the card's size
const POSED_GRIP := 0.31        # share of the art from its centre down to the grip (gyoji.gd)


## A posed figure's gunbai card, in `lk`'s colours (GyojiDress.look; {}: plain).
static func posed_gunbai(lk: Dictionary) -> MeshInstance3D:
	var g := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE * POSED_GUNBAI
	g.mesh = quad
	var gm := gunbai_material(POSED_GUNBAI, POSED_GRIP)
	gm.set_shader_parameter("outline", 0.0)
	g.material_override = gm
	g.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	g.set_instance_shader_parameter("tint", lk.get("gunbai", Color("ffe08a")))
	gunbai_rim(g, lk)
	return g


## Put `g` (posed_gunbai) in the right hand of pose points `p` held as pose `name`
## holds it (GUNBAI_HOLD; others: upright). Returns the fan's top, in `g`'s parent's frame.
static func hold_gunbai(g: Node3D, p: PackedVector3Array, name: String) -> Vector3:
	const Rig = preload("res://announcer_rig.gd")
	var hold: Array = GUNBAI_HOLD.get(name, [0.0, Vector3.UP])
	var k: float = hold[0]
	var fore := (p[Rig.HAND_R] - p[Rig.ELB_R]).normalized()
	var tip: Vector3 = (fore * k + (hold[1] as Vector3).normalized() * (1.0 - k)).normalized()
	var normal: Vector3 = (Vector3.BACK - tip * tip.dot(Vector3.BACK)).normalized()
	var centre: Vector3 = p[Rig.HAND_R] + tip * POSED_GUNBAI * POSED_GRIP + normal * 0.05
	g.transform = Transform3D(Basis(tip.cross(normal), tip, normal), centre)
	return centre + tip * POSED_GUNBAI * 0.5


## The gunbai art as a two-sided flat card (gunbai.gdshader: icon_decal's look, depth
## tested and writing depth where solid, gunbai_depth.gdshader, unlike the event icons'
## billboards), `size` m square, gripped `grip` of it below its centre. Drawn after the
## face art (face.gd, 0..2), before the ink lines (ink_view.gd, 8).
static func gunbai_material(size: float, grip: float) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://gunbai.gdshader")
	m.render_priority = 7
	var d := ShaderMaterial.new()
	d.shader = load("res://gunbai_depth.gdshader")
	d.render_priority = 7
	m.next_pass = d
	for k in [m, d]:
		k.set_shader_parameter("card_size", size)
		k.set_shader_parameter("grip", Vector2(0.5, 0.5 + grip))
	var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/gunbai.png").simplify_path()
	if FileAccess.file_exists(path):
		var img := Image.load_from_file(path)
		# clear pixels take their edge colour, so filtering never pulls in their
		# (maybe black) rgb as a dark fringe
		img.fix_alpha_edges()
		img.generate_mipmaps()
		var tex := ImageTexture.create_from_image(img)
		m.set_shader_parameter("icon", tex)
		d.set_shader_parameter("icon", tex)
		m.set_shader_parameter("rim_dash", gunbai_dashes(img))
	return m


## The gunbai art's dash phase along its outline (gunbai.gdshader rim_split 1), baked
## once from `art` (the icon) at DASH_RES: the outline traced (Moore neighbours, round
## the art's inside pixels), each pixel given the arc length of its nearest outline
## pixel (a breadth-first flood out from them), as cos / sin of rim_dashes turns round
## the whole length in r / g (so it filters smoothly and closes without a seam).
static func gunbai_dashes(art: Image) -> ImageTexture:
	if _dash_tex != null:
		return _dash_tex
	var n := DASH_RES
	var img := art.duplicate() as Image
	img.clear_mipmaps()
	img.convert(Image.FORMAT_RGBA8)
	img.resize(n, n, Image.INTERPOLATE_BILINEAR)
	var inside := PackedByteArray()
	inside.resize(n * n)
	var start := -1
	for y in n:
		for x in n:
			if img.get_pixel(x, y).a > 0.5:
				inside[y * n + x] = 1
				if start < 0:
					start = y * n + x
	var tex := Image.create(n, n, false, Image.FORMAT_RG8)
	if start < 0:
		_dash_tex = ImageTexture.create_from_image(tex)
		return _dash_tex
	# Moore-neighbour trace, clockwise, entering the start from its (outside) west
	var dirs := [Vector2i(-1, 0), Vector2i(-1, -1), Vector2i(0, -1), Vector2i(1, -1),
		Vector2i(1, 0), Vector2i(1, 1), Vector2i(0, 1), Vector2i(-1, 1)]
	var s0 := Vector2i(start % n, start / n)
	var path: Array[Vector2i] = [s0]
	var cur := s0
	var back := s0 + Vector2i(-1, 0)
	for _step in n * n:
		var i0 := dirs.find(back - cur)
		var found := false
		for j in range(1, 9):
			var dv: Vector2i = dirs[(i0 + j) % 8]
			var q := cur + dv
			if q.x >= 0 and q.y >= 0 and q.x < n and q.y < n and inside[q.y * n + q.x] == 1:
				back = cur + dirs[(i0 + j - 1) % 8]
				cur = q
				found = true
				break
		if not found or (cur == s0 and path.size() > 2):
			break
		path.append(cur)
	var arc := PackedFloat32Array()
	arc.resize(path.size())
	var total := 0.0
	for k in path.size():
		if k > 0:
			total += Vector2(path[k] - path[k - 1]).length()
		arc[k] = total
	total += Vector2(path[0] - path[path.size() - 1]).length()
	# flood out from the outline: each pixel its nearest outline pixel's arc length
	var src := PackedInt32Array()
	src.resize(n * n)
	src.fill(-1)
	var queue := PackedInt32Array()
	for k in path.size():
		var at := path[k].y * n + path[k].x
		if src[at] < 0:
			src[at] = k
			queue.append(at)
	var head := 0
	while head < queue.size():
		var at := queue[head]
		head += 1
		var x := at % n
		var y := at / n
		for dv in dirs:
			var qx: int = x + dv.x
			var qy: int = y + dv.y
			if qx < 0 or qy < 0 or qx >= n or qy >= n:
				continue
			var qi := qy * n + qx
			if src[qi] < 0:
				src[qi] = src[at]
				queue.append(qi)
	for y in n:
		for x in n:
			var k := src[y * n + x]
			var ph := TAU * rim_dashes * (arc[k] / total if k >= 0 else 0.0)
			tex.set_pixel(x, y, Color(0.5 + 0.5 * cos(ph), 0.5 + 0.5 * sin(ph), 0.0))
	_dash_tex = ImageTexture.create_from_image(tex)
	return _dash_tex
