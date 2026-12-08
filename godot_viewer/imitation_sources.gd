extends RefCounted
## Where an imitation row came from (the replay's "train" "imitate" "src", sumo/env.py
## tag_src): a colour and a plain name for each source, shared by the label ghosts
## (reach_ghosts.gd), the footer's imitation band (replay_viewer.gd) and the body card's
## tooltip (body_stamina.gd). A row can have several ("intent+pace", "cue+arm").

const COLOURS := {
	"intent": Color("5b8def"),   # the walk command's intent label
	"pace": Color("e8a33a"),     # rise pace: the feet's height paced from a shikiri start
	"help": Color("6b6c80"),     # an imitated hand-hold, carried out
	"label": Color("8a8fa8"),    # a DAgger label (no more specific name)
	"cue": Color("a882d8"),      # pull's and dodge's cues, self-distilled
	"arm": Color("e0607e"),      # pull's arm label
	"grip": Color("4fb3bf"),     # strike's grip label
	"belt": Color("c78b5a"),     # belt's arm label
	"letgo": Color("5cc49a"),    # dodge's let-go
	"strafe": Color("d8c25a"),   # dodge's strafe: the walk command pinned to the cue's
	"turn": Color("e07b3a"),     # pull's turn label: torso twist + gait turn toward their side
}
const NAMES := {
	"intent": "walk intent", "pace": "rise pace", "help": "hand-hold", "label": "DAgger label",
	"cue": "cue (self-distilled)", "arm": "pull arms", "grip": "strike grip",
	"belt": "belt arms", "letgo": "dodge let-go", "strafe": "dodge strafe", "turn": "pull turn",
}
const OTHER := Color("8a8fa8")


static func colour(src: String) -> Color:
	return COLOURS.get(src, OTHER)


static func name(src: String) -> String:
	return NAMES.get(src, src)


## The source names in a row's "src" ("intent+pace" -> ["intent", "pace"]); [] for none.
static func split(row) -> Array:
	if not row is Dictionary or str(row.get("src", "")) == "":
		return []
	return str(row["src"]).split("+")


## One line for a row: "rise pace · label w 0.5" / "pull arms + pull cue · helped".
static func describe(row) -> String:
	if not row is Dictionary:
		return ""
	var names: Array = []
	for s in split(row):
		names.append(name(s))
	var what := " + ".join(names) if not names.is_empty() else "imitated"
	var k := float(row.get("k", 0.0))
	var w := float(row.get("w", 1.0))
	if k > 0.0:
		return "%s · helped %d%%" % [what, roundi(100.0 * k)]
	return "%s · label w %s" % [what, str(snappedf(w, 0.01))]
