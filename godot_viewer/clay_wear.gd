extends RefCounted
## Marks left in the dohyo's clay: dents where something hit the clay hard and
## skids where a loaded foot slid, drawn by dohyo.gdshaderinc as one or two flat
## tone steps off the clay with a noise-wobbled crisp edge, like the bruises:
## dents a shade darker (packed), skids a shade lighter (scraped).
##
## Which thuds and slides leave a mark is the "clay_dent" / "clay_skid"
## conditions' call (data/canon/conditions.json, conditions.gd), read from the
## bouts' measurements (a replay's head line), so the clay agrees with
## canon_ledger.gd dohyo_at(). A replay without a head line (older than the
## measurements) falls back to its thuds and event_icons.gd's slides.
##
## Two layers:
##  - history: earlier bouts' marks, painted once into a small top-down map
##    (`wear_map`, R dents, G skids) over the mound's top. Each new day the clay
##    is swept, so everything fades by DAY_FADE, but never under KEEP (still the
##    lightest tone), so the ring gathers a basho's story. A honbasho bout (meta
##    basho / day) gets its basho's earlier bouts from the canon ledger
##    (dohyo_at), days as the calendar has them; `--clay-from` replays are
##    interviewed in a vacuum (CanonLedger.from_replays), every `per_day` of them
##    a day.
##  - live: this bout's marks, as uniform arrays the shader adds in as the replay
##    clock passes each one's time (closed form, so scrubbing works).
##
## Each mark is a capsule (a dent is one with both ends together) whose strength
## s (0..1) scales a dome: 1 - (d / r)^2. The shader's tone thresholds cut it, so
## a harder mark is a bigger crisp shape, not a darker one. Overlaps add up as
## 1 - (1 - a)(1 - b), so heavy traffic tops out at the second tone.
##
## Viewer: on by default (`--clay=0` turns it off): this bout's marks (and a
## honbasho bout's earlier ones that basho); `--clay-from=DIR[,DIR2]` (globs allowed, e.g. `DIR/*_pull_*.json`)
## adds those replays as the earlier bouts, in name order, `--clay-bouts=N` the
## last N of them, `--clay-per-day=K` (10).

const EventIcons = preload("res://event_icons.gd")
const DohyoShape = preload("res://dohyo_shape.gd")
const Measurements = preload("res://measurements.gd")
const Conditions = preload("res://conditions.gd")
const Ledger = preload("res://canon_ledger.gd")

const SIZE := 512               # wear map texels a side
const MAX_LIVE := 128           # the shader's live arrays (dohyo.gdshaderinc)

const DENT_MIN := 1500.0        # N: (legacy replays) thuds from this smack up dent the clay; else clay_dent's min
const DENT_FULL := 9000.0       # N: full strength
const DENT_R := {"foot": 0.055, "hand": 0.045, "knee": 0.065, "body": 0.11}   # m at full strength
const SKID_STEP := 0.035        # m between a skid's capsule ends
const SKID_R := 0.032           # m half width at full strength
const SKID_MIN := 0.25          # load * speed (body weights * m/s): a skid's samples under this leave nothing
const SKID_FULL := 1.1          # ... and full strength from here
const DAY_FADE := 0.75          # a day's sweep keeps this much of a mark's wear above KEEP
const KEEP := 0.3               # ... and never takes it under this (just past the first tone, 0.25)

static var _cache := {}         # replay path + modified time -> its marks
static var _history_key := ""
static var _history_tex: ImageTexture

var half := 3.35                # m: the map covers the mound's top, [-half, half] in x and z
var live: Array = []            # this bout's marks
var material: ShaderMaterial


## Whether to show clay marks: on unless the command line says `--clay=0`.
static func wanted() -> bool:
	return not ("--clay=0" in OS.get_cmdline_user_args())


## A replay's marks: [kind (0 dent, 1 skid), ax, az, bx, bz, r, s, t] each.
## `slides` are event_icons.gd's (computed here when null).
static func marks_of(data: Dictionary, slides = null) -> Array:
	var out: Array = []
	for ev in data.get("events", []):
		for th in ev.get("thuds", []):
			var smack := float(th["smack"])
			if smack < DENT_MIN:
				continue
			var s := clampf(smack / DENT_FULL, 0.35, 1.0)
			var a: Array = th["at"]
			out.append([0, a[0], a[2], a[0], a[2], DENT_R[_part_kind(str(th["part"]))], s, float(th["t"])])
	if slides == null:
		slides = EventIcons.foot_slides(data)
	for sl in slides:
		_skid_marks(sl, out)
	return out


## Marks from dohyo conditions' onsets (conditions.gd: clay_dent's entries
## carry the thud's at / part, clay_skid's the slide's samples), each at its time
## in its bout (bout_t, a skid's samples their own).
static func marks_of_onsets(onsets: Array) -> Array:
	var out: Array = []
	for o in onsets:
		var e: Dictionary = o["entry"]
		match str(o["look"]):
			"dent":
				var a: Array = e["at"]
				var s := clampf(float(o["x"]) / DENT_FULL, 0.35, 1.0)
				out.append([0, a[0], a[2], a[0], a[2], DENT_R[_part_kind(str(e.get("part", "")))], s, float(o["bout_t"])])
			"skid":
				var samples := []
				for smp in e.get("samples", []):
					var at: Array = smp[1]
					var v: Array = smp[2]
					samples.append([smp[0], Vector3(at[0], at[1], at[2]), Vector3(v[0], v[1], v[2]), smp[3]])
				_skid_marks(samples, out)
	return out


## One slide's samples ([t, at, vel, load]) as skid capsules into `out`.
static func _skid_marks(sl: Array, out: Array) -> void:
	var last = null
	for smp in sl:
		var at: Vector3 = smp[1]
		var v: Vector3 = smp[2]
		var k := float(smp[3]) * v.length()
		if k < SKID_MIN:
			last = null
			continue
		var p := Vector2(at.x, at.z)
		if last == null:
			last = p
			continue
		if p.distance_to(last) < SKID_STEP:
			continue
		var s := clampf(k / SKID_FULL, 0.35, 1.0)
		out.append([1, last.x, last.y, p.x, p.y, SKID_R, s, float(smp[0])])
		last = p


## This bout's marks: from the replay's head line (the dohyo conditions), else
## (an older replay) from its thuds and slides (`slides`: event_icons.gd's, or null).
static func bout_marks(path: String, data: Dictionary, slides = null) -> Array:
	var head := Measurements.read_head(path) if path != "" else {}
	if head.is_empty():
		return marks_of(data, slides)
	return marks_of_onsets(Conditions.shared().bout_onsets(head, Vector2(0, 0), -1))


## The earlier bouts' marks, by day: [[day key, marks], ...] oldest first, and the
## shown bout's day key (for the sweeps since the last). `--clay-from`: those
## replays in a vacuum, every per_day a day; else a honbasho bout's basho so far
## from the canon ledger (dohyo_at its instant).
static func history_days(skip: String, meta: Dictionary) -> Array:
	var files := history_files(skip)
	var per_day := _per_day()
	var days := {}
	var now := 0.0
	if not files.is_empty():
		var headed := []
		var index := []          # headed file -> its place among all the files
		for i in files.size():
			if Measurements.read_head(files[i]).is_empty():
				_add_day(days, floori(i / float(per_day)), marks_of_file(files[i]))     # (legacy)
			else:
				headed.append(files[i])
				index.append(i)
		if headed.size() < files.size():
			print("clay wear: %d of %d replays have no measurements (scripts/measure_replays.py): read whole"
				% [files.size() - headed.size(), files.size()])
		if not headed.is_empty():
			var led = Ledger.from_replays(headed)
			for o in led.dohyo_at(led.after_last()):
				_add_day(days, floori(index[int(o["t"].y)] / float(per_day)), marks_of_onsets([o]))
		now = floori(files.size() / float(per_day))
	elif meta.has("basho") and meta.has("day"):
		var led = Ledger.shared()
		var t: Vector2 = led.at_meta(meta)
		for o in led.dohyo_at(t):
			_add_day(days, int(o["t"].x), marks_of_onsets([o]))
		now = t.x
	var keys := days.keys()
	keys.sort()
	return [keys.map(func(k): return [k, days[k]]), now]


static func _add_day(days: Dictionary, key, marks: Array) -> void:
	if not days.has(key):
		days[key] = []
	days[key].append_array(marks)


static func _part_kind(part: String) -> String:
	if "foot" in part:
		return "foot"
	if "hand" in part or "forearm" in part:
		return "hand"
	if "shin" in part or "knee" in part:
		return "knee"
	return "body"


## The marks of a replay file, cached by path and modified time.
static func marks_of_file(path: String) -> Array:
	var key := "%s@%d" % [path, FileAccess.get_modified_time(path)]
	if _cache.has(key):
		return _cache[key]
	var data = JSON.parse_string(FileAccess.get_file_as_string(path))
	var m: Array = []
	if data is Dictionary and DohyoShape.in_replay(data) and data.has("frames"):
		m = marks_of(data)
	if _cache.size() >= 16:
		_cache.clear()     # (live mode: every episode's live.json is a new key)
	_cache[key] = m
	return m


## The earlier bouts' replay files the command line names (`--clay-from`,
## `--clay-bouts`), in order, leaving out `skip` (the replay being shown).
static func history_files(skip: String) -> Array:
	var files: Array = []
	var bouts := -1
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--clay-bouts="):
			bouts = int(a.get_slice("=", 1))
		elif a.begins_with("--clay-from="):
			for spec in a.get_slice("=", 1).split(","):
				var dir := spec
				var pat := "*.json"
				if not DirAccess.dir_exists_absolute(spec):
					dir = spec.get_base_dir()
					pat = spec.get_file()
				var names: Array = Array(DirAccess.get_files_at(dir))
				names.sort()
				for n in names:
					var path := dir.path_join(n)
					if n.matchn(pat) and path.replace("\\", "/").simplify_path() != skip.replace("\\", "/").simplify_path():
						files.append(path)
	if bouts >= 0 and files.size() > bouts:
		files = files.slice(files.size() - bouts)
	return files


static func _per_day() -> int:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--clay-per-day="):
			return maxi(1, int(a.get_slice("=", 1)))
	return 10


## The history map for the earlier bouts' marks (history_days: [[day key, marks],
## ...], the shown bout's day key), painted once and reused while they stay the
## same; null with none. Each day after the first is swept before it's painted,
## and each day between the last and the shown bout's after.
func history(days_now: Array) -> ImageTexture:
	var days: Array = days_now[0]
	if days.is_empty():
		return null
	var key := "%s|%s|%f" % [str(days).md5_text(), str(days_now[1]), half]
	if key == _history_key and _history_tex:
		return _history_tex
	var t0 := Time.get_ticks_msec()
	var grid := PackedFloat32Array()
	grid.resize(SIZE * SIZE * 2)
	var count := 0
	var prev = null
	for d in days:
		if prev != null:
			for i in mini(int(d[0] - prev), 15):
				_sweep(grid)
		for m in d[1]:
			_paint(grid, m)
			count += 1
		prev = d[0]
	for i in mini(int(days_now[1] - prev), 15):
		_sweep(grid)
	var img := Image.create_from_data(SIZE, SIZE, false, Image.FORMAT_RGF, grid.to_byte_array())
	_history_tex = ImageTexture.create_from_image(img)
	_history_key = key
	print("clay wear: %d marks over %d days, %d ms" % [count, days.size(), Time.get_ticks_msec() - t0])
	return _history_tex


## A day's sweep: wear fades by DAY_FADE down to KEEP (marks already under it stay).
func _sweep(grid: PackedFloat32Array) -> void:
	for i in grid.size():
		var g := grid[i]
		if g > KEEP:
			grid[i] = KEEP + (g - KEEP) * DAY_FADE


## One mark into the map: its dome, added as 1 - (1 - a)(1 - b) to its channel.
func _paint(grid: PackedFloat32Array, m: Array) -> void:
	var a := Vector2(m[1], m[2])
	var b := Vector2(m[3], m[4])
	var r := float(m[5])
	var s := float(m[6])
	var ch := int(m[0])
	var px := SIZE / (2.0 * half)       # texels per metre
	var lo := (Vector2(minf(a.x, b.x), minf(a.y, b.y)) - Vector2(r, r) + Vector2(half, half)) * px
	var hi := (Vector2(maxf(a.x, b.x), maxf(a.y, b.y)) + Vector2(r, r) + Vector2(half, half)) * px
	var ba := b - a
	var bb := maxf(ba.dot(ba), 1e-10)
	for y in range(maxi(0, floori(lo.y)), mini(SIZE, ceili(hi.y) + 1)):
		for x in range(maxi(0, floori(lo.x)), mini(SIZE, ceili(hi.x) + 1)):
			var p := Vector2((x + 0.5) / px - half, (y + 0.5) / px - half)
			var pa := p - a
			var h := clampf(pa.dot(ba) / bb, 0.0, 1.0)
			var d := (pa - ba * h).length() / r
			if d >= 1.0:
				continue
			var w := s * (1.0 - d * d)
			var i := (y * SIZE + x) * 2 + ch
			grid[i] = 1.0 - (1.0 - grid[i]) * (1.0 - w)


## Sets the mound's material up: the history map and this bout's marks (the
## strongest MAX_LIVE if there are more).
func apply(mat: ShaderMaterial, bout_marks: Array, history_tex: ImageTexture) -> void:
	material = mat
	live = bout_marks.duplicate()
	if live.size() > MAX_LIVE:
		live.sort_custom(func(x, y): return float(x[6]) > float(y[6]))
		live = live.slice(0, MAX_LIVE)
	var la := PackedVector4Array()
	var lb := PackedVector4Array()
	la.resize(MAX_LIVE)
	lb.resize(MAX_LIVE)
	for i in live.size():
		var m: Array = live[i]
		la[i] = Vector4(m[1], m[2], m[3], m[4])
		lb[i] = Vector4(m[5], m[6], m[7], m[0])
	mat.set_shader_parameter("wear_on", true)
	mat.set_shader_parameter("wear_half", half)
	mat.set_shader_parameter("wear_map", history_tex)
	mat.set_shader_parameter("wear_has_map", history_tex != null)
	mat.set_shader_parameter("wear_live_a", la)
	mat.set_shader_parameter("wear_live_b", lb)
	mat.set_shader_parameter("wear_live_n", live.size())
	# --clay-tone=DARK,LIGHT: each tone step's share (dohyo.gdshaderinc wear_dark / wear_light)
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--clay-tone="):
			var v := a.get_slice("=", 1).split(",")
			mat.set_shader_parameter("wear_dark", float(v[0]))
			if v.size() > 1:
				mat.set_shader_parameter("wear_light", float(v[1]))
	update(0.0)


## Turns the marks off on a material (a replay without them on the same dohyo).
static func clear(mat: ShaderMaterial) -> void:
	if mat:
		mat.set_shader_parameter("wear_on", false)


func update(t: float) -> void:
	if material:
		material.set_shader_parameter("wear_time", t)
