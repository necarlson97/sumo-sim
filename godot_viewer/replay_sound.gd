extends Node3D
## Sound for the replay viewer (docs/sound.md): the catalog's events played on the replay
## clock, from where they happen, in one of the sound families (`../assets/sounds/<family>/
## <id>_<n>.ogg`, the manifest `../assets/sounds/clips.json`).
##
## plan(data, icons, thuds, win, win_thud) (from replay_viewer.gd _build) works out everything once:
## one-shots `_events` ([t, clip id, where, dB, key], sorted), level-driven loops `_spans`
## (slides, belt grips under strain, a drive, a daze: per-frame level and place) and the beds
## (the venue's, the crowd's murmur). Each frame it reads the viewer's clock:
##   - one-shots fire as the playhead crosses them going forward (less than JUMP s a frame);
##     a scrub jump, restart or going back fires nothing and stops what was playing;
##     ← / → steps fire what they cross even while paused, to audit a moment
##   - every replay player's pitch_scale is the replay speed (slow motion drops in pitch,
##     as a slowed tape would); the beds keep theirs
##   - pause freezes the one-shots and loops; the beds play on
## A variant is chosen by a hash of (clip, event), so a replay sounds the same every time.
## A family without a clip plays the default family's (clips.json "default_family").
##
## The crowd's clips come in tiers by how many sit (crowd.gd head_count(), the shimpan left out):
## `<id>.low` / `.medium` / `.high` (TIERS), none while nobody does; a family missing a tier plays
## its nearest one, then the untiered id, then the default family's. Read as they play, so the A
## key's crowd setting carries straight through.
##
## Off until asked: M (or the button by the venue's) cycles off, then the families in
## clips.json's order (acoustic, chiptune, realistic, cartoon). `--sound-family=NAME` starts on
## one, `--sound=0` leaves it out, `--sound-volume=DB` shifts everything, `--sound-log` prints the plan.
## Not in embedded viewers (the grid, the announcer, labs); in --shot stills it plans but never
## plays, so the faces' speaking mouths show there too.
##
## Voices (sound/voices.py bakes them, `../assets/sounds/voices/baked/<family>/<voice>/<utt>_<n>.ogg`
## and index.json): _plan_voices works out who says what when from the replay (the kiai, blows taken,
## strikes, falls, drives, panting, after the result; the gyoji's hakkeyoi, nokotta while someone is
## pressed, yoi hakkeyoi in a stalemate, hansoku, shobu ari / shobu atta), one utterance per speaker
## at a time (_resolve_turns). Each wrestler speaks in the pitch band nearest their roster pitch
## (interview.py's), pitch_scaled the rest; a player rides each head, and the utterances' mouth tracks
## become the faces' mouth_spans (the gyoji's replace its seeded talking). Muted under VOICE_MIN_SPEED.

const JUMP := 0.25            # s: a clock step longer than this is a jump, not playing
const POOL := 32              # one-shot players (the oldest is cut off past that)
const UNIT_SIZE := 4.0        # m at which a 3D sound plays at its own level
const MAX_DIST := 60.0
const SPAN_POOL := 10         # loop players for slides, grips, drives, dazes
const CROWD_DB := -2.0        # the crowd's reactions over their files' level
const BED_DB := -6.0           # the beds at half their files' level (2026-12-14: they sat too loud)
const MURMUR_DB := -9.0
# crowd tiers: [fewest heads, dB over the clips' level]
const TIERS := {"low": [1, -6.0], "medium": [40, -2.0], "high": [300, 0.0]}   # Throne Hall full: 92 heads, Caldera full: 776
const TIER_ORDER := {"low": ["low", "medium", "high"], "medium": ["medium", "low", "high"], "high": ["high", "medium", "low"]}
const TIERED := ["crowd.murmur", "crowd.cheer_tachiai", "crowd.gasp_edge", "crowd.ooh_thud", "crowd.roar_win"]

# force -> loudness: [floor (below: silent), full], log scaled from -18 dB at the floor to 0 dB
const RANGE := {
	"hit.slap": [200.0, 2500.0], "hit.fist": [200.0, 2500.0], "hit.body": [500.0, 4000.0],
	"hit.head": [500.0, 3000.0], "hit.light": [60.0, 500.0], "hit.clash": [1000.0, 6000.0],
	"thud.foot": [350.0, 4000.0], "thud.hand": [200.0, 3000.0], "thud.knee": [300.0, 4000.0],
	"thud.body": [600.0, 12000.0], "thud.win": [0.0, 8000.0], "joint.limit": [5.0, 30.0],
	"crowd.ooh_thud": [4000.0, 12000.0], "step.bale": [150.0, 3000.0],
}
const LIGHT_GAP := 0.15       # s between one wrestler's light pats
const LIGHT_NEAR := 0.1       # s: a pat this near a blow on the same body is the blow's
const CLASH_NEAR := 0.06      # s: blows this near the clash are the clash
const SLIP_MM := 4.0          # grip slip in a frame that squeaks
const SLIP_GAP := 0.3
const BALE_BAND := [-0.12, 0.25]   # m from the ring's radius a foot on the bales is in
const BALE_GAP := 0.4
const BALE_FORCE := 150.0     # N: a recorded bale contact lighter than this (a brush, a rest) is silent
const OOH_GAP := 1.5
const EDGE_IN := 0.5          # m: a pelvis this near the bales has the crowd gasp (crowd.gd's)
const EDGE_OUT := 0.8
# voices (sound/voices.py bakes them): wrestlers and the gyoji, one utterance per mouth at a time
const VOICE_DB := 0.0
const VOICE_MIN_SPEED := 0.2   # slower than this a voice is mud: muted (docs/sound.md)
const HIT_VOICE := 800.0       # N: a blow taken this hard is voiced
const FALL_VOICE := 2500.0     # N: a thud of a body part (not a foot) this hard
const VOICE_GAP := 0.5         # s between one speaker's reactions of a kind
const NOKOTTA_EVERY := 0.8     # s between the gyoji's calls on average: each gap is this x 0.7..1.6 (_spread)
const GRUNT_KEEP := 0.5        # share of the wrestlers' reactions (blows, strikes, falls, strain, panting) voiced
const VOICE_JITTER := 1.0      # semitones either way an utterance's pitch is moved, per utterance
const STALE_AFTER := 1.5       # s of a held stalemate before "yoi hakkeyoi"
const STALE_EVERY := 2.5
const DEFAULT_HZ := [125.0, 112.0]   # a / b without a roster pitch (training bodies)

var families: Array = []
var family := ""
var default_family := "realistic"
signal changed                # the family or on / off (the viewer's button label)
var ok := true                # the manifest was found
var enabled := false          # playing (M turns it on)
var volume_db := 0.0
var log_plan := false
var still := false            # a --shot still: plans (the faces' mouths) but never plays
var clips := {}               # id -> manifest entry
var _files := {}              # family -> {id: [variant numbers]}
var _streams := {}            # path -> AudioStream (null: unreadable)
var _sounds_dir := ""
var _events: Array = []       # [t, id, where, dB, key]; where: Vector3, [body, local] or null (non-spatial)
var _next := 0
var _prev_t := 0.0
var _pool: Array = []         # AudioStreamPlayer3D
var _flat: Array = []         # AudioStreamPlayer (non-spatial one-shots)
var _started := {}            # player -> start order
var _order := 0
var _spans: Array = []        # {id, t0, t1, ts (PackedFloat32Array), lv (levels), at (Vector3s) or body/local, player, key}
var _span_players: Array = []
var _span_cur: Array = []     # per span player: the span index it plays (-1 none)
var _beds: Array = []         # {id, player, db}
var _viewer: Node = null
var _bodies: Array = []
var _label: Label = null
var _vindex := {}             # assets/sounds/voices/baked/index.json
var _voices: Array = []       # [t, speaker, utterance, variant, dB, priority, cut (t or INF)]
var _vnext := 0
var _speakers: Array = []     # {role, prefix, voice (folder), k (pitch over the band), player, face}
var _body_names: Array = []
var _label_t := 0.0


func _init() -> void:
	name = "Sound"


func _ready() -> void:
	_viewer = get_parent()
	_sounds_dir = ProjectSettings.globalize_path("res://").path_join("../assets/sounds").simplify_path()
	var m = JSON.parse_string(FileAccess.get_file_as_string(_sounds_dir.path_join("clips.json")))
	if not m is Dictionary:
		push_warning("sound: no manifest at " + _sounds_dir)
		ok = false
		return
	families = m.get("families", [])
	default_family = str(m.get("default_family", "realistic"))
	for c in m.get("clips", []):
		clips[c["id"]] = c
	family = default_family
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--sound-family="):
			family = a.get_slice("=", 1)
			enabled = true
		elif a.begins_with("--sound-volume="):
			volume_db = float(a.get_slice("=", 1))
		elif a == "--sound-log":
			log_plan = true
		elif a.begins_with("--shot="):
			still = true
	for f in families:
		_files[f] = _scan(f)
	var vi = JSON.parse_string(FileAccess.get_file_as_string(_sounds_dir.path_join("voices/baked/index.json")))
	if vi is Dictionary:
		_vindex = vi
	for i in POOL:
		var p := AudioStreamPlayer3D.new()
		p.unit_size = UNIT_SIZE
		p.max_distance = MAX_DIST
		p.attenuation_filter_db = 0.0      # no muffling with distance: the camera is never far
		p.doppler_tracking = AudioStreamPlayer3D.DOPPLER_TRACKING_DISABLED
		add_child(p)
		_pool.append(p)
	for i in 4:
		var q := AudioStreamPlayer.new()
		add_child(q)
		_flat.append(q)
	for i in SPAN_POOL:
		var p := AudioStreamPlayer3D.new()
		p.unit_size = UNIT_SIZE
		p.max_distance = MAX_DIST
		p.attenuation_filter_db = 0.0
		add_child(p)
		_span_players.append(p)
		_span_cur.append(-1)


## The button's label (replay_viewer.gd), as the venue's reads.
func button_text() -> String:
	return "M sound: " + (family if enabled else "off")


## {clip id: [variants]} in a family's folder.
func _scan(fam: String) -> Dictionary:
	var out := {}
	var d := DirAccess.open(_sounds_dir.path_join(fam))
	if d == null:
		return out
	for f in d.get_files():
		if not f.ends_with(".ogg"):
			continue
		var stem := f.get_basename()
		var cut := stem.rfind("_")
		if cut < 0:
			continue
		var id := stem.substr(0, cut)
		if not out.has(id):
			out[id] = []
		out[id].append(int(stem.substr(cut + 1)))
	for id in out:
		out[id].sort()
	return out


## [family, clip id] that plays `id` now: the current family's, else the default's; a crowd
## clip in the tier for the heads seated (its nearest tier, else untiered). Empty: nothing.
func _resolve(id: String) -> Array:
	var ids := [id]
	if id in TIERED:
		var tier := _crowd_tier()
		if tier == "":
			return []
		ids = TIER_ORDER[tier].map(func(x): return id + "." + x) + [id]
	for fam in [family, default_family]:
		for cid in ids:
			if _files.get(fam, {}).has(cid):
				return [fam, cid]
	return []


## The stream for a clip's variant chosen by `key` (see _resolve), null for none.
func _stream(id: String, key: int) -> AudioStream:
	var r := _resolve(id)
	if r.is_empty():
		return null
	var fam: String = r[0]
	id = r[1]
	var vs: Array = _files.get(fam, {}).get(id, [])
	var n: int = vs[posmod(key, vs.size())]
	var path := _sounds_dir.path_join("%s/%s_%d.ogg" % [fam, id, n])
	if not _streams.has(path):
		var s := AudioStreamOggVorbis.load_from_file(path)
		var base_id := id
		for tr in TIERS:
			base_id = base_id.trim_suffix("." + tr)
		if s and str(clips.get(id, clips.get(base_id, {})).get("kind", "one")) == "loop":
			s.loop = true
		_streams[path] = s
	return _streams[path]


static func _hash(a: String, b: int) -> int:
	return absi(hash(a + ":" + str(b)))


## dB for a force on a clip's RANGE (null: under the floor, silent).
static func _gain(id: String, force: float):
	var r: Array = RANGE.get(id, [0.0, 1.0])
	if force < r[0]:
		return null
	var lo := maxf(r[0], 1.0)
	var k := clampf(log(maxf(force, lo) / lo) / log(maxf(r[1] / lo, 1.0001)), 0.0, 1.0)
	return -18.0 + 18.0 * k


# ---------------------------------------------------------------- the plan

func plan(data: Dictionary, icons, thuds: Array, win: Dictionary, win_thud = null) -> void:
	_stop_all()
	_events.clear()
	_spans.clear()
	_next = 0
	_vnext = 0
	_prev_t = 0.0
	if not ok:
		return
	_bodies = _viewer.bodies
	var index := {}
	for i in data["bodies"].size():
		index[str(data["bodies"][i])] = i
	var geoms := {}
	for g in data["geoms"]:
		geoms[str(g["name"])] = g
	var dt: float = data.get("dt", 0.02)
	var frames: Array = data.get("frames", [])
	var total := (frames.size() - 1) * dt
	var clash_t: float = icons.clash_t if icons else -1.0
	var ring: float = data.get("ring_radius", 2.275)

	# the clash: midway between the pelvises then
	if clash_t >= 0.0:
		var mid := (_frame_pos(frames, index, "a_pelvis", clash_t, dt) + _frame_pos(frames, index, "b_pelvis", clash_t, dt)) * 0.5
		_add(clash_t, "hit.clash", mid, 0.0)
	var blows := {}     # body index -> [t] of blows on it, for the light pats to make way
	for ev in data.get("events", []):
		var pre := str(ev.get("prefix", ""))
		# blows dealt: open hand or fist, where they landed
		for s in ev.get("hand_strikes", []):
			var t := float(s.get("t0", 0.0))
			if clash_t >= 0.0 and absf(t - clash_t) < CLASH_NEAR:
				continue
			var id := "hit.fist" if s.get("fist", false) else "hit.slap"
			var g = _gain(id, float(s.get("smack", 0.0)))
			if g == null:
				continue
			var at = _v3(s["at"]) if s.has("at") else null
			_add(t, id, at, g)
			if s.get("kinjite", false):
				_add(t, "hit.foul", at, 0.0)
			if s.has("body"):
				_note(blows, int(s["body"]), t)
		# blows taken not by a hand (heads, shoulders, chests), and the head's crack under any
		for im in ev.get("impacts", []):
			if not im.has("peak"):
				continue
			var t := float(im["t"])
			if clash_t >= 0.0 and absf(t - clash_t) < CLASH_NEAR:
				continue
			var by_hand := str(im.get("with", "")).begins_with("hand") or str(im.get("with", "")).begins_with("forearm")
			var head := str(im.get("region", "")) == "head"
			var where := [int(im["body"]), _v3(im.get("local", [0, 0, 0]))]
			if not by_hand:
				var g = _gain("hit.head" if head else "hit.body", float(im["peak"]))
				if g != null:
					_add(t, "hit.head" if head else "hit.body", where, g)
			elif head:
				var g = _gain("hit.head", float(im["peak"]))
				if g != null:
					_add(t, "hit.head", where, g - 6.0)
			_note(blows, int(im["body"]), t)
		# light pats, thinned
		var last := -INF
		for r in ev.get("ripples", []):
			var t := float(r["t"])
			if t - last < LIGHT_GAP or _near(blows, int(r["body"]), t, LIGHT_NEAR):
				continue
			var g = _gain("hit.light", float(r.get("smack", 0.0)))
			if g == null:
				continue
			_add(t, "hit.light", [int(r["body"]), _v3(r.get("local", [0, 0, 0]))], g)
			last = t
		# the ground
		for th in ev.get("thuds", []):
			if win_thud != null and th == win_thud:
				continue
			var part := str(th.get("part", ""))
			var id := "thud.body"
			if part.begins_with("foot"):
				id = "thud.foot"
			elif part.begins_with("hand") or part.begins_with("forearm"):
				id = "thud.hand"
			elif part.begins_with("knee") or part.begins_with("shin"):
				id = "thud.knee"
			var g = _gain(id, float(th.get("smack", 0.0)))
			if g != null:
				_add(float(th["t"]), id, _v3(th["at"]), g)
		for tc in ev.get("touches", []):
			if str(tc.get("kind", "")) == "out" and not (not win.is_empty() and absf(float(tc["t"]) - float(win["t"])) < 0.05):
				_add(float(tc["t"]), "step.out", _v3(tc["at"]), 0.0)
		# grips: taken (belt or skin), slipping, let go, torn away; belts under strain loop
		_plan_grips(ev, data, index, geoms, frames, dt, pre)
		for ge in ev.get("grip_ends", []):
			var why := str(ge.get("why", ""))
			if why in ["release", "break"]:
				var hand = _hand_where(geoms, index, pre, str(ge.get("hand", "l")))
				_add(float(ge["t"]), "grip.release" if why == "release" else "grip.break", hand, 0.0)
	# joints driven past their stops
	var sig: Dictionary = data.get("signals", {})
	var lim = sig.get("limit", [])
	if lim is Array:
		for i in lim.size():
			var pre: String = ["a_", "b_"][i] if i < 2 else ""
			for l in (lim[i] if lim[i] is Array else []):
				var g = _gain("joint.limit", float(l.get("energy", 0.0)))
				if g != null:
					var b := _joint_body(index, pre, str(l.get("joint", "")))
					_add(float(l["t"]), "joint.limit", [b, Vector3.ZERO] if b >= 0 else null, g)
	# the bout-ending touch
	if not win.is_empty():
		var g = _gain("thud.win", float(win_thud["smack"])) if win_thud != null else -6.0
		var at = _v3(win_thud["at"]) if win_thud != null else _v3(win["at"])
		_add(float(win_thud["t"]) if win_thud != null else float(win["t"]), "thud.win", at, g if g != null else -6.0)
	# the icons' moments: knocks, lifts, hooks, verdicts; dazes loop
	if icons:
		for ic in icons.icons:
			var use := str(ic.get("use", ""))
			var body: Node3D = ic.get("body")
			var bi := _bodies.find(body)
			var where = [bi, ic.get("local", Vector3.ZERO)] if bi >= 0 else null
			match use:
				"knock": _add(float(ic["t0"]), "hit.knock", where, 0.0)
				"lift": _add(float(ic["t0"]), "lift.up", where, 0.0)
				"trip": _add(float(ic["t0"]), "leg.hook", null, -3.0)
				"drill_pass": _add(float(ic["t0"]), "drill.pass", null, 0.0)
				"drill_fail": _add(float(ic["t0"]), "drill.fail", null, 0.0)
				"daze":
					if bi >= 0:
						_spans.append({"id": "hit.daze", "t0": float(ic["t0"]), "t1": minf(float(ic["t1"]), total + 1.0),
							"body": bi, "local": ic.get("local", Vector3.ZERO), "level": 1.0})
		for sl in icons.slides:
			_span_from_samples("slide.foot", sl)
	_plan_bales(data, index, geoms, frames, dt, ring)
	_plan_drives(data, index, frames, dt)
	_plan_crowd(data, index, frames, dt, ring, clash_t, win, thuds)
	_body_names = data["bodies"]
	_plan_voices(data, index, frames, dt, ring, clash_t)
	_events.sort_custom(func(a, b): return a[0] < b[0])
	for i in _events.size():
		_events[i][4] = _hash(_events[i][1], i)
	_assign_span_players()
	_start_beds(data)
	_attach_speakers()
	if log_plan:
		print("sound plan: %d one-shots, %d loop spans, %s" % [_events.size(), _spans.size(), family if enabled else "off (M turns it on)"])
		for e in _events:
			print("  %6.2f  %-20s %+5.1f dB" % [e[0], e[1], e[3]])
		for s in _spans:
			print("  %6.2f-%6.2f  %s (loop)" % [s["t0"], s["t1"], s["id"]])
		for v in _voices:
			var sp: Dictionary = _speakers[v[1]]
			print("  %6.2f  voice %-6s %-13s %d  %+5.1f dB%s" % [v[0], sp["prefix"] if sp["role"] == "wrestler" else "gyoji",
				v[2], v[3], v[4], ("  (cut %.2f)" % v[6]) if v[6] < INF else ""])


func _add(t: float, id: String, where, db: float) -> void:
	_events.append([t, id, where, db, 0])


static func _note(d: Dictionary, k: int, t: float) -> void:
	if not d.has(k):
		d[k] = []
	d[k].append(t)


static func _near(d: Dictionary, k: int, t: float, within: float) -> bool:
	for b in d.get(k, []):
		if absf(float(b) - t) < within:
			return true
	return false


static func _v3(a) -> Vector3:
	if a is Vector3:
		return a
	return Vector3(float(a[0]), float(a[1]), float(a[2]))


static func _frame_pos(frames: Array, index: Dictionary, body: String, t: float, dt: float) -> Vector3:
	if not index.has(body) or frames.is_empty():
		return Vector3.ZERO
	var f := clampi(roundi(t / dt), 0, frames.size() - 1)
	return _v3(frames[f]["p"][index[body]])


static func _frame_xf(frames: Array, k: int, f: int) -> Transform3D:
	var fr: Dictionary = frames[clampi(f, 0, frames.size() - 1)]
	var q: Array = fr["q"][k]
	return Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), _v3(fr["p"][k]))


## A hand: [its body, the hand geom's place on it] (hands are geoms on the forearms).
static func _hand_where(geoms: Dictionary, index: Dictionary, pre: String, hand: String):
	var g = geoms.get(pre + "hand_" + hand)
	if g == null:
		var fb = index.get(pre + "forearm_" + hand)
		return [int(fb), Vector3.ZERO] if fb != null else null
	return [int(g["body"]), _v3(g["pos"])]


## The body a joint name moves (signals.limit), -1 if none fits.
static func _joint_body(index: Dictionary, pre: String, joint: String) -> int:
	var side := joint.substr(joint.length() - 1) if joint.ends_with("_l") or joint.ends_with("_r") else ""
	var map := {"neck": "head", "lumbar": "abdomen", "thoracic": "chest", "hip": "thigh", "knee": "shin",
		"ankle": "foot", "shoulder": "upper_arm", "elbow": "forearm"}
	for k in map:
		if joint.begins_with(k):
			var name: String = pre + map[k] + ("_" + side if side != "" and map[k] not in ["head", "abdomen", "chest"] else "")
			return int(index.get(name, -1))
	return int(index.get(pre + "pelvis", -1))


func _plan_grips(ev: Dictionary, data: Dictionary, index: Dictionary, geoms: Dictionary, frames: Array,
		dt: float, pre: String) -> void:
	var rows: Array = ev.get("grips", [])
	var fields: Array = data.get("grip_fields", ["body", "force"])
	var stride := fields.size()
	var i_force := fields.find("force")
	var i_slip := fields.find("slip_mm")
	var names: Array = data["bodies"]
	for h in 2:
		var hand: String = ["l", "r"][h]
		var where = _hand_where(geoms, index, pre, hand)
		var held := -1
		var last_slip := -INF
		var span = null
		for f in rows.size():
			var row: Array = rows[f]
			if row.size() < stride * 2:
				continue
			var b := int(row[h * stride])
			var t := f * dt
			if b >= 0 and held < 0:
				var belt := b < names.size() and str(names[b]).ends_with("pelvis")
				_add(t, "grip.take.belt" if belt else "grip.take.skin", where, 0.0)
			if b >= 0 and i_slip >= 0 and float(row[h * stride + i_slip]) > SLIP_MM and t - last_slip > SLIP_GAP:
				_add(t, "grip.slip", where, -3.0)
				last_slip = t
			# a belt hold's strain, by the hold's force share
			var on_belt := b >= 0 and b < names.size() and str(names[b]).ends_with("pelvis")
			if on_belt and where != null:
				if span == null:
					span = {"id": "grip.strain", "t0": t, "ts": PackedFloat32Array(), "lv": PackedFloat32Array(),
						"body": where[0], "local": where[1]}
				span["ts"].append(t)
				span["lv"].append(clampf(float(row[h * stride + i_force]) if i_force >= 0 else 0.5, 0.0, 1.0))
			elif span != null:
				span["t1"] = t
				_spans.append(span)
				span = null
			held = b
		if span != null:
			span["t1"] = rows.size() * dt
			_spans.append(span)


## A slide's samples [t, at, vel, load] (event_icons.gd) as a loop span: level load x speed.
func _span_from_samples(id: String, samples: Array) -> void:
	if samples.is_empty():
		return
	var s := {"id": id, "t0": float(samples[0][0]), "t1": float(samples[-1][0]) + 0.04,
		"ts": PackedFloat32Array(), "lv": PackedFloat32Array(), "at": PackedVector3Array()}
	for smp in samples:
		s["ts"].append(float(smp[0]))
		s["lv"].append(clampf(float(smp[3]) * (smp[2] as Vector3).length() / 1.2, 0.0, 1.0))
		s["at"].append(smp[1])
	_spans.append(s)


## Parts coming onto the straw bales. Replays from 2026-12-09 record them (events "bales": each new contact
## of a part with a ring bale, its peak force and closing speed; SumoEnv): those play, one a part per
## BALE_GAP and none under BALE_FORCE. Older replays derive them: a foot low (near its lowest) crossing
## into the bale band.
func _plan_bales(data: Dictionary, index: Dictionary, geoms: Dictionary, frames: Array, dt: float, ring: float) -> void:
	if not data.get("dohyo", false) or frames.size() < 3:
		return
	var recorded := false
	for ev in data.get("events", []):
		if ev.has("bales"):
			recorded = true
			var last := {}
			for bl in ev["bales"]:
				var t := float(bl["t"])
				var part := str(bl.get("part", ""))
				if float(bl.get("force", 0.0)) < BALE_FORCE or t - float(last.get(part, -INF)) < BALE_GAP:
					continue
				last[part] = t
				var g = _gain("step.bale", float(bl.get("force", 0.0)))
				_add(t, "step.bale", _v3(bl["at"]), g if g != null else -6.0)
	if recorded:
		return
	for pre in ["a_", "b_"]:
		for side in ["l", "r"]:
			var k = index.get(pre + "foot_" + side)
			if k == null:
				continue
			var low := INF
			for fr in frames:
				low = minf(low, float(fr["p"][k][1]))
			var inside := false
			var last := -INF
			for f in frames.size():
				var p := _v3(frames[f]["p"][k])
				var r := Vector2(p.x, p.z).length() - ring
				var on := r > BALE_BAND[0] and r < BALE_BAND[1] and p.y < low + 0.06
				if on and not inside and f * dt - last > BALE_GAP and f > 0:
					_add(f * dt, "step.bale", p, -3.0)
					last = f * dt
				inside = on


## A drive: motion rows where one drives the other back (event_icons.gd _add_drives' rule).
func _plan_drives(data: Dictionary, index: Dictionary, frames: Array, dt: float) -> void:
	var evs: Array = data.get("events", [])
	var fields: Array = data.get("motion_fields", [])
	var i_drive := fields.find("drive")
	var i_push := fields.find("push")
	if evs.size() < 2 or i_drive < 0 or i_push < 0:
		return
	for w in 2:
		var mine: Array = evs[w].get("motion", [])
		var theirs: Array = evs[1 - w].get("motion", [])
		var span = null
		for f in mini(mine.size(), theirs.size()):
			var on := float(mine[f][i_drive]) > 0.25 and float(mine[f][i_push]) > 60.0 and float(theirs[f][i_drive]) < 0.0
			if on:
				if span == null:
					span = {"id": "push.drive", "t0": f * dt, "ts": PackedFloat32Array(), "lv": PackedFloat32Array(),
						"at": PackedVector3Array()}
				span["ts"].append(f * dt)
				span["lv"].append(clampf(float(mine[f][i_push]) / 1500.0, 0.2, 1.0))
				span["at"].append((_frame_pos(frames, index, "a_pelvis", f * dt, dt) + _frame_pos(frames, index, "b_pelvis", f * dt, dt)) * 0.5)
			elif span != null:
				span["t1"] = f * dt
				if span["t1"] - span["t0"] >= 0.3:
					_spans.append(span)
				span = null
		if span != null:
			span["t1"] = frames.size() * dt
			if span["t1"] - span["t0"] >= 0.3:
				_spans.append(span)


## The crowd's voice, played only while the venue seats one (crowd.gd mode not off): a cheer at the
## clash, a gasp as a pelvis comes to the bales, an ooh at a hard fall, the roar at the win.
func _plan_crowd(data: Dictionary, index: Dictionary, frames: Array, dt: float, ring: float, clash_t: float,
		win: Dictionary, thuds: Array) -> void:
	if clash_t >= 0.0:
		_add(clash_t + 0.12, "crowd.cheer_tachiai", null, CROWD_DB)
	if data.get("dohyo", false):
		for pre in ["a_", "b_"]:
			var k = index.get(pre + "pelvis")
			if k == null:
				continue
			var near := Vector2(frames[0]["p"][k][0], frames[0]["p"][k][2]).length() > ring - EDGE_IN
			for f in frames.size():
				var r := Vector2(frames[f]["p"][k][0], frames[f]["p"][k][2]).length()
				if not near and r > ring - EDGE_IN:
					near = true
					if win.is_empty() or f * dt < float(win["t"]) - 0.3:
						_add(f * dt + 0.1, "crowd.gasp_edge", null, CROWD_DB)
				elif near and r < ring - EDGE_OUT:
					near = false
	var last := -INF
	for th in thuds:
		var g = _gain("crowd.ooh_thud", float(th.get("smack", 0.0)))
		var late := not win.is_empty() and float(th["t"]) > float(win["t"]) - 0.3
		if g != null and not late and not str(th.get("part", "")).begins_with("foot") and float(th["t"]) - last > OOH_GAP:
			_add(float(th["t"]) + 0.15, "crowd.ooh_thud", null, CROWD_DB + g * 0.5)
			last = float(th["t"])
	var wt := float(win["t"]) if not win.is_empty() else -1.0
	var res: Dictionary = data.get("result", {})
	if wt < 0.0 and (res.get("win", false) or res.get("loss", false)):
		wt = float(res.get("t", -1.0))
	if wt >= 0.0:
		_add(wt + 0.05, "crowd.roar_win", null, CROWD_DB)


func _crowd_on() -> bool:
	return _crowd_tier() != ""


## "low" / "medium" / "high" by the heads seated (TIERS), "" with nobody (or only the shimpan).
func _crowd_tier() -> String:
	var c := _viewer.get_node_or_null("Crowd")
	if c == null or str(c.get("mode")) == "off" or not c.has_method("head_count"):
		return ""
	var n: int = c.head_count()
	var out := ""
	for tr in TIERS:
		if n >= int(TIERS[tr][0]):
			out = tr
	return out


## Loop spans onto SPAN_POOL players: each to one free over its whole time (else none).
func _assign_span_players() -> void:
	_spans.sort_custom(func(a, b): return a["t0"] < b["t0"])
	var free_at := []
	free_at.resize(SPAN_POOL)
	free_at.fill(-INF)
	for i in _spans.size():
		var s: Dictionary = _spans[i]
		s["key"] = _hash(s["id"], i)
		s["idx"] = i
		s["player"] = -1
		for p in SPAN_POOL:
			if free_at[p] <= s["t0"]:
				s["player"] = p
				free_at[p] = s["t1"] + 0.1
				break


func _start_beds(data: Dictionary) -> void:
	for b in _beds:
		b["player"].queue_free()
	_beds.clear()
	var vid := str(_viewer.venue_of(data)) if data.get("dohyo", false) else ""
	_add_bed("venue." + vid if vid != "" and clips.has("venue." + vid) else "venue.bare", BED_DB)
	_add_bed("crowd.murmur", MURMUR_DB)     # (in the tier seated, silent with nobody: _process)


func _add_bed(id: String, db: float) -> void:
	var p := AudioStreamPlayer.new()
	add_child(p)
	_beds.append({"id": id, "player": p, "db": db})
	_play_bed(_beds[-1])


func _play_bed(b: Dictionary) -> void:
	var p: AudioStreamPlayer = b["player"]
	var s := _stream(b["id"], 0)
	p.stop()
	b["tier"] = _crowd_tier()
	if s == null or not enabled or still:
		return
	p.stream = s
	p.volume_db = b["db"] + volume_db + (float(TIERS[b["tier"]][1]) if b["tier"] != "" else 0.0)
	b["off"] = float(_hash(b["id"], 7) % 1000) / 1000.0 * s.get_length()
	p.play(_bed_pos(b))


## Where a bed's loop is at the playhead: the beds run on the replay clock too (a scrub or restart
## seeks them, a pause holds them, the speed retunes them), from a fixed offset into the loop.
func _bed_pos(b: Dictionary) -> float:
	var p: AudioStreamPlayer = b["player"]
	var len := p.stream.get_length() if p.stream else 0.0
	var t: float = _viewer.play_time if _viewer and not _viewer.frames.is_empty() else 0.0
	return fposmod(float(b.get("off", 0.0)) + t, maxf(len, 0.01))


# ---------------------------------------------------------------- voices

## Who says what when (docs/sound.md "Wrestler voices", "The gyoji"), from the replay alone so old
## replays get it too; then one utterance per speaker at a time (a higher priority cuts the one
## speaking off, a lower or equal one is dropped).
func _plan_voices(data: Dictionary, index: Dictionary, frames: Array, dt: float, ring: float, clash_t: float) -> void:
	_voices.clear()
	for sp in _speakers:
		if sp["player"] != null and is_instance_valid(sp["player"]):
			sp["player"].queue_free()
	_speakers.clear()
	if _vindex.is_empty() or frames.is_empty():
		return
	var total := (frames.size() - 1) * dt
	var res: Dictionary = data.get("result", {})
	var end_t := float(res["t"]) if res.has("t") else total
	var decided: bool = res.get("win", false) or res.get("loss", false)
	var evs: Array = data.get("events", [])
	var by_pre := {}
	for ev in evs:
		by_pre[str(ev.get("prefix", ""))] = ev
	var faces := {}
	for f in data.get("faces", []):
		faces[str(f.get("prefix", ""))] = f
	var drives := _drive_spans(data, dt)
	for side in 2:
		var pre: String = ["a_", "b_"][side]
		if not index.has(pre + "head"):
			continue
		var hz := _wrestler_hz(data, side)
		var band := _nearest_band(hz)
		_speakers.append({"role": "wrestler", "prefix": pre, "voice": "w" + String.num(band).trim_suffix(".0"), "k": hz / band,
			"player": null, "face": null})
		var who := _speakers.size() - 1
		if clash_t >= 0.0:
			_say(clash_t - 0.12, who, "hah", 0.0, 3)
		var ev: Dictionary = by_pre.get(pre, {})
		var last := -INF
		for im in ev.get("impacts", []):
			var t := float(im.get("t", 0.0))
			if float(im.get("peak", 0.0)) < HIT_VOICE or t - last < VOICE_GAP or (clash_t >= 0.0 and absf(t - clash_t) < 0.15):
				continue
			var head := str(im.get("region", "")) == "head"
			_say(t + 0.03, who, (["ow", "eh"] if head else ["oof", "ug"])[_hash(pre, roundi(t * 100)) % 2], 0.0, 4, GRUNT_KEEP)
			last = t
		last = -INF
		for st in ev.get("hand_strikes", []):
			var t := float(st.get("t0", 0.0))
			if t - last < VOICE_GAP or (clash_t >= 0.0 and absf(t - clash_t) < 0.15):
				continue
			_say(t, who, ["hn", "hup"][_hash(pre + "s", roundi(t * 100)) % 2], -2.0, 2, GRUNT_KEEP)
			last = t
		for th in ev.get("thuds", []):
			if str(th.get("part", "")).begins_with("foot") or float(th.get("smack", 0.0)) < FALL_VOICE:
				continue
			_say(float(th["t"]) + 0.05, who, ["uh", "oof"][_hash(pre + "f", roundi(float(th["t"]) * 100)) % 2], 0.0, 4, GRUNT_KEEP)
		for sp in drives[side]:
			var t: float = sp[0] + 0.3
			while t < sp[1] - 0.3:
				_say(t, who, "nngh", -3.0, 1, GRUNT_KEEP)
				t += 1.4
		var stam: Array = faces.get(pre, {}).get("stamina", [])
		var next_pant := 0.0
		for i in stam.size():
			var t := i * dt
			if float(stam[i]) < 0.1 and t >= next_pant and t < end_t:
				_say(t, who, "haa", -4.0, 0, GRUNT_KEEP)
				next_pant = t + 1.3
		if decided:
			var won: bool = res.get("win", false) == (side == 0)
			_say(end_t + 0.6 + 0.2 * side, who, "hah" if won else "huff", -6.0 if won else -3.0, 1)
	if data.get("dohyo", false):
		_speakers.append({"role": "gyoji", "prefix": "", "voice": "gyoji", "k": 1.0, "player": null, "face": null})
		var gy := _speakers.size() - 1
		var start := clash_t if clash_t >= 0.0 else 0.0
		if clash_t >= 0.0:
			_say(clash_t - 0.45, gy, "hakkeyoi", 0.0, 3)
		# nokotta while someone is pressed (a pelvis by the bales, or a drive); yoi hakkeyoi in a stalemate
		var ka = index.get("a_pelvis")
		var kb = index.get("b_pelvis")
		var next_call := 0.0
		var still := 0.0
		var next_stale := INF
		for f in frames.size():
			var t := f * dt
			if t < start + 0.4 or t > end_t - 0.2 or ka == null or kb == null:
				continue
			var pa := _v3(frames[f]["p"][ka])
			var pb := _v3(frames[f]["p"][kb])
			var edge := Vector2(pa.x, pa.z).length() > ring - EDGE_IN or Vector2(pb.x, pb.z).length() > ring - EDGE_IN
			var pressed := edge or _in_spans(drives[0], t) or _in_spans(drives[1], t)
			if pressed and t >= next_call:
				_say(t, gy, "nokotta", -1.0, 2)
				next_call = t + NOKOTTA_EVERY * _spread(f)
			var g := maxi(f - 5, 0)
			var va := (pa - _v3(frames[g]["p"][ka])).length() / maxf((f - g) * dt, dt)
			var vb := (pb - _v3(frames[g]["p"][kb])).length() / maxf((f - g) * dt, dt)
			if not pressed and pa.distance_to(pb) < 1.0 and va < 0.15 and vb < 0.15:
				still += dt
				if still >= STALE_AFTER and (next_stale == INF or t >= next_stale):
					_say(t, gy, "yoi_hakkeyoi", -1.0, 1)
					next_stale = t + STALE_EVERY * _spread(f + 7)
			else:
				still = 0.0
				next_stale = INF
		for ev in evs:
			for st in ev.get("hand_strikes", []):
				if st.get("kinjite", false):
					_say(float(st.get("t0", 0.0)) + 0.3, gy, "hansoku", 0.0, 4)
		if res.has("t"):
			var bout: bool = data.get("meta", {}).has("winner")
			_say(end_t + (0.15 if bout else 0.05), gy, "shobu_ari" if bout else "shobu_atta", 0.0, 5)
	_resolve_turns()


func _say(t: float, who: int, utt: String, db: float, prio: int, keep: float = 1.0) -> void:
	if t < 0.0:
		return
	if keep < 1.0 and _unit(utt + "keep" + str(who), roundi(t * 100)) >= keep:
		return
	var vs = _vindex.get("variants", 3)
	var nv := int(vs.get(_speakers[who]["role"], 3)) if vs is Dictionary else int(vs)
	var n := 1 + mini(int(_unit(utt + str(who), roundi(t * 100)) * nv), nv - 1)
	_voices.append([t, who, utt, n, db, prio, INF])


## One utterance per speaker at a time: in time order, one starting while another still speaks cuts it
## off if it matters more (priority), else is dropped.
func _resolve_turns() -> void:
	_voices.sort_custom(func(a, b): return a[0] < b[0])
	var kept: Array = []
	var busy := {}    # speaker -> index in kept of the one speaking
	for v in _voices:
		var sp: Dictionary = _speakers[v[1]]
		var cur = busy.get(v[1])
		if cur != null:
			var c: Array = kept[cur]
			var until := float(c[0]) + _vlen(sp["role"], c[2], c[3]) / maxf(float(sp["k"]), 0.1)
			if float(v[0]) < minf(until, float(c[6])):
				if int(v[5]) > int(c[5]):
					c[6] = v[0]
				else:
					continue
		kept.append(v)
		busy[v[1]] = kept.size() - 1
	_voices = kept


## A gap's factor, 0.7..1.6, hashed from the frame: the gyoji's calls never fall into a beat.
func _spread(f: int) -> float:
	return 0.7 + 0.9 * _unit("spread", f)


## A number in 0..1 fixed by (key, n), well mixed (a string hash's low digits cluster for near keys).
static func _unit(key: String, n: int) -> float:
	var r := RandomNumberGenerator.new()
	r.seed = _hash(key, n)
	return r.randf()


func _vlen(role: String, utt: String, n: int) -> float:
	return float(_vindex.get("lengths", {}).get("%s/%s_%d" % [role, utt, n], 0.5))


func _wrestler_hz(data: Dictionary, side: int) -> float:
	var id := ""
	for f in data.get("faces", []):
		if str(f.get("prefix", "")) == ["a_", "b_"][side] and f.get("name"):
			id = str(f["name"])
	if id == "":
		id = str(data.get("meta", {}).get(["east", "west"][side], ""))
	return float(_vindex.get("wrestlers", {}).get(id, DEFAULT_HZ[side]))


func _nearest_band(hz: float) -> float:
	var best := 0.0
	for b in _vindex.get("bands", [125.0]):
		if best == 0.0 or absf(log(float(b) / hz)) < absf(log(best / hz)):
			best = float(b)
	return best


## Each side's drive spans [[t0, t1]] (_plan_drives' rule: driving the other back, pushing hard).
func _drive_spans(data: Dictionary, dt: float) -> Array:
	var out := [[], []]
	var evs: Array = data.get("events", [])
	var fields: Array = data.get("motion_fields", [])
	var i_drive := fields.find("drive")
	var i_push := fields.find("push")
	if evs.size() < 2 or i_drive < 0 or i_push < 0:
		return out
	for w in 2:
		var mine: Array = evs[w].get("motion", [])
		var theirs: Array = evs[1 - w].get("motion", [])
		var t0 := -1.0
		var n := mini(mine.size(), theirs.size())
		for f in n + 1:
			var on := f < n and float(mine[f][i_drive]) > 0.25 and float(mine[f][i_push]) > 60.0 and float(theirs[f][i_drive]) < 0.0
			if on and t0 < 0.0:
				t0 = f * dt
			elif not on and t0 >= 0.0:
				if f * dt - t0 >= 0.6:
					out[w].append([t0, f * dt])
				t0 = -1.0
	return out


static func _in_spans(spans: Array, t: float) -> bool:
	for s in spans:
		if t >= s[0] and t < s[1]:
			return true
	return false


## Give each speaker a player on its head and its utterances' mouths, once its face exists (the faces
## and the gyoji build theirs on their own schedule).
func _attach_speakers() -> void:
	for i in _speakers.size():
		var sp: Dictionary = _speakers[i]
		var face = null
		var head: Node3D = null
		if sp["role"] == "wrestler":
			for f in _viewer.faces:
				if is_instance_valid(f) and _face_prefix(f) == sp["prefix"]:
					face = f
					head = f
		else:
			for c in _viewer.get_children():
				if str(c.name).begins_with("Gyoji") and c.get("_face") != null and c.get("_head_mi") != null:
					face = c.get("_face")
					head = c.get("_head_mi")
					break
		if face == null or face == sp["face"]:
			continue
		sp["face"] = face
		if sp["player"] != null and is_instance_valid(sp["player"]):
			sp["player"].queue_free()
		var p := AudioStreamPlayer3D.new()
		p.unit_size = UNIT_SIZE
		p.max_distance = MAX_DIST
		p.attenuation_filter_db = 0.0
		p.doppler_tracking = AudioStreamPlayer3D.DOPPLER_TRACKING_DISABLED
		head.add_child(p)
		sp["player"] = p
		face.mouth_spans = _mouth_spans(i)
		if log_plan:
			print("sound: %s voice %s x%.3f, %d mouth spans" % [sp["prefix"] if sp["role"] == "wrestler" else "gyoji",
				sp["voice"], sp["k"], face.mouth_spans.size()])


func _face_prefix(f: Node) -> String:
	var k := _bodies.find(f.get_parent())
	if k < 0 or k >= _body_names.size():
		return ""
	return str(_body_names[k]).substr(0, 2)


## [t0, t1, art] mouth spans for a speaker's utterances (rests left to the face's own).
func _mouth_spans(who: int) -> Array:
	var out: Array = []
	var role: String = _speakers[who]["role"]
	var k := maxf(float(_speakers[who]["k"]), 0.1)
	var mouths: Dictionary = _vindex.get("mouths", {})
	for v in _voices:
		if v[1] != who:
			continue
		var track: Array = mouths.get("%s/%s_%d" % [role, v[2], v[3]], [])
		for j in track.size():
			var shape := str(track[j][1])
			if shape == "x":
				continue
			var a := float(v[0]) + float(track[j][0]) / k
			var b := float(v[0]) + (float(track[j + 1][0]) / k if j + 1 < track.size() else 0.3)
			b = minf(b, float(v[6]))
			if b > a:
				out.append([a, b, "rhubarb/" + shape])
	return out


func _voice_players() -> Array:
	var out: Array = []
	for sp in _speakers:
		if sp["player"] != null and is_instance_valid(sp["player"]):
			out.append(sp["player"])
	return out


func _fire_voice(v: Array, spd: float) -> void:
	var sp: Dictionary = _speakers[v[1]]
	var p = sp["player"]
	if p == null or not is_instance_valid(p):
		return
	var s := _voice_stream(str(sp["voice"]), str(v[2]), int(v[3]))
	if s == null:
		return
	var jit := float(sp["k"]) * pow(2.0, (_unit(str(v[2]) + "pitch", roundi(float(v[0]) * 100)) - 0.5) * 2.0 * VOICE_JITTER / 12.0)
	var vdb := float(v[4]) + VOICE_DB + volume_db
	p.stream = s
	p.set_meta("jit", jit)
	p.set_meta("vdb", vdb)
	p.set_meta("stepped", _viewer.paused)
	p.volume_db = vdb if spd >= VOICE_MIN_SPEED else -80.0
	p.pitch_scale = spd * jit
	p.stream_paused = false
	p.play()


func _voice_stream(voice: String, utt: String, n: int) -> AudioStream:
	for fam in [family, default_family]:
		var path := _sounds_dir.path_join("voices/baked/%s/%s/%s_%d.ogg" % [fam, voice, utt, n])
		if not _streams.has(path):
			_streams[path] = AudioStreamOggVorbis.load_from_file(path) if FileAccess.file_exists(path) else null
		if _streams[path] != null:
			return _streams[path]
	return null


# ---------------------------------------------------------------- playing

func _process(delta: float) -> void:
	if _label:
		_label_t -= delta
		_label.modulate.a = clampf(_label_t, 0.0, 1.0)
	if ok and _viewer != null and not _speakers.is_empty():
		_attach_speakers()
	if not enabled or still or not ok or _viewer == null or _viewer.frames.is_empty():
		return
	var t: float = _viewer.play_time
	var paused: bool = _viewer.paused
	var spd: float = maxf(_viewer.speed, 0.05)
	var d := t - _prev_t
	if d > 0.0 and d < JUMP:
		while _next < _events.size() and float(_events[_next][0]) <= t:
			if float(_events[_next][0]) > _prev_t:
				_fire(_events[_next], spd)
			_next += 1
		while _vnext < _voices.size() and float(_voices[_vnext][0]) <= t:
			if float(_voices[_vnext][0]) > _prev_t:
				_fire_voice(_voices[_vnext], spd)
			_vnext += 1
	elif d != 0.0:
		_stop_one_shots()
		_seek(t)
		for b in _beds:
			var bp: AudioStreamPlayer = b["player"]
			if bp.stream != null and (bp.playing or bp.stream_paused):
				bp.play(_bed_pos(b))
	# the beds: paused with the replay (and while the clock stands, at its end), at its speed
	for b in _beds:
		var bp: AudioStreamPlayer = b["player"]
		if bp.stream != null:
			bp.pitch_scale = spd
			bp.stream_paused = paused or d == 0.0
	_prev_t = t
	# the one-shots follow the clock's speed; a pause freezes them unless a step just fired them
	for p in _pool + _flat + _voice_players():
		if p.playing:
			p.pitch_scale = spd * float(p.get_meta("jit", 1.0))
			if p.has_meta("vdb"):
				p.volume_db = float(p.get_meta("vdb")) if spd >= VOICE_MIN_SPEED else -80.0
			if paused and not p.get_meta("stepped", false):
				p.stream_paused = true
			elif not paused:
				p.stream_paused = false
				p.set_meta("stepped", false)
	_update_spans(t, paused, spd)
	var tier := _crowd_tier()
	for b in _beds:
		if b["id"] == "crowd.murmur" and b.get("tier", "") != tier:
			_play_bed(b)     # the crowd's grown or shrunk (A), or gone
			if log_plan:
				var c := _viewer.get_node_or_null("Crowd")
				print("sound: crowd tier %s (%d heads)" % [tier if tier != "" else "none", c.head_count() if c else 0])


func _fire(e: Array, spd: float) -> void:
	var id: String = e[1]
	if id.begins_with("crowd.") and not _crowd_on():
		return
	var s := _stream(id, int(e[4]))
	if s == null:
		return
	var db := float(e[3])
	if id in TIERED:
		db += float(TIERS[_crowd_tier()][1])
	var where = e[2]
	var p
	if where == null:
		p = _take(_flat)
	else:
		p = _take(_pool)
		p.global_position = _place(where)
	var jit := pow(2.0, (float(int(e[4]) % 1000) / 1000.0 - 0.5) * 2.0 / 12.0)    # +-1 semitone
	p.stream = s
	p.volume_db = db + volume_db
	p.set_meta("jit", jit)
	p.set_meta("stepped", _viewer.paused)
	p.pitch_scale = spd * jit
	p.stream_paused = false
	p.play()
	_order += 1
	_started[p] = _order


func _place(where) -> Vector3:
	if where is Vector3:
		return where
	if where is Array:
		var b := int(where[0])
		if b >= 0 and b < _bodies.size():
			return _bodies[b].global_transform * (where[1] as Vector3)
	return Vector3.ZERO


## A free player from `pool`, else the one started longest ago.
func _take(pool: Array):
	var best = null
	for p in pool:
		if not p.playing:
			return p
		if best == null or _started.get(p, 0) < _started.get(best, 0):
			best = p
	best.stop()
	return best


func _update_spans(t: float, paused: bool, spd: float) -> void:
	var live := {}
	for s in _spans:
		if s["player"] < 0 or t < s["t0"] or t > s["t1"]:
			continue
		var lv := float(s.get("level", 0.0))
		var at = null
		if s.has("ts"):
			var ts: PackedFloat32Array = s["ts"]
			var i := clampi(ts.bsearch(t) - 1, 0, ts.size() - 1)
			lv = s["lv"][i]
			if s.has("at"):
				at = s["at"][i]
		if at == null and s.has("body"):
			at = _place([s["body"], s["local"]])
		live[s["player"]] = [s, lv, at]
	for i in SPAN_POOL:
		var p: AudioStreamPlayer3D = _span_players[i]
		if not live.has(i):
			if p.playing:
				p.stop()
			_span_cur[i] = -1
			continue
		var s: Dictionary = live[i][0]
		var lv: float = live[i][1]
		if _span_cur[i] != int(s["idx"]):
			_span_cur[i] = int(s["idx"])
			p.stream = _stream(s["id"], int(s["key"]))
			if p.stream == null:
				continue
			p.play(fposmod(float(int(s["key"]) % 997) / 997.0 * p.stream.get_length(), maxf(p.stream.get_length(), 0.01)))
		if live[i][2] != null:
			p.global_position = live[i][2]
		p.volume_db = (linear_to_db(maxf(lv, 0.02)) if lv > 0.0 else -60.0) + volume_db
		p.pitch_scale = spd
		p.stream_paused = paused


func _stop_one_shots() -> void:
	for p in _pool + _flat + _voice_players():
		p.stop()


## Re-arm everything after `t` (a jump, a family change): nothing behind it fires.
func _seek(t: float) -> void:
	_next = 0
	while _next < _events.size() and float(_events[_next][0]) <= t:
		_next += 1
	_vnext = 0
	while _vnext < _voices.size() and float(_voices[_vnext][0]) <= t:
		_vnext += 1


func _stop_all() -> void:
	_stop_one_shots()
	for i in _span_players.size():
		_span_players[i].stop()
		_span_cur[i] = -1


# ---------------------------------------------------------------- keys

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo and event.keycode == KEY_M:
		cycle_family()


## The next family, then off, then the first again.
func cycle_family() -> void:
	if not enabled:
		select(families[0] if not families.is_empty() else default_family)
	else:
		var i := families.find(family)
		select("" if i + 1 >= families.size() else families[i + 1])


## Play family `fam` ("": off); the footer's sound dropdown.
func select(fam: String) -> void:
	enabled = fam != ""
	if enabled:
		family = fam
	_stop_all()
	# carry on from the playhead: nothing behind it fires
	if _viewer and not _viewer.frames.is_empty():
		_prev_t = _viewer.play_time
		_seek(_prev_t)
	for b in _beds:
		_play_bed(b)
	_toast("sound: " + (family if enabled else "off"))
	changed.emit()


func _toast(text: String) -> void:
	if _label == null:
		var layer := CanvasLayer.new()
		layer.layer = 6
		add_child(layer)
		_label = Label.new()
		_label.add_theme_font_size_override("font_size", 22)
		_label.add_theme_color_override("font_color", Color("2b2a33"))
		_label.position = Vector2(24, 90)
		layer.add_child(_label)
	_label.text = text
	_label_t = 1.6
