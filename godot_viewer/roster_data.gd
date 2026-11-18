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


## data/<kind>/<id>.json, or {} if it isn't there.
static func load_entry(kind: String, id: String) -> Dictionary:
	if id == "":
		return {}
	var path := dir().path_join(kind).path_join(id + ".json")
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


## Career totals over every basho in the wrestler's history.
static func record(w: Dictionary) -> Dictionary:
	var r := {"wins": 0, "losses": 0, "draws": 0, "basho": 0, "yusho": 0}
	for h in w.get("history", []):
		r["wins"] += int(h.get("wins", 0))
		r["losses"] += int(h.get("losses", 0))
		r["draws"] += int(h.get("draws", 0))
		r["basho"] += 1
		r["yusho"] += 1 if h.get("yusho", false) else 0
	return r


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
