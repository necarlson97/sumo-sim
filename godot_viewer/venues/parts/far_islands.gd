@tool
extends "res://venues/venue_part.gd"
## Far islands on the horizon, taken from the seeded world map, so a venue sees
## the land that really lies round its stable's station. `scripts/far_islands.py`
## rasterises the horizon from the venue's map point (Tide Hall: off the
## Oceaneers station, out to sea) into a panorama band,
## `data/world/<seed>/far_islands_<stable>.png` + `.json` (azimuth and elevation
## ranges); this wraps it on an arc `radius` out, centred on this node (put it at
## the water's height), compass bearings as the map's (north -Z, east +X), so
## every elevation angle reads as it would from the ring. Two flat greens
## (lit / shade, split by the sun the script was given) pulled toward the sea's
## horizon colour (calm_sea.gd `horizon_color`, else the venue's haze) in flat
## steps by distance; edges cut crisp with a low-detail wobble. A cream aura
## (`far_islands_aura.gdshader`, a next pass) follows the outline over the sky
## and fades fast, so the islands stand off it.
## `--islands=0` leaves them out.

const IslandShader = preload("res://venues/far_islands.gdshader")
const AuraShader = preload("res://venues/far_islands_aura.gdshader")
const BanzukeData = preload("res://banzuke_data.gd")

@export var stable := "":          # whose panorama ("": the venue's stable)
	set(v):
		stable = v
		changed()
@export var world_seed := 0:       # 0: data/world/canon.json's
	set(v):
		world_seed = v
		changed()
@export var radius := 1200.0:
	set(v):
		radius = v
		changed()
## OK-HSL [lightness, saturation, hue]: a fixed green hue, turned `toward_stable`
## of the way to the stable's
@export var lit := [0.70, 0.20, 0.40]:
	set(v):
		lit = v
		changed()
@export var shade := [0.60, 0.18, 0.43]:
	set(v):
		shade = v
		changed()
@export var toward_stable := 0.2:
	set(v):
		toward_stable = v
		changed()
## haze share at the nearest and the farthest land, and its flat steps
@export var haze := Vector3(0.42, 0.9, 4.0):
	set(v):
		haze = v
		changed()
## the aura over the outline: OK-HSL [lightness, saturation, fixed hue] (a cream)
@export var aura := [0.975, 0.55, 0.25]:
	set(v):
		aura = v
		changed()
## opacity at the edge, reach (share of the baked 0.8 degrees), falloff power, flat steps (0 smooth)
@export var aura_shape := Vector4(0.75, 0.45, 2.0, 0.0):
	set(v):
		aura_shape = v
		changed()


## Over a sea of cloud (a summit scan's json, Cyclone Hall): the land's foot,
## OK-HSL [lightness, saturation, hue] lit and in shade (grass lower down), from
## `foot_height` m over the cloud (all) to its y (none) in z flat steps; the
## first `cover` m (plus as much again in puffs) cut away into the cloud.
@export var foot_lit := [0.80, 0.22, 0.40]:
	set(v):
		foot_lit = v
		changed()
@export var foot_shade := [0.70, 0.18, 0.43]:
	set(v):
		foot_shade = v
		changed()
@export var foot_height := Vector3(450.0, 1000.0, 3.0)
@export var cover := Vector3(140.0, 260.0, 0.05)
## degrees the band is drawn higher than the scan saw it (Cyclone Hall: its
## summit scan's cloud is ~2 km down, the real cloud layer 10 m, so the peak
## is lifted to stand over that layer's rim; heights over the cloud keep the scan's)
@export var lift := 0.0:
	set(v):
		lift = v
		changed()


func _green(v: Node, c: Array) -> Color:
	var h: float = float(c[2])
	if v:
		var d := fposmod(v.hue() - h + 0.5, 1.0) - 0.5
		h += d * toward_stable
	return Color.from_ok_hsl(fposmod(h, 1.0), float(c[1]), float(c[0]))


func _horizon(v: Node) -> Color:
	if v:
		for p in v._parts(v, []):
			if p.has_method("horizon_color"):
				return p.horizon_color(v)
		return v.tone("haze")
	return Color(0.9, 0.92, 0.95)


func _make(v: Node) -> void:
	if not Engine.is_editor_hint() and "--islands=0" in OS.get_cmdline_user_args():
		return
	var sid := stable if stable != "" else (String(v.stable_id) if v else "")
	var wdir := BanzukeData.data_dir().path_join("world")
	var s := world_seed
	if s == 0:
		var canon = BanzukeData._json(wdir.path_join("canon.json"))
		s = int(canon.get("seed", 0)) if canon is Dictionary else 0
	var base := wdir.path_join(str(s)).path_join("far_islands_%s" % sid)
	var meta = BanzukeData._json(base + ".json")
	if not (meta is Dictionary) or not FileAccess.file_exists(base + ".png"):
		push_warning("far_islands: no %s.json/.png; run scripts/far_islands.py --stable %s" % [base, sid])
		return
	var img := Image.load_from_file(base + ".png")
	var tex := ImageTexture.create_from_image(img)
	var az0 := deg_to_rad(float(meta["az_from"]))
	var span := deg_to_rad(float(meta["az_span"]))
	var e0 := deg_to_rad(float(meta["el_from"]))
	var e1 := deg_to_rad(float(meta["el_from"]) + float(meta["el_span"]))
	var y0 := radius * tan(e0 + deg_to_rad(lift))
	var y1 := radius * tan(e1 + deg_to_rad(lift))
	# the arc: a strip of quads, uv.x along the bearings, uv.y down from the top
	var segs := maxi(8, int(rad_to_deg(span) * 3.0))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in segs + 1:
		var u := float(i) / segs
		var a := az0 + span * u
		var dir := Vector3(sin(a), 0.0, -cos(a)) * radius
		st.set_uv(Vector2(u, 0.0))
		st.add_vertex(dir + Vector3(0, y1, 0))
		st.set_uv(Vector2(u, 1.0))
		st.add_vertex(dir + Vector3(0, y0, 0))
	for i in segs:
		var k := i * 2
		st.add_index(k)
		st.add_index(k + 1)
		st.add_index(k + 2)
		st.add_index(k + 2)
		st.add_index(k + 1)
		st.add_index(k + 3)
	var m := ShaderMaterial.new()
	m.shader = IslandShader
	m.set_shader_parameter("band", tex)
	m.set_shader_parameter("lit_color", _green(v, lit))
	m.set_shader_parameter("shade_color", _green(v, shade))
	m.set_shader_parameter("horizon", _horizon(v))
	m.set_shader_parameter("haze", haze)
	m.set_shader_parameter("texel", Vector2(1.0 / img.get_width(), 1.0 / img.get_height()))
	if meta.has("cloud_m") and meta.has("summit_m"):
		m.set_shader_parameter("cloud_on", true)
		m.set_shader_parameter("tan_el", Vector2(tan(e1), tan(e0)))
		m.set_shader_parameter("reach_m", float(meta.get("reach_km", 260.0)) * 1000.0)
		m.set_shader_parameter("cloud_drop", float(meta["summit_m"]) - float(meta["cloud_m"]))
		m.set_shader_parameter("earth_r", 6371000.0 * float(meta.get("refraction", 1.17)))
		m.set_shader_parameter("foot_lit", Color.from_ok_hsl(float(foot_lit[2]), float(foot_lit[1]), float(foot_lit[0])))
		m.set_shader_parameter("foot_shade", Color.from_ok_hsl(float(foot_shade[2]), float(foot_shade[1]), float(foot_shade[0])))
		m.set_shader_parameter("foot_height", foot_height)
		m.set_shader_parameter("cover", cover)
	if aura_shape.x > 0.0 and int(meta.get("aura_texels", 0)) > 0:
		var a := ShaderMaterial.new()
		a.shader = AuraShader
		a.set_shader_parameter("band", tex)
		a.set_shader_parameter("aura_color", Color.from_ok_hsl(float(aura[2]), float(aura[1]), float(aura[0])))
		a.set_shader_parameter("strength", aura_shape.x)
		a.set_shader_parameter("reach", aura_shape.y)
		a.set_shader_parameter("falloff", aura_shape.z)
		a.set_shader_parameter("steps", aura_shape.w)
		a.set_shader_parameter("texel", Vector2(1.0 / img.get_width(), 1.0 / img.get_height()))
		m.next_pass = a
	var mi := MeshInstance3D.new()
	mi.mesh = st.commit()
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.extra_cull_margin = 10.0
	put(mi)
