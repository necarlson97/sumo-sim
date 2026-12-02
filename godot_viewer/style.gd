extends RefCounted
## The viewer's look in one place, shared by the arena, the portraits and the UI.
##
## Corporate-Memphis flat colour: warm grays and light pastel hues, big corner
## radii, bold geometric sans-serif type. 3D shading is soft and illustrated
## (toon.gdshader and friends): a gentle lit/shade split with light lilac
## shadows, paper grain, faint hatching and a soft ink outline.

const INK := Color("2e2f45")
const INK_SOFT := Color("6b6c80")
const PAPER := Color("fbf8f3")
const GRAY_1 := Color("f1ede7")
const GRAY_2 := Color("e2ddd5")
const GRAY_3 := Color("bdb7ad")
const CORAL := Color("ff8a6b")
const PEACH := Color("ffc2ad")
const BUTTER := Color("ffe08a")
const MINT := Color("9fe0c4")
const SKY := Color("a9c9ff")
const LILAC := Color("cfb8ea")
const SHADE := Color(0.74, 0.72, 0.86)     # what lit colours multiply toward in shade
const AMBIENT := Color(0.86, 0.85, 0.95)
const HORIZON := Color(0.94, 0.91, 0.87)
const SKY_TOP := Color(0.80, 0.84, 0.95)

const FONT_NAMES := ["Poppins", "Montserrat", "Nunito Sans", "Nunito", "Lato", "Inter", "Liberation Sans", "DejaVu Sans"]
const TRAIT_HUES := [LILAC, MINT, PEACH, SKY, BUTTER]

# Skin: each wrestler's tone from the roster (a point t along the Monk scale,
# MONK below mirrors SKIN_GRADIENT in sumo/roster.py) is redrawn at the same t
# along a Memphis gradient of hues; their mawashi is its complement.
const MONK := ["#f6ede4", "#f3e7db", "#f7ead0", "#eadaba", "#d7bd96",
	"#a07e56", "#825c43", "#604134", "#3a312a", "#292420"]
const MEMPHIS_SKIN := ["#ffc98b", "#ffab8a", "#f78f9b", "#e48dc6", "#b896ea",
	"#8fa2f2", "#6fb6e6", "#5fc4c0", "#6fc79a"]
const MIN_HUE_GAP := 0.12     # hue turns kept between two wrestlers in a bout
const FOOT_ROUND := 0.8      # feet's edge radius, as a share of the sole's half-thickness

const MSDF_PX_RANGE := 16       # distance-field fonts' range (px in their atlas)

static var _fonts := {}
static var _materials := {}
static var _shaders := {}
static var _theme: Theme


## Bold sans-serif by default; the first family in FONT_NAMES that is installed.
## `msdf`: rendered from a multichannel signed distance field instead, sharp at
## any scale, and letting a shader read each glyph's edge distance (the ink
## shaders roughen edges with it; see banzuke_ink.gdshader `msdf_px_range`).
static func font(weight := 800, msdf := false) -> Font:
	var key := "%d%s" % [weight, "m" if msdf else ""]
	if not _fonts.has(key):
		var f := SystemFont.new()
		f.font_names = PackedStringArray(FONT_NAMES)
		f.font_weight = weight
		f.antialiasing = TextServer.FONT_ANTIALIASING_GRAY
		if msdf:
			f.multichannel_signed_distance_field = true
			f.msdf_pixel_range = MSDF_PX_RANGE
		_fonts[key] = f
	return _fonts[key]


## A flat rounded box. `pad` is the content margin (x, y).
static func box(bg: Color, radius := 18, pad := Vector2(12, 8)) -> StyleBoxFlat:
	var s := StyleBoxFlat.new()
	s.bg_color = bg
	s.set_corner_radius_all(radius)
	s.corner_detail = 10
	s.content_margin_left = pad.x
	s.content_margin_right = pad.x
	s.content_margin_top = pad.y
	s.content_margin_bottom = pad.y
	s.anti_aliasing = true
	return s


## A flat Memphis drop shadow: solid, offset straight down, no blur.
static func with_shadow(s: StyleBoxFlat, offset := Vector2(0, 6), alpha := 0.10) -> StyleBoxFlat:
	s.shadow_color = Color(INK, alpha)
	s.shadow_offset = offset
	s.shadow_size = 1
	return s


static func label(text: String, size := 14, color := INK, weight := 800) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_override("font", font(weight))
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", color)
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return l


## A pastel hue for a colour from the data (stable belts, ...): same hue, light.
static func pastel(c: Color, lightness := 0.82, saturation := 0.45) -> Color:
	return Color.from_hsv(c.h, minf(c.s, saturation), lightness)


static func theme() -> Theme:
	if _theme == null:
		_theme = Theme.new()
		_theme.default_font = font(600)
		_theme.default_font_size = 14
		_theme.set_color("font_color", "Label", INK)
		# tooltip popups don't inherit the root window's theme, so style them on
		# the default theme too
		for t in [_theme, ThemeDB.get_default_theme()]:
			t.set_stylebox("panel", "TooltipPanel", with_shadow(box(INK, 16, Vector2(14, 12)), Vector2(0, 5), 0.18))
			t.set_color("font_color", "TooltipLabel", PAPER)
			t.set_font("font", "TooltipLabel", font(600))
	return _theme


# ---------------------------------------------------------------------- 3D

static func shader(name: String) -> Shader:
	if not _shaders.has(name):
		_shaders[name] = load("res://%s.gdshader" % name)
	return _shaders[name]


## Toon material for a body part of colour `c`, with its ink outline. `body`: a
## body's part (a wrestler's, the gyoji's, what hangs off them): after everything
## opaque it marks where it is seen in the stencil (body_mark.gdshader), then its
## outline carries on along wherever it meets other geometry
## (outline_through.gdshader, which needs the mesh's shape: body_part() sets both).
static func toon(c: Color, outline_width := 0.010, body := false) -> ShaderMaterial:
	var key := "%s/%.4f/%s/%s" % [c.to_html(), outline_width, body, body and screen_outlines()]
	if not _materials.has(key):
		var m := ShaderMaterial.new()
		m.shader = shader("toon")
		m.set_shader_parameter("albedo", c)
		m.set_shader_parameter("shade", SHADE)
		var last: Material = m
		var line := line_color(c)
		if body and screen_outlines():
			# the lines come from the screen-space passes instead (screen_outline()),
			# which read the body's stencil mark
			m.set_shader_parameter("line_kind", 2 if outline_width > 0.0 else 1)
			var marked := ShaderMaterial.new()
			marked.shader = shader("body_mark")
			marked.render_priority = -110
			m.next_pass = marked
			_materials[key] = m
			return m
		if outline_width > 0.0:
			var o := ShaderMaterial.new()
			o.shader = shader("outline")
			o.set_shader_parameter("color", line)
			o.set_shader_parameter("width", outline_width)
			last.next_pass = o
			last = o
		if body:
			var mark := ShaderMaterial.new()
			mark.shader = shader("body_mark")
			mark.render_priority = -110     # every body marked before any line reads the marks,
			last.next_pass = mark           # and before anything else rewrites them (drive_echo.gd)
			last = mark
			if outline_width > 0.0:
				var t := ShaderMaterial.new()
				t.shader = shader("outline_through")
				t.set_shader_parameter("color", line)
				t.set_shader_parameter("width", outline_width)
				t.render_priority = -100
				for a in OS.get_cmdline_user_args():    # this pass coloured (outline_through.gdshader)
					if a == "--outline-debug" or a.begins_with("--outline-debug="):
						t.set_shader_parameter("debug", int(a.get_slice("=", 1)) if "=" in a else 1)
				last.next_pass = t
				last = t
				if outline_over():
					var late := ShaderMaterial.new()     # over its own face art
					late.shader = shader("outline_late")
					late.set_shader_parameter("color", line)
					late.set_shader_parameter("width", outline_width)
					late.render_priority = 9     # after face.gd's layers and the nosebleed (2), before the icons (10)
					last.next_pass = late
		_materials[key] = m
	return _materials[key]


## Bodies' outlines found in screen space (screen_outline_seedline.gdshaderinc) instead
## of hulls, for materials made now (outline_mode()).
static func screen_outlines() -> bool:
	return outline_mode() != "hull"


## Whether bodies' materials made now get screen-space outlines: only where the camera
## drawing them runs the screen passes. The replay viewer (not embedded) turns it on
## for its scene; its stat-card portraits (portrait.gd) turn it off while they build,
## and every other scene, an embedded viewer's (replay grid cells, showcase, announcer)
## included, keeps the hulls. (Line colours and the compute pass are shared statics:
## one screen-outlined view at a time.)
static var screen_scope := false


## In screen_scope: `seeds` (the default: compute passes seed the lines,
## screen_outline_fx.gd, screen_outline_seedline.gdshaderinc; docs/screen_outlines.md)
## or `hull`, by `--outlines=`
## (the last wins: snip_check.py adds --outlines=hull after a snip's own). Outside it, `hull`.
static func outline_mode() -> String:
	if not screen_scope:
		return "hull"
	var mode := "seeds"
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--outlines="):
			mode = a.get_slice("=", 1)
	return "hull" if mode == "hull" else "seeds"


## The full-screen passes that draw bodies' outlines in screen space
## (screen_outline_seedline.gdshaderinc), to add anywhere in the camera's world (null
## with hulls). `--outline-debug[=N]` shows what they read.
static func screen_outline() -> MeshInstance3D:
	if not screen_outlines():
		return null
	var q := QuadMesh.new()
	q.size = Vector2(2, 2)
	var mi := MeshInstance3D.new()
	mi.name = "ScreenOutline"
	mi.mesh = q
	mi.extra_cull_margin = 16384.0
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var m: ShaderMaterial = null
	var last: ShaderMaterial = null
	# off the bodies (stencilled) first, then on them: lines on a body lie over the
	# silhouette lines under them (a front wrestler's over the other's outline), and
	# the on-body pass's faint ink, drawn first, wrote a nearer depth that then threw
	# out the full silhouette ink beneath it (light specks inside the line)
	# Each its own priority, in that order: at one priority Godot sorts transparent
	# draws by distance, and three passes on one quad have one distance, so their
	# order could change from frame to frame; the depth-only pass then ran before the
	# on-body one, whose ink (written further back) failed the depth test: a line over
	# another body flickered out as the camera moved. All after face.gd's layers and
	# the nosebleed (2), before the icons (10).
	var priority := [7, 8, 9]
	var names := ["screen_outline", "screen_outline_body", "screen_outline_depth"]
	for i in names.size():
		var pass_m := ShaderMaterial.new()
		pass_m.shader = shader(names[i])
		pass_m.set_shader_parameter("ink", INK)
		pass_m.render_priority = priority[i]
		for a in OS.get_cmdline_user_args():
			if a == "--outline-debug" or a.begins_with("--outline-debug="):
				pass_m.set_shader_parameter("debug", int(a.get_slice("=", 1)) if "=" in a else 1)
			elif a.begins_with("--outline-soft="):     # how soft its edges, px
				pass_m.set_shader_parameter("soft", float(a.get_slice("=", 1)))
		if m == null:
			m = pass_m
		else:
			last.next_pass = pass_m
		last = pass_m
		_outline_mats.append(pass_m)
		var fx = screen_outline_fx()
		pass_m.set_shader_parameter("seed_a_tex", fx.seed_a_tex)
		pass_m.set_shader_parameter("seed_b_tex", fx.seed_b_tex)
		pass_m.set_shader_parameter("field_tex", fx.field_tex)
		pass_m.set_shader_parameter("prio_tex", fx.prio_tex)
		pass_m.set_shader_parameter("fx_set", true)
	_push_line_colors()
	mi.material_override = m
	return mi


static var _screen_fx: CompositorEffect = null


## Frees the screen outlines' compute passes and forgets their materials and colours
## (the replay viewer, leaving the tree). Statics outlive the renderer at quit: held
## there, they crashed it.
static func release_screen_outlines() -> void:
	if _screen_fx != null:
		_screen_fx.release()
		_screen_fx = null
	_outline_mats.clear()
	_line_colors.clear()


## The screen outlines' compute passes (screen_outline_fx.gd), one shared effect:
## put screen_outline_compositor() on the camera.
static func screen_outline_fx() -> CompositorEffect:
	if _screen_fx == null:
		_screen_fx = load("res://screen_outline_fx.gd").new()
	return _screen_fx


## A Compositor running the screen outlines' compute passes, for the camera that
## draws them (null with hulls).
static func screen_outline_compositor() -> Compositor:
	if outline_mode() != "seeds":
		return null
	var c := Compositor.new()
	c.compositor_effects = [screen_outline_fx()]
	return c


## The ink outline's colour for a body part of colour `c`.
static func line_color(c: Color) -> Color:
	return c.darkened(0.55).lerp(INK, 0.4).lerp(c, 1.0 / 3.0)


## The face art's ink (face.gd tint()) on skin `skin`: its outline's colour,
## FACE_INK_DARKER darker in OKLab lightness, so the face reads in the skin's hue.
const FACE_INK_DARKER := 0.10
static func face_ink(skin: Color) -> Color:
	var l := line_color(skin)
	return Color.from_ok_hsl(l.ok_hsl_h, l.ok_hsl_s, l.ok_hsl_l * (1.0 - FACE_INK_DARKER))


## Bodies' outlines drawn over their own face art (outline_late.gdshader) and
## over the floor icons (event_icons.gd draws them before the lines along the
## clay). On; --outline-over=0 turns it off, to compare.
static func outline_over() -> bool:
	return not "--outline-over=0" in OS.get_cmdline_user_args()


## `mi` drawn as a body's part of colour `c` (toon with `body`), told its own shape.
static func body_part(mi: MeshInstance3D, c: Color, outline_width := 0.010, tag := true) -> void:
	mi.material_override = toon(c, outline_width, true)
	outline_shape(mi)
	if tag and screen_outlines():
		screen_tag(mi, 3, c)     # "other" (the gyoji); the replay viewer tags wrestlers' parts itself


static var _line_colors := {}          # screen outlines: wrestler -> [line colour per slot]
static var _outline_mats: Array = []   # the screen outline passes, told the colours


## Tags body part `mi` for the screen-space outlines: wrestler `id` (a 0, b 1,
## others 3) and a slot for its line colour, line_color(c), the hull's exact ink, so
## the line is the hull's colour whatever the light (it was the lit colour on screen,
## darkened: lighter than the hull's, and specked where that pixel was atypical).
## Four slots a wrestler; past that, the nearest colour's. `own`: a slot of its own
## (while there is room), for a line recoloured on its own (set_line_slot: a holding
## hand's glow, grip_glow.gd); the mesh's metas "line_id" / "line_slot" / "line_base"
## say which (slot -1: none of its own).
static func screen_tag(mi: MeshInstance3D, id: int, c: Color, own := false) -> void:
	var lc := line_color(c)
	var list: Array = _line_colors.get(id, [])
	var slot := -1
	var best := 1e9
	for i in list.size():
		var d: float = Vector3(list[i].r - lc.r, list[i].g - lc.g, list[i].b - lc.b).length()
		if d < best:
			best = d
			slot = i
	var owned := own and list.size() < 4
	if owned or best > 1e-4 and list.size() < 4:     # its own, or a new colour, and room for it
		list.append(lc)
		slot = list.size() - 1
	_line_colors[id] = list
	mi.set_instance_shader_parameter("line_id", float(id * 4 + slot))
	mi.set_meta("line_id", id)
	mi.set_meta("line_slot", slot if owned else -1)
	mi.set_meta("line_base", lc)
	_push_line_colors()


## Recolours wrestler `id`'s line slot `slot` (screen_tag's `own`) to `c`.
static func set_line_slot(id: int, slot: int, c: Color) -> void:
	var list: Array = _line_colors.get(id, [])
	if slot < 0 or slot >= list.size() or list[slot] == c:
		return
	list[slot] = c
	_push_line_colors()


static func _push_line_colors() -> void:
	var arr := PackedColorArray()
	arr.resize(32)
	for id in _line_colors:
		var list: Array = _line_colors[id]
		for i in list.size():
			arr[(int(id) + 1) * 4 + i] = list[i]     # (the shader's body code kp = id + 1; Godot makes a Color linear on its way into a vec4 uniform: converting here too made the ink near black)
	for m in _outline_mats:
		if is_instance_valid(m):
			m.set_shader_parameter("line_colors", arr)
			m.set_shader_parameter("line_colors_set", true)


## Hands `mi` its mesh's shape for outline_through.gdshader (`outline_shape`,
## `outline_box`, `outline_round`): a capsule, sphere, box or rounded_box(); any
## other mesh gets none, and so no line through other geometry.
static func outline_shape(mi: MeshInstance3D) -> void:
	var m := mi.mesh
	var shape := Vector4.ZERO
	if m is CapsuleMesh:
		shape = Vector4(1, m.radius, maxf(m.height / 2.0 - m.radius, 0.0), 0)
	elif m is SphereMesh:
		shape = Vector4(2, m.radius, 0, 0)
	elif m is BoxMesh:
		shape = Vector4(3, 0, 0, 0)
		mi.set_instance_shader_parameter("outline_box", m.size / 2.0)
	elif m != null and m.has_meta("rounded_box"):
		shape = Vector4(3, 0, 0, 0)
		mi.set_instance_shader_parameter("outline_box", m.get_meta("rounded_box"))
		mi.set_instance_shader_parameter("outline_round", m.get_meta("round"))
	mi.set_instance_shader_parameter("outline_shape", shape)


## `mi`'s material made its own: a copy (with its own copies of its next passes,
## the ink outline), so per-mesh uniforms (bruises.gd, skin.gd) don't reach the
## other meshes sharing the cached one. A mesh already given its own keeps it.
## Null for anything but a ShaderMaterial override.
static func own_material(mi: MeshInstance3D) -> ShaderMaterial:
	var m = mi.material_override
	if not m is ShaderMaterial:
		return null
	if m.has_meta("own"):
		return m
	var mine: ShaderMaterial = m.duplicate()
	var at: Material = mine
	while at.next_pass:
		at.next_pass = at.next_pass.duplicate()
		at = at.next_pass
	mine.set_meta("own", true)
	mi.material_override = mine
	return mine


## A box of half-extents `half` with every edge and corner rounded to `radius`,
## smooth-normalled so the ink outline wraps it without splitting. `steps`:
## segments across each quarter-round.
##
## Each face of the plain box is gridded (a flat middle plus angle-even samples
## across the bands within `radius` of its edges) and every grid point pushed
## onto the rounded surface: clamp it into the inner box, then step `radius`
## out along the way it was clamped.
static func rounded_box(half: Vector3, radius: float, steps := 4) -> ArrayMesh:
	var r := minf(radius, minf(half.x, minf(half.y, half.z)))
	var inner := half - Vector3.ONE * r
	var axes: Array[PackedFloat32Array] = []
	for a in 3:
		var vals := PackedFloat32Array()
		for k in range(steps, -1, -1):
			vals.append(-(inner[a] + r * tan(PI / 4.0 * k / steps)))
		for k in range(0 if inner[a] > 0.0 else 1, steps + 1):
			vals.append(inner[a] + r * tan(PI / 4.0 * k / steps))
		axes.append(vals)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var base := 0
	for a in 3:
		var u := (a + 1) % 3
		var v := (a + 2) % 3
		var nu := axes[u].size()
		var nv := axes[v].size()
		for s in [-1.0, 1.0]:
			for j in nv:
				for i in nu:
					var q := Vector3.ZERO
					q[a] = s * half[a]
					q[u] = axes[u][i]
					q[v] = axes[v][j]
					var c := q.clamp(-inner, inner)
					var n := (q - c).normalized()
					st.set_normal(n)
					st.add_vertex(c + n * r)
			# Godot's front faces wind clockwise seen from outside; (u, v, a) is
			# right-handed, so the +a face takes its quads one way and -a the other
			for j in nv - 1:
				for i in nu - 1:
					var p := base + j * nu + i
					var quad := [p, p + nu, p + 1, p + 1, p + nu, p + nu + 1] if s > 0.0 \
						else [p, p + 1, p + nu, p + 1, p + nu + 1, p + nu]
					for idx in quad:
						st.add_index(idx)
			base += nu * nv
	var mesh := st.commit()
	mesh.set_meta("rounded_box", half)     # its shape, for outline_shape()
	mesh.set_meta("round", r)
	return mesh


## The arena's sky, ambient light and soft sun, for a world or a portrait.
## `transparent`: clear to alpha (portraits) instead of drawing the sky.
static func environment(transparent := false) -> Environment:
	var e := Environment.new()
	if transparent:
		e.background_mode = Environment.BG_CLEAR_COLOR
	else:
		var sky_mat := ShaderMaterial.new()
		sky_mat.shader = shader("sky")
		sky_mat.set_shader_parameter("horizon", HORIZON)
		sky_mat.set_shader_parameter("top", SKY_TOP)
		var sky := Sky.new()
		sky.sky_material = sky_mat
		e.background_mode = Environment.BG_SKY
		e.sky = sky
	e.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	e.ambient_light_color = AMBIENT
	e.ambient_light_energy = 0.30
	e.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	return e


static func sun(pitch_deg := -50.0, yaw_deg := 35.0) -> DirectionalLight3D:
	var s := DirectionalLight3D.new()
	s.rotation = Vector3(deg_to_rad(pitch_deg), deg_to_rad(yaw_deg), 0)
	s.light_color = Color(1.0, 0.98, 0.95)
	s.light_energy = 0.85
	s.shadow_enabled = true
	s.shadow_opacity = 0.7
	s.shadow_blur = 2.0
	s.directional_shadow_max_distance = 18.0
	return s


## A MeshInstance3D for one replay geom (sphere / capsule / box), toon-shaded in
## its replay colour and placed in its body's frame.
static func geom_mesh(g: Dictionary) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var size: Array = g["size"]
	match g["type"]:
		"sphere":
			var s := SphereMesh.new()
			s.radius = size[0]
			s.height = 2.0 * size[0]
			mi.mesh = s
		"capsule":
			var c := CapsuleMesh.new()
			c.radius = size[0]
			c.height = size[1]
			c.radial_segments = 48     # fine enough for the skin's dents (skin.gd)
			c.rings = 24
			mi.mesh = c
		"box":
			var full := Vector3(size[0], size[1], size[2])
			var gname: String = g["name"]
			if gname.ends_with("foot_l") or gname.ends_with("foot_r"):
				# drawn soft-edged; the collider stays a plain box
				mi.mesh = rounded_box(full / 2.0, FOOT_ROUND * minf(full.x, minf(full.y, full.z)) / 2.0)
			else:
				var b := BoxMesh.new()
				b.size = full
				mi.mesh = b
	var rgba: Array = g["rgba"]
	body_part(mi, Color(rgba[0], rgba[1], rgba[2]), 0.010, false)     # (tagged by the caller: replay_viewer.gd)
	var q: Array = g["quat"]
	var p: Array = g["pos"]
	mi.transform = Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
	return mi


# ---------------------------------------------------------------------- skin

## Where along the Monk scale `c` lies, 0 (lightest) .. 1 (darkest).
static func monk_t(c: Color) -> float:
	var best := INF
	var best_t := 0.5
	for i in MONK.size() - 1:
		var a := Color(MONK[i])
		var b := Color(MONK[i + 1])
		var ab := Vector3(b.r - a.r, b.g - a.g, b.b - a.b)
		var ac := Vector3(c.r - a.r, c.g - a.g, c.b - a.b)
		var u := clampf(ac.dot(ab) / maxf(ab.length_squared(), 1e-9), 0.0, 1.0)
		var d := (ac - ab * u).length_squared()
		if d < best:
			best = d
			best_t = (i + u) / (MONK.size() - 1)
	return best_t


static func memphis_skin(t: float) -> Color:
	var x := clampf(t, 0.0, 1.0) * (MEMPHIS_SKIN.size() - 1)
	var i := mini(int(x), MEMPHIS_SKIN.size() - 2)
	return Color(MEMPHIS_SKIN[i]).lerp(Color(MEMPHIS_SKIN[i + 1]), x - i)


## A skin for a body's place in the league (0 smallest .. 1 biggest): mostly by
## weight, a quarter by height. The walk lab's grid and body-randomized
## (made-up) wrestlers in replays use it, so size reads at a glance.
static func size_skin(height_t: float, weight_t: float) -> Color:
	return memphis_skin(0.1 + 0.8 * weight_t).lerp(memphis_skin(height_t), 0.25)


## The mawashi for a skin: the opposite hue, deeper and more saturated.
static func complement(skin: Color) -> Color:
	return Color.from_hsv(fposmod(skin.h + 0.5, 1.0), 0.62, 0.66)


## The gyoji's skin for wrestlers of these skin colours: "triadic" to them, on
## the far side of the hue wheel from two (equally far from both), or 60 degrees
## round from a lone one; their mean saturation and value.
static func gyoji_skin(skins: Array) -> Color:
	if skins.is_empty():
		skins = [CORAL]
	var s := 0.0
	var v := 0.0
	for c in skins:
		s += (c as Color).s
		v += (c as Color).v
	s /= skins.size()
	v /= skins.size()
	var h: float = (skins[0] as Color).h + 1.0 / 6.0
	if skins.size() >= 2:
		var mean := Vector2.ZERO
		for c in skins:
			mean += Vector2(cos(TAU * (c as Color).h), sin(TAU * (c as Color).h))
		h = (atan2(mean.y, mean.x) if mean.length() > 1e-4 else TAU * (skins[0] as Color).h + PI / 2.0) / TAU + 0.5
	return Color.from_hsv(fposmod(h, 1.0), s, v)


## The gyoji's head in their standing pose (gyoji.gd "start"), from the point
## they stand on: +Y up, +Z the way they face. Where a goto stage's facing
## target puts it (gyoji.gd post mode, event_icons.gd's star).
const GYOJI_HEAD := Vector3(0.0, 1.47, 0.22)


## The gyoji's robe for wrestlers of these skin colours (whether or not the
## gyoji is shown): the complement of gyoji_skin.
static func gyoji_robe(skins: Array) -> Color:
	return complement(gyoji_skin(skins))


## `c` with its hue moved, in turn, at least MIN_HUE_GAP away from each of
## `others` that is closer (away from the side it is on; a match goes up the
## wheel): how two wrestlers of the same colour, or the two gyoji, are told apart.
static func hue_apart(c: Color, others: Array) -> Color:
	for o in others:
		var gap := fposmod(c.h - (o as Color).h + 0.5, 1.0) - 0.5
		if absf(gap) < MIN_HUE_GAP:
			c = Color.from_hsv(fposmod((o as Color).h + (MIN_HUE_GAP if gap >= 0.0 else -MIN_HUE_GAP), 1.0), c.s, c.v)
	return c


## Whether the replay marks wrestler `prefix` as a prop (replay.py "props": not
## the one being trained, nor a bout's wrestler): drawn in greys, with no card.
static func is_prop(data: Dictionary, prefix: String) -> bool:
	return prefix in data.get("props", [])


## Recolour a parsed replay in place: every wrestler's skin geoms get their
## Memphis tone and the mawashi its complement (a prop: a grey of the skin's
## lightness and a darker one, and "prop": true). Fills data["looks"]:
## prefix -> {"skin": Color, "belt": Color}, which cards and icons use.
static func recolor(data: Dictionary) -> void:
	var looks := {}
	var order: Array = []
	# a made-up wrestler from body randomization (live.py's meta.body) has no
	# skin of its own: colour it by size instead
	var sized := {}
	var raw_body = data.get("meta", {}).get("body", {})   # gate_replays.py: the eval body's name
	var body: Dictionary = raw_body if raw_body is Dictionary else {}
	if body.get("difficulty", body.get("level")) != null and body.has("size_t") and body.has("prefix"):
		sized[str(body["prefix"])] = size_skin(float(body["size_t"][0]), float(body["size_t"][1]))
	for g in data["geoms"]:
		var gname: String = g["name"]
		if not gname.ends_with("_head"):
			continue
		var prefix := gname.trim_suffix("head")
		var rgba: Array = g["rgba"]
		var skin := memphis_skin(monk_t(Color(rgba[0], rgba[1], rgba[2])))
		if sized.has(prefix):
			skin = sized[prefix]
		if is_prop(data, prefix):
			# a prop (never trained: a frozen policy or the stage holds it) in greys
			var l := skin.get_luminance()
			looks[prefix] = {"skin": Color(l, l, l), "belt": Color(l, l, l).darkened(0.55), "prop": true}
			continue
		# keep opponents apart so it's always clear whose hand / icon is whose
		skin = hue_apart(skin, order.map(func(o): return looks[o]["skin"]))
		looks[prefix] = {"skin": skin, "belt": complement(skin)}
		order.append(prefix)
	for g in data["geoms"]:
		var gname: String = g["name"]
		var prefix := gname.substr(0, gname.find("_") + 1)
		if looks.has(prefix):
			var c: Color = looks[prefix]["belt" if gname.ends_with("mawashi") else "skin"]
			g["rgba"] = [c.r, c.g, c.b, 1.0]
	data["looks"] = looks
