extends RefCounted
## Reads the roster the Python side keeps in ../data (see sumo/roster.py):
## wrestlers, stables and tags, one JSON file each. Read fresh on every call, so
## a card always shows the latest ranks and records while training runs.

const RANKS := {"Y": "Yokozuna", "O": "Ozeki", "S": "Sekiwake", "K": "Komusubi", "M": "Maegashira"}
const SIDES := {"E": "East", "W": "West"}

# effect -> words for "+12% ..." in a tag tooltip, and the power its bonus is
# raised to (mirrors EFFECTS in sumo/athlete.py)
const EFFECTS := {
	"strength": ["strength in every joint", 1.0],
	"strength_core": ["spine and neck strength", 1.0],
	"strength_arms": ["arm strength", 1.0],
	"strength_legs": ["leg strength", 1.0],
	"muscle_speed": ["muscle speed", 1.0],
	"stamina_capacity": ["stamina pool", 1.0],
	"recovery": ["stamina recovery", 1.0],
	"grip_strength": ["grip strength", 1.0],
	"grip_resist": ["resistance to holds", 1.0],
	"hand_friction": ["hand traction", 1.0],
	"foot_friction": ["foot traction", 1.0],
	"opponent_start_stamina": ["opponent's starting stamina", -1.0],
	"head_toughness": ["head toughness", 1.0],
	"body_toughness": ["body toughness", 1.0],
	"low_centre": ["hip and thigh mass", 1.0],
	"arm_length": ["arm length", 1.0],
	"leg_length": ["leg length", 1.0],
	"suppleness": ["spine and hip range", 1.0],
	"twitch": ["muscle activation speed", 1.0],
	"diesel": ["late-bout strength", 1.0],
	"start_stamina": ["stamina at the tachiai", 1.0],
	"pain_tolerance": ["pain tolerance", 1.0],
	"foot_feel": ["feel through the soles", 1.0],
	"touch_feel": ["sense of touch", 1.0],
	"joint_endurance": ["joint endurance", 1.0],
	"tachiai_strength": ["strength at the tachiai", 1.0],
	"dominant_arm": ["dominant arm strength", 1.0],
	"off_arm": ["off arm strength", 1.0],
}


static func dir() -> String:
	return ProjectSettings.globalize_path("res://").path_join("../data").simplify_path()


## data/<kind>/<id>.json, or {} if it isn't there. A wrestler not on the roster may be a
## prior one (data/wrestlers/prior/<id>.json: a retired wrestler, a stablemaster), found too.
static func load_entry(kind: String, id: String) -> Dictionary:
	if id == "":
		return {}
	var path := dir().path_join(kind).path_join(id + ".json")
	if not FileAccess.file_exists(path) and kind == "wrestlers":
		path = dir().path_join("wrestlers/prior").path_join(id + ".json")
	if not FileAccess.file_exists(path):
		return {}
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	return d if d is Dictionary else {}


## "M7E" -> "Maegashira 7 · East"; "" when unranked.
static func rank_name(label) -> String:
	if not label is String or label.length() < 3:
		return ""
	var group: String = RANKS.get(label[0], label[0])
	var side: String = SIDES.get(label[label.length() - 1], "")
	return "%s %s · %s" % [group, label.substr(1, label.length() - 2), side]


const KACHI_KOSHI := 8    # wins in a basho for a winning record (sumo/honbasho.py)


## Career totals over every basho in the wrestler's history (kachi_koshi: the
## basho with a winning record).
static func record(w: Dictionary) -> Dictionary:
	var r := {"wins": 0, "losses": 0, "draws": 0, "basho": 0, "yusho": 0, "kachi_koshi": 0}
	for h in w.get("history", []):
		r["wins"] += int(h.get("wins", 0))
		r["losses"] += int(h.get("losses", 0))
		r["draws"] += int(h.get("draws", 0))
		r["basho"] += 1
		r["yusho"] += 1 if h.get("yusho", false) else 0
		r["kachi_koshi"] += 1 if int(h.get("wins", 0)) >= KACHI_KOSHI else 0
	return r


# Career stats beyond the record (mirror the career stats in sumo/roster.py)
const STYLE_MIN_WINS := 8
const STYLE_SECOND := 0.6
const STRIKER_SHARE := 0.2
const STRIKER_MIN_BOUTS := 10


## Age in whole years at canon instant `t` (default: the ledger's now()),
## from their "born" date (canon_time.gd): ages are never stored.
static func age(id: String, t = null) -> int:
	var led = load("res://canon_ledger.gd").shared()
	return led.age_at(id, led.now() if t == null else t)


## Stable `stable_id`'s master at instant t (null: today), as their wrestler file (a prior
## wrestler's: shikona, shikona_kanji, height, weight, personality, ...), {} for none. Who it
## was then is the canon's question (canon_ledger.gd stablemaster_at: the stable file's `masters`).
static func stablemaster(stable_id: String, t = null) -> Dictionary:
	var led = load("res://canon_ledger.gd").shared()
	var id: String = led.stablemaster(stable_id) if t == null else led.stablemaster_at(stable_id, t)
	return load_entry("wrestlers", id)


## Every wrestler file, id -> dict.
static func all_wrestlers() -> Dictionary:
	var out := {}
	for f in DirAccess.get_files_at(dir().path_join("wrestlers")):
		if f.ends_with(".json"):
			var w := load_entry("wrestlers", f.get_basename())
			if not w.is_empty():
				out[f.get_basename()] = w
	return out


## data/kimarite.json ({"categories", "styles", "kimarite"}), or {}.
static func kimarite_data() -> Dictionary:
	var path := dir().path_join("kimarite.json")
	if not FileAccess.file_exists(path):
		return {}
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	return d if d is Dictionary else {}


## record() plus the history tallies (sumo/honbasho.py HISTORY_TALLIES): the
## kimarite won and lost by (id -> count) and, over the `tallied` bouts that
## kept them, strikes, smack_dealt, smack_taken, seconds.
static func career(w: Dictionary) -> Dictionary:
	var c := record(w)
	c.merge({"kimarite_won": {}, "kimarite_lost": {}, "tallied": 0, "strikes": 0,
		"smack_dealt": 0.0, "smack_taken": 0.0, "seconds": 0.0})
	for h in w.get("history", []):
		for k in ["kimarite_won", "kimarite_lost"]:
			var into: Dictionary = c[k]
			for kim in h.get(k, {}):
				into[kim] = int(into.get(kim, 0)) + int(h[k][kim])
		if h.has("smack_dealt"):
			c["tallied"] += int(h.get("wins", 0)) + int(h.get("losses", 0)) + int(h.get("draws", 0))
			c["strikes"] += int(h.get("strikes", 0))
			for k in ["smack_dealt", "smack_taken", "seconds"]:
				c[k] += float(h.get(k, 0.0))
	return c


## The `n` kimarite `w` won by most (`lost`: lost to most), [[id, count], ...].
static func top_kimarite(w: Dictionary, n := 3, lost := false) -> Array:
	var k: Dictionary = career(w)["kimarite_lost" if lost else "kimarite_won"]
	var out := []
	for kim in k:
		out.append([kim, int(k[kim])])
	out.sort_custom(func(a, b): return a[1] > b[1] or (a[1] == b[1] and a[0] < b[0]))
	return out.slice(0, n)


## Fighting style ids (kimarite.json "styles"): the most-won style, and a close
## second; [] until STYLE_MIN_WINS technique wins. Pass kimarite_data() if you have it.
static func fighting_style(w: Dictionary, kimarite := {}) -> Array:
	if kimarite.is_empty():
		kimarite = kimarite_data()
	var style_of := {}
	for k in kimarite.get("kimarite", []):
		style_of[k["id"]] = k.get("style", "none")
	var count := {}
	var total := 0
	var won: Dictionary = career(w)["kimarite_won"]
	for kim in won:
		var st: String = style_of.get(kim, "none")
		if st != "none":
			count[st] = int(count.get(st, 0)) + int(won[kim])
			total += int(won[kim])
	if total < STYLE_MIN_WINS:
		return []
	var ranked := count.keys()
	ranked.sort_custom(func(a, b): return count[a] > count[b])
	var out := [ranked[0]]
	if ranked.size() > 1 and count[ranked[1]] >= STYLE_SECOND * count[ranked[0]]:
		out.append(ranked[1])
	return out


## Mean smacking force landed per bout, or -1 with too few tallied bouts.
static func smack_per_bout(w: Dictionary) -> float:
	var c := career(w)
	return c["smack_dealt"] / c["tallied"] if c["tallied"] >= STRIKER_MIN_BOUTS else -1.0


## Ids of the top STRIKER_SHARE (at least one) of the wrestlers rated for smack
## per bout (smack_per_bout), hardest first. Reads all_wrestlers() if not given.
static func strikers(wrestlers := {}) -> Array:
	if wrestlers.is_empty():
		wrestlers = all_wrestlers()
	var rates := {}
	for id in wrestlers:
		var r := smack_per_bout(wrestlers[id])
		if r > 0.0:
			rates[id] = r
	var ids := rates.keys()
	ids.sort_custom(func(a, b): return rates[a] > rates[b])
	return ids.slice(0, maxi(1, roundi(STRIKER_SHARE * ids.size())))

## What a tag's effects do now, e.g. ["+20% grip strength", true]: each one's text
## and whether it helps its owner (every effect is phrased so a positive value
## does). The independent effect (what the tag means) first, then the dependent
## one the Tag Tinkerer tunes (sumo/tinkerer.py), left out while it is 0.
static func effect_texts(tag: Dictionary) -> Array:
	var out := []
	for part in ["independent", "dependent"]:
		var p = tag.get(part)
		if not p is Dictionary or str(p.get("effect", "")) == "":
			continue
		var value := float(p.get("value", 0.0))
		if part == "dependent" and absf(value) < 0.005:
			continue
		var effect := str(p["effect"])
		var e: Array = EFFECTS.get(effect, [effect.replace("_", " "), 1.0])
		var pct := (pow(maxf(1.0 + value, 0.05), e[1]) - 1.0) * 100.0
		out.append(["%+d%% %s" % [roundi(pct), e[0]], value >= 0.0])
	return out


# ---------------------------------------------------------------- for the verbose card

const RANK_BASE := {"Y": 0, "O": 10, "S": 20, "K": 24, "M": 28}


## A rank label as a number, 0 at the top ("Y1E"), for plotting a rank history:
## roughly its place in the banzuke. -1 for no rank.
static func rank_ordinal(label) -> float:
	if not label is String or label.length() < 3 or not RANK_BASE.has(label[0]):
		return -1.0
	return RANK_BASE[label[0]] + (int(label.substr(1, label.length() - 2)) - 1) * 2 + (1 if label.ends_with("W") else 0)


## Every basho result file (data/honbasho/basho_NNN.json, sumo/honbasho.py
## save_result), oldest first.
static func basho_results() -> Array:
	var d := dir().path_join("honbasho")
	var out := []
	if not DirAccess.dir_exists_absolute(d):
		return out
	var files := Array(DirAccess.get_files_at(d)).filter(func(f): return f.begins_with("basho_") and f.ends_with(".json"))
	files.sort()
	for f in files:
		var r = JSON.parse_string(FileAccess.get_file_as_string(d.path_join(f)))
		if r is Dictionary:
			out.append(r)
	return out


## `id`'s bouts against `opp` over every basho result (playoffs included):
## {"wins", "losses", "draws", "last": the latest bout dict + "basho", "day"} ({} if never met).
static func head_to_head(id: String, opp: String) -> Dictionary:
	var h := {"wins": 0, "losses": 0, "draws": 0, "last": {}}
	for r in basho_results():
		var days: Array = r.get("days", [])
		var all := []
		for i in days.size():
			for b in days[i]:
				all.append([b, i + 1])
		for p in r.get("playoff", []):
			for b in p:
				all.append([b, days.size() + 1])
		for e in all:
			var b: Dictionary = e[0]
			if not ((b.get("east") == id and b.get("west") == opp) or (b.get("east") == opp and b.get("west") == id)):
				continue
			if b.get("winner") == null:
				h["draws"] += 1
			elif b["winner"] == id:
				h["wins"] += 1
			else:
				h["losses"] += 1
			h["last"] = b.merged({"basho": r.get("basho", 0), "day": e[1]})
	return h


## Each wrestler's value of `stat` (a Callable on a wrestler dict, returning a
## float, or NAN for "not rated"), and where `id`'s sits: {"value", "share": the
## share of the others it beats, 0..1, "n": how many were rated}; value NAN if
## `id` isn't rated.
static func roster_rank(wrestlers: Dictionary, id: String, stat: Callable) -> Dictionary:
	var vals := {}
	for k in wrestlers:
		var v: float = stat.call(wrestlers[k])
		if not is_nan(v):
			vals[k] = v
	if not vals.has(id):
		return {"value": NAN, "share": 0.0, "n": vals.size()}
	var below := 0
	for k in vals:
		if k != id and vals[k] < vals[id]:
			below += 1
	return {"value": vals[id], "share": float(below) / maxf(1.0, vals.size() - 1), "n": vals.size()}


## "knee_l" -> "Left knee", "lower_back" -> "Lower back".
static func area_name(area: String) -> String:
	var side := ""
	if area.ends_with("_l"):
		side = "Left "
	elif area.ends_with("_r"):
		side = "Right "
	var base := area.trim_suffix("_l").trim_suffix("_r").replace("_", " ")
	return side + base if side != "" else base.left(1).to_upper() + base.substr(1)
