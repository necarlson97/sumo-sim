extends Node3D
## Body hair, cartoon style: a few strokes of ../assets/body_hair/<style>.png
## ("straight" zigzags, "curly" loops, ... every file there is a style)
## laid flat on the skin, the way a drawn character's hairy back is a couple
## of squiggles, not real hair. One patch on each upper arm's outer side, two
## on the upper back.
##
## Each style's art runs top to bottom, tapering toward the bottom. Each
## patch is placed by where it sits and which way the art's "down" (the thin
## end) points along the skin: down the arm on the biceps, in toward the spine
## on the back. The wrestler's left side is the right side mirrored.
##
## Patches are baked into one mesh per capsule, bent onto its surface and
## parented to the capsule's node (the chest's breath pivot, the arm part), so
## they breathe and pose with the body.
##
## Frames (as body_marks.gd): forward is +x, up is +y, the wrestler's left is
## -z. The chest capsule lies along z; arm capsules hang along their part's y.
##
##   var hair := BodyHair.new(); add_child(hair)
##   hair.setup(geoms, BodyHair.style_of(wrestler_id))
##
## where `geoms` maps geom kind ("chest", "upper_arm_l", ...) to
## [MeshInstance3D, replay geom]. Freeing the node takes the hair with it.

const BodyMarks = preload("res://body_marks.gd")
const Face = preload("res://face.gd")
const Roster = preload("res://roster_data.gd")
const Style = preload("res://style.gd")

const LIFT := 0.003               # m the art floats off the skin
const GRID := 6                   # quads per patch side, to bend it onto the skin
const ART_DIR := "body_hair"      # art: ../assets/<ART_DIR>/<style>.png
const DEFAULT := "straight"

## The back: `size` (m, the art's square), `around` (degrees from straight up
## toward the back), `side` (out from the spine, as a share of the capsule's
## half-length; past the straight part it's on the rounded shoulder).
const BACK := {"size": 0.20, "around": 48.0, "side": 0.5}
## The arms: `size`, `down` (patch centre from the top of the straight part, as
## a share of its length), `around` (degrees about the arm from straight out,
## + toward the back).
const ARM := {"size": 0.15, "down": 0.25, "around": 15.0}

var meshes: Array[MeshInstance3D] = []


## Grow hair on the body whose geoms are `geoms` (kind -> [MeshInstance3D,
## replay geom]), replacing any grown before. `style`: one of styles(), "" for
## none. `amount` scales the patches: 0 none, 1 as drawn.
func setup(geoms: Dictionary, style: String, amount := 1.0) -> void:
	clear()
	if amount <= 0.0 or style == "" or not geoms.has("chest"):
		return
	var rgba: Array = geoms["chest"][1]["rgba"]
	var mat := _material(Color(rgba[0], rgba[1], rgba[2]), style)
	_grow(geoms["chest"], _back_patches(geoms["chest"][1], amount), mat)
	for s in ["l", "r"]:
		if geoms.has("upper_arm_" + s):
			_grow(geoms["upper_arm_" + s], _arm_patches(geoms["upper_arm_" + s][1], amount, s), mat)


## The style in wrestler `id`'s roster entry ("body_hair"), "" for none.
static func style_of(id: String) -> String:
	return str(Roster.load_entry("wrestlers", id).get("body_hair", ""))


## The styles there's art for: DEFAULT first, then the rest by name.
static func styles() -> PackedStringArray:
	var dir := ProjectSettings.globalize_path("res://").path_join("../assets/" + ART_DIR).simplify_path()
	var out := PackedStringArray()
	for f in DirAccess.get_files_at(dir):
		if f.ends_with(".png"):
			out.append(f.get_basename())
	out.sort()
	if out.has(DEFAULT):
		out.remove_at(out.find(DEFAULT))
		out.insert(0, DEFAULT)
	return out


func clear() -> void:
	for mi in meshes:
		if is_instance_valid(mi):
			mi.queue_free()
	meshes.clear()


func _exit_tree() -> void:
	clear()


# ---------------------------------------------------------------------- placing

## Patches are [centre on the skin, outward normal, the art's down along the
## skin, size, mirrored?], in the capsule's own frame.

func _back_patches(g: Dictionary, amount: float) -> Array:
	var r: float = g["size"][0]
	var h: float = g["size"][1] / 2.0 - r
	var th := deg_to_rad(BACK["around"])
	var ring := Vector3(-sin(th), cos(th), 0.0)           # up and round to the back
	var out := []
	for s in [1.0, -1.0]:                                  # the wrestler's right (+z), left
		var c: float = s * BACK["side"] * (h + r)
		var n := ring
		var base := Vector3(0, 0, c)
		if absf(c) > h:                                    # onto the rounded shoulder
			var psi := asin(clampf((absf(c) - h) / r, 0.0, 1.0))
			n = ring * cos(psi) + Vector3(0, 0, s * sin(psi))
			base = Vector3(0, 0, s * h)
		var inward := Vector3(0, 0, -s)
		var down := (inward - n * inward.dot(n)).normalized()
		out.append([base + n * r, n, down, BACK["size"] * amount, s > 0.0])   # reads as an M from behind
	return out


func _arm_patches(g: Dictionary, amount: float, side: String) -> Array:
	var r: float = g["size"][0]
	var h: float = g["size"][1] / 2.0 - r
	var outward := -1.0 if side == "l" else 1.0           # the wrestler's left is -z
	var a := deg_to_rad(ARM["around"])
	var n := Vector3(-sin(a), 0.0, outward * cos(a))   # + around: toward the back
	var y: float = h - ARM["down"] * 2.0 * h
	return [[Vector3(0, y, 0) + n * r, n, Vector3.DOWN, ARM["size"] * amount, side == "l"]]


# ---------------------------------------------------------------------- building

## One mesh holding every patch on geom `gm` = [MeshInstance3D, replay geom].
func _grow(gm: Array, patches: Array, mat: Material) -> void:
	if patches.is_empty():
		return
	var skin: MeshInstance3D = gm[0]
	var g: Dictionary = gm[1]
	var r: float = g["size"][0]
	var h: float = g["size"][1] / 2.0 - r
	# capsule frame -> the geom's node: chest capsules lie along z (body_marks.gd),
	# its mesh is turned so; limbs keep their y axis
	var along_z := absf(skin.basis.y.z) > 0.7
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var n0 := 0
	for pt in patches:
		n0 = _patch(st, n0, pt, r, h, along_z)
	var mi := MeshInstance3D.new()
	mi.name = "BodyHair"
	mi.mesh = st.commit()
	mi.transform = Transform3D(Basis.IDENTITY, skin.position)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	skin.get_parent().add_child(mi)
	meshes.append(mi)


## Lay one patch, its grid pressed onto the capsule. Seen from outside the
## skin, image right is n × down (or the reverse, mirrored). Returns the next
## free vertex index.
func _patch(st: SurfaceTool, n0: int, pt: Array, r: float, h: float, along_z: bool) -> int:
	var p: Vector3 = pt[0]
	var n: Vector3 = pt[1]
	var down: Vector3 = pt[2]
	var size: float = pt[3]
	var right := n.cross(down) * (-1.0 if pt[4] else 1.0)
	for j in GRID + 1:
		for i in GRID + 1:
			var fu := float(i) / GRID
			var fv := float(j) / GRID
			var q := p + (right * (fu - 0.5) + down * (fv - 0.5)) * size
			var on := _press(q, r, h, along_z)
			st.set_uv(Vector2(fu, fv))
			st.set_normal(on[1])
			st.add_vertex(on[0] + on[1] * LIFT)
	for j in GRID:
		for i in GRID:
			var a := n0 + j * (GRID + 1) + i
			var c := a + GRID + 1
			# mirroring flips the winding: turn it back, or the patch faces into
			# the body and is lit from inside
			for idx in ([a, c, a + 1, a + 1, c, c + 1] if pt[4] else [a, a + 1, c, a + 1, c + 1, c]):
				st.add_index(idx)
	return n0 + (GRID + 1) * (GRID + 1)


## `q` pushed onto the capsule's surface (radius r, straight half-length h,
## axis z or y): [point, outward normal].
static func _press(q: Vector3, r: float, h: float, along_z: bool) -> Array:
	var axis := Vector3.BACK if along_z else Vector3.UP
	var core := axis * clampf(q.dot(axis), -h, h)
	var n := (q - core).normalized()
	return [core + n * r, n]


## Tinted like the belly button (body_marks.gd): a shade darker than `skin`.
func _material(skin: Color, style: String) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = Style.shader("toon_mark")    # lit like the skin beneath
	m.set_shader_parameter("art", Face._texture(ART_DIR, style))
	m.set_shader_parameter("albedo", BodyMarks.tone(skin, 0.0))
	m.set_shader_parameter("shade", Style.SHADE)
	return m
