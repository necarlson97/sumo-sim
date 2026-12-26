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

# Skin: each wrestler's tone from the roster is a point along this Memphis gradient of
# hues (SKIN_GRADIENT in sumo/roster.py mirrors it); their mawashi is its complement.
const MEMPHIS_SKIN := ["#ffc98b", "#ffab8a", "#f78f9b", "#e48dc6", "#b896ea",
	"#8fa2f2", "#6fb6e6", "#5fc4c0", "#6fc79a"]
const MIN_HUE_GAP := 0.12     # hue turns kept between two wrestlers in a bout
const FOOT_ROUND := 0.8      # feet's edge radius, as a share of the sole's half-thickness

const MSDF_PX_RANGE := 16       # distance-field fonts' range (px in their atlas)

static var _fonts := {}
static var _materials := {}
const MATERIALS_MAX := 256     # toon()'s cache is emptied past this many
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

## While true, bodies' materials leave out their hull pass: ink_view.gd draws the
## bodies' hulls in a view of its own and lays them back in opened (--ink=1).
static var ink_route := false
## The standalone replay viewer sets it: body_part() routes every body part (wrestlers, props,
## the gyoji) through the ink view, tagging it INK_GROUP for ink_view.gd to pick up.
static var ink_on := false
const INK_GROUP := "ink_parts"
## The ink lines' blur, px (--ink-soft=PX; ink_composite.gdshader)
static var ink_soft := 1.1
## The ink lines' width, times the hull's (--ink-width=K; ink_view.gd, ink_fx.gd)
static var ink_width := 1.3
## The ink lines' colour: line_color() mixed this far toward the part's own, in linear light (--ink-tone=K)
static var ink_tone := 0.4
## The pale rim (toon.gdshader `rim`) on inked bodies: the plain 0.12 read as a thin light band inside the ink (--ink-rim=K)
static var ink_rim := 0.04
## The ink views' MSAA (ink_view.gd; --msaa=MAIN,INK in ink_auto.gd), a Viewport.MSAA_* value
static var ink_msaa := Viewport.MSAA_8X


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
	var key := "%s/%.4f/%s/%s" % [c.to_html(), outline_width, body, body and ink_route]
	if not _materials.has(key):
		if _materials.size() >= MATERIALS_MAX:
			_materials.clear()     # (live mode: every body-randomized episode brings new colours; parts keep theirs)
		var m := ShaderMaterial.new()
		m.shader = shader("toon")
		m.set_shader_parameter("albedo", c)
		m.set_shader_parameter("shade", SHADE)
		var last: Material = m
		if body and ink_route:
			m.set_shader_parameter("rim", ink_rim)
		var line := line_color(c)
		if outline_width > 0.0 and not (body and ink_route):     # (ink_view.gd draws it instead)
			var o := ShaderMaterial.new()
			o.shader = shader("outline")
			o.set_shader_parameter("color", line)
			o.set_shader_parameter("width", outline_width)
			last.next_pass = o
			last = o
		if body and not ink_route:     # (inked: the seams are drawn in the ink view, ink_seam.gdshader)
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
				if outline_over() and not ink_route:     # (the ink lines already lie over face art)
					var late := ShaderMaterial.new()     # over its own face art
					late.shader = shader("outline_late")
					late.set_shader_parameter("color", line)
					late.set_shader_parameter("width", outline_width)
					late.render_priority = 9     # after face.gd's layers and the nosebleed (2), before the icons (10)
					last.next_pass = late
		_materials[key] = m
	return _materials[key]


## The ink line's colour for a part of colour `c` (ink_view.gd): line_color() mixed
## ink_tone toward `c`, in linear light.
static func ink_line(c: Color) -> Color:
	return line_color(c).srgb_to_linear().lerp(c.srgb_to_linear(), ink_tone).linear_to_srgb()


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
static func body_part(mi: MeshInstance3D, c: Color, outline_width := 0.010) -> void:
	ink_route = ink_on and outline_width > 0.0
	mi.material_override = toon(c, outline_width, true)
	if ink_route:
		mi.add_to_group(INK_GROUP)
	ink_route = false
	outline_shape(mi)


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


## A cylinder along y (CylinderMesh's frame) whose ink outline wraps its caps.
## CylinderMesh gives the cap and the side their own vertices at the rim, so the
## inverted hull (pushed out along the normals) splits there: the side's shell
## grows outward, the cap's along the axis, and the ends get no line seen side on.
## Here each rim is a fillet of `fillet` (0: the edge stays sharp) swept through
## `steps` normals from the cap's to the side's, so the hull rounds the edge.
static func round_cylinder(radius: float, height: float, fillet := 0.0, segments := 12, steps := 4) -> ArrayMesh:
	var r := clampf(fillet, 0.0, minf(radius, height / 2.0))
	var h := height / 2.0
	# the profile, bottom centre up the outside to the top centre: [radius, y, normal]
	var prof: Array = [[0.0, -h, Vector2(0, -1)]]
	for k in steps + 1:
		var a := PI / 2.0 * k / steps
		prof.append([radius - r + r * sin(a), -h + r - r * cos(a), Vector2(sin(a), -cos(a))])
	for k in steps + 1:
		var a := PI / 2.0 * k / steps
		prof.append([radius - r + r * cos(a), h - r + r * sin(a), Vector2(cos(a), sin(a))])
	prof.append([0.0, h, Vector2(0, 1)])
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var cols := segments + 1
	for i in prof.size():
		var p: Array = prof[i]
		var n: Vector2 = p[2]
		for j in cols:
			var phi := TAU * j / segments
			var c := cos(phi)
			var s := sin(phi)
			st.set_normal(Vector3(n.x * c, n.y, n.x * s).normalized())
			st.set_uv(Vector2(float(j) / segments, float(i) / (prof.size() - 1)))
			st.add_vertex(Vector3(p[0] * c, p[1], p[0] * s))
	# clockwise seen from outside, as Godot's front faces wind (rounded_box)
	for i in prof.size() - 1:
		for j in segments:
			var q := i * cols + j
			for idx in [q, q + 1, q + cols, q + 1, q + cols + 1, q + cols]:
				st.add_index(idx)
	return st.commit()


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
			var k := taper_k()
			if g.has("profile"):        # [[z, r], ...] from the joint end's centre (a comparison replay's)
				mi.mesh = lathe_profile(g["profile"], float(size[1]) - 2.0 * float(size[0]), _joint_down(g))
				mi.set_meta("cap_h", float(size[1]))
			elif g.has("taper"):        # [joint end radius, far end radius] (a comparison replay's)
				var tp: Array = g["taper"]
				mi.mesh = round_cone_ends(float(tp[0]), float(tp[1]), float(size[1]) - 2.0 * float(size[0]), _joint_down(g))
				mi.set_meta("cap_h", float(size[1]))
			elif k > 0.0 and _tapered(str(g["name"])):
				mi.mesh = round_cone(size[0], size[1], k, _joint_down(g))
				mi.set_meta("cap_h", float(size[1]))
			else:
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
	body_part(mi, Color(rgba[0], rgba[1], rgba[2]))
	var q: Array = g["quat"]
	var p: Array = g["pos"]
	mi.transform = Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
	flush_core(mi, str(g["name"]))
	return mi


## `--taper=K` (a look to compare, 2026-12-15; off by default, physics untouched): forearms and shins drawn as
## round cones, the joint end's radius (1 + K) r and the far end's (1 - K) r, scaled to the capsule's volume.
static var _taper := -1.0


static func taper_k() -> float:
	if _taper < 0.0:
		_taper = 0.0
		for a in OS.get_cmdline_user_args():
			if a.begins_with("--taper="):
				_taper = maxf(0.0, a.get_slice("=", 1).to_float())
	return _taper


static func _tapered(gname: String) -> bool:
	for kind in ["_forearm_", "_shin_"]:
		if (gname + "_").contains(kind) or gname.ends_with(kind.trim_suffix("_")):
			return true
	return false


## Whether the geom's joint end (its body's origin) is its mesh's -Y end.
static func _joint_down(g: Dictionary) -> bool:
	var q: Array = g["quat"]
	var p: Array = g["pos"]
	var t := Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
	var h := float(g["size"][1]) / 2.0
	return (t * Vector3(0, -h, 0)).length() < (t * Vector3(0, h, 0)).length()


## A round cone along Y standing in for a capsule of radius r and height h: spheres at the segment's ends
## (radii (1 + k) r at the joint end, (1 - k) r at the other, both scaled so the volume stays the capsule's,
## near enough) joined by their tangent cone.
static func round_cone(r: float, h: float, k: float, joint_down: bool, seg := 48, rings := 12) -> ArrayMesh:
	var sc := 1.0 / sqrt(1.0 + k * k / 3.0)
	return round_cone_ends(r * (1.0 + k) * sc, r * (1.0 - k) * sc, maxf(h - 2.0 * r, 0.0), joint_down, seg, rings)


## A solid of revolution along Y, centred on its segment of length L: `prof` is [[z, r], ...], z measured from
## the joint end's sphere centre toward the far end's (beyond both at the caps, r 0 at the poles).
static func lathe_profile(prof: Array, L: float, joint_down: bool, seg := 48) -> ArrayMesh:
	var yj := -L / 2.0 if joint_down else L / 2.0
	var dir := -signf(yj) if yj != 0.0 else 1.0
	var pts: Array[Vector2] = []        # (r, y)
	for p in prof:
		pts.append(Vector2(float(p[1]), yj + dir * float(p[0])))
	var nrm: Array[Vector2] = []        # outward (radial, y)
	for i in range(pts.size()):
		var a: Vector2 = pts[maxi(i - 1, 0)]
		var b: Vector2 = pts[mini(i + 1, pts.size() - 1)]
		var t := (b - a).normalized()   # along the profile
		var n := Vector2(t.y, -t.x)
		if n.x < 0.0 or (absf(n.x) < 1e-6 and n.y * (pts[i].y - yj) < 0.0):
			n = -n
		nrm.append(n)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(pts.size() - 1):
		for j in range(seg):
			var a0 := TAU * j / seg
			var a1 := TAU * (j + 1) / seg
			var quad := [[i, a0], [i + 1, a0], [i + 1, a1], [i, a1]]
			var vs: Array[Vector3] = []
			var ns: Array[Vector3] = []
			for c in quad:
				var k: int = c[0]
				var an: float = c[1]
				vs.append(Vector3(pts[k].x * cos(an), pts[k].y, pts[k].x * sin(an)))
				ns.append(Vector3(nrm[k].x * cos(an), nrm[k].y, nrm[k].x * sin(an)).normalized())
			var order := [0, 2, 1, 0, 3, 2] if dir > 0.0 else [0, 1, 2, 0, 2, 3]   # (round_cone_ends: limbs hang, dir < 0)
			for idx in order:
				st.set_normal(ns[idx])
				st.add_vertex(vs[idx])
	return st.commit()


## A round cone along Y, centred: spheres of radius ra (the joint end) and rb, L apart, and their tangent cone.
static func round_cone_ends(ra: float, rb: float, L: float, joint_down: bool, seg := 48, rings := 12) -> ArrayMesh:
	var half := L / 2.0
	var ya := -half if joint_down else half
	var yb := -ya
	var dir := signf(yb - ya)       # from the joint end toward the other
	var s := clampf((ra - rb) / maxf(L, 1e-6), -0.99, 0.99)
	var phi := asin(s)              # the cone's normal tilts toward the thin end by phi; both spheres meet it there
	# profile, from the pole beyond the joint end to the far end's pole: (radius, y, normal radial, normal y)
	var prof: Array[Vector4] = []
	for i in range(rings + 1):      # joint end's cap: angle from its outer pole to the tangent latitude
		var th := lerpf(-PI / 2.0, phi, float(i) / rings)
		prof.append(Vector4(ra * cos(th), ya + dir * ra * sin(th), cos(th), dir * sin(th)))
	for i in range(rings + 1):      # far end's cap: from the tangent latitude to its outer pole
		var th := lerpf(phi, PI / 2.0, float(i) / rings)
		prof.append(Vector4(rb * cos(th), yb + dir * rb * sin(th), cos(th), dir * sin(th)))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(prof.size() - 1):
		var p0: Vector4 = prof[i]
		var p1: Vector4 = prof[i + 1]
		for j in range(seg):
			var a0 := TAU * j / seg
			var a1 := TAU * (j + 1) / seg
			var quad := [[p0, a0], [p1, a0], [p1, a1], [p0, a1]]
			var vs: Array[Vector3] = []
			var ns: Array[Vector3] = []
			for c in quad:
				var pp: Vector4 = c[0]
				var an: float = c[1]
				vs.append(Vector3(pp.x * cos(an), pp.y, pp.x * sin(an)))
				ns.append(Vector3(pp.z * cos(an), pp.w, pp.z * sin(an)).normalized())
			for idx in [0, 1, 2, 0, 2, 3]:
				st.set_normal(ns[idx])
				st.add_vertex(vs[idx])
	return st.commit()


## How far out toward a hand or foot each limb geom reaches (0 the core .. 1),
## at its joint end and its far end: toon.gdshader's skin flush (look_core).
const FLUSH_CORE := {
	"upper_arm": Vector2(0.0, 0.45), "forearm": Vector2(0.45, 0.9), "hand": Vector2(1.0, 1.0),
	"thigh": Vector2(0.0, 0.45), "shin": Vector2(0.45, 0.9), "foot": Vector2(1.0, 1.0),
}


## Hands replay geom `mi` (named like a_forearm_l, in its body's frame, the
## joint at the body's origin) its flush range along its mesh's Y.
static func flush_core(mi: MeshInstance3D, gname: String) -> void:
	var kind := gname.substr(gname.find("_") + 1)
	for side in ["_l", "_r"]:
		kind = kind.trim_suffix(side)
	if not FLUSH_CORE.has(kind):
		return
	var r: Vector2 = FLUSH_CORE[kind]
	if not (mi.mesh is CapsuleMesh or mi.has_meta("cap_h")) or r.x == r.y:
		mi.set_instance_shader_parameter("look_core", Vector4(r.y, r.y, 0, 0))
		return
	var h: float = (float(mi.get_meta("cap_h")) if mi.has_meta("cap_h") else (mi.mesh as CapsuleMesh).height) / 2.0
	var down := (mi.transform * Vector3(0, -h, 0)).length() < (mi.transform * Vector3(0, h, 0)).length()
	var near := Vector2(r.x, r.y) if down else Vector2(r.y, r.x)    # (-Y end, +Y end)
	mi.set_instance_shader_parameter("look_core", Vector4(near.x, near.y, h, 0))


# ---------------------------------------------------------------------- skin

## Where along the Memphis skin gradient `c` lies (its nearest point), 0 .. 1. A roster
## skin sits on it exactly; any other colour (a replay recorded before 2026-12-16, when
## skins were realistic tones) lands on its nearest Memphis hue.
static func memphis_t(c: Color) -> float:
	var best := INF
	var best_t := 0.5
	for i in MEMPHIS_SKIN.size() - 1:
		var a := Color(MEMPHIS_SKIN[i])
		var b := Color(MEMPHIS_SKIN[i + 1])
		var ab := Vector3(b.r - a.r, b.g - a.g, b.b - a.b)
		var ac := Vector3(c.r - a.r, c.g - a.g, c.b - a.b)
		var u := clampf(ac.dot(ab) / maxf(ab.length_squared(), 1e-9), 0.0, 1.0)
		var d := (ac - ab * u).length_squared()
		if d < best:
			best = d
			best_t = (i + u) / (MEMPHIS_SKIN.size() - 1)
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


## The training mawashi, after real sumo's (black cotton below the sekitori,
## white for them in practice), tinted by the wrestler's own mawashi hue `belt`:
## "cream" for every training rung's wrestlers and self-play's past generation,
## "charcoal" for self-play's new one. Bouts keep the full colour.
const TRAINING_MAWASHI := {"cream": [0.22, 0.70], "charcoal": [0.3, 0.3]}   # OKHSL saturation, lightness
static func training_mawashi(belt: Color, kind: String) -> Color:
	var sl: Array = TRAINING_MAWASHI[kind]
	return Color.from_ok_hsl(belt.ok_hsl_h, sl[0], sl[1])


## Which training mawashi wrestler `prefix` wears in a replay ("" for none, its own
## colour): self-play's (meta "gen", sumo/generations.py) by generation; any other
## training episode (top-level "training", sumo/replay.py; before it, a replay with
## props) cream; a bout (bout.py: neither) none.
static func mawashi_kind(data: Dictionary, prefix: String) -> String:
	var gens = data.get("meta", {}).get("gen")
	if gens is Dictionary and gens.get(prefix) is Dictionary:
		return "charcoal" if str(gens[prefix].get("role", "")) in ["challenger", "learner"] else "cream"
	if data.get("training", not data.get("props", []).is_empty()):
		return "cream"
	return ""


## Recolour a parsed replay in place: every wrestler's skin geoms get their
## Memphis tone and the mawashi its complement, or in training a training mawashi
## of that hue (mawashi_kind; a prop: a grey of the skin's lightness and a darker
## one, and "prop": true). Fills data["looks"]: prefix -> {"skin": Color, "belt":
## Color}, which cards and icons use.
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
		var skin := memphis_skin(memphis_t(Color(rgba[0], rgba[1], rgba[2])))
		if sized.has(prefix):
			skin = sized[prefix]
		if is_prop(data, prefix):
			# a prop (never trained: a frozen policy or the stage holds it) in greys
			var l := skin.get_luminance()
			looks[prefix] = {"skin": Color(l, l, l), "belt": Color(l, l, l).darkened(0.55), "prop": true}
			continue
		# keep opponents apart so it's always clear whose hand / icon is whose
		skin = hue_apart(skin, order.map(func(o): return looks[o]["skin"]))
		var belt := complement(skin)
		var kind := mawashi_kind(data, prefix)
		looks[prefix] = {"skin": skin, "belt": training_mawashi(belt, kind) if kind != "" else belt}
		order.append(prefix)
	for g in data["geoms"]:
		var gname: String = g["name"]
		var prefix := gname.substr(0, gname.find("_") + 1)
		if looks.has(prefix):
			var c: Color = looks[prefix]["belt" if gname.ends_with("mawashi") else "skin"]
			g["rgba"] = [c.r, c.g, c.b, 1.0]
	data["looks"] = looks
