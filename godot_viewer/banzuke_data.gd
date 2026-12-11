extends RefCounted
## The banzuke as every banzuke scene (text_banzuke.gd, picture_banzuke.gd,
## the dohyo-iri, tegata seals) reads it: every wrestler's rank, side and the
## kanji written for them.
##
## The one source is each wrestler file's "rank" label (e.g. "M7E"), written by
## sumo/honbasho.py (write_ranks; a new roster is ranked alphabetically until
## its first basho). A wrestler without one goes at the foot, by id, as
## honbasho.banzuke_from_roster puts them. `demo_titles` [yokozuna, ozeki]
## re-labels the top of that order with titles, to preview the whole ladder of
## ranks (the scenes' --titles=Y,O); it changes nothing on disk.
##
## An entry: {id, shikona, kanji, stable (kanji), stable_name, stable_id, label ("M7E"), group ("maegashira"),
## tier (0 yokozuna .. 4 maegashira), num (7), side ("east"), place (0 = top
## of the whole banzuke)}.

const GROUPS := ["yokozuna", "ozeki", "sekiwake", "komusubi", "maegashira"]
const GROUP_KANJI := {"yokozuna": "横綱", "ozeki": "大関", "sekiwake": "関脇", "komusubi": "小結", "maegashira": "前頭"}
const SIDE_KANJI := {"east": "東", "west": "西"}
const DIGITS := ["〇", "一", "二", "三", "四", "五", "六", "七", "八", "九"]


## The last basho fought (the highest in any wrestler's history), 0 before any.
static func last_basho() -> int:
	var n := 0
	var roster := load_roster()
	for id in roster:
		for h in roster[id].get("history", []):
			n = maxi(n, int(h.get("basho", 0)))
	return n


static func data_dir() -> String:
	return ProjectSettings.globalize_path("res://").path_join("../data").simplify_path()


static func _json(path: String):
	if not FileAccess.file_exists(path):
		return null
	return JSON.parse_string(FileAccess.get_file_as_string(path))


static func load_roster() -> Dictionary:
	var out := {}
	var dir := data_dir().path_join("wrestlers")
	for f in DirAccess.get_files_at(dir):
		if f.ends_with(".json"):
			var w = _json(dir.path_join(f))
			if w is Dictionary:
				out[w["id"]] = w
	return out


## Every wrestler, top of the banzuke first. `only`: ids to keep (e.g. those
## with a body in museum_bodies.json); empty keeps all.
static func entries(demo_titles := [0, 0], only := []) -> Array:
	var roster := load_roster()
	var ranked := []
	var unranked := []
	for id in roster:
		var r = roster[id].get("rank")
		if r is String and r.length() >= 3:
			ranked.append(id)
		else:
			unranked.append(id)
	ranked.sort_custom(func(x, y):
		var kx := sort_key(roster[x]["rank"])
		var ky := sort_key(roster[y]["rank"])
		return kx < ky if kx != ky else str(x) < str(y))
	unranked.sort()
	var order: Array = ranked + unranked
	var titles := {}
	if int(demo_titles[0]) + int(demo_titles[1]) > 0:
		for i in mini(int(demo_titles[0]) + int(demo_titles[1]), order.size()):
			titles[order[i]] = "yokozuna" if i < int(demo_titles[0]) else "ozeki"
	else:
		for id in ranked:
			var t: String = {"Y": "yokozuna", "O": "ozeki"}.get(str(roster[id]["rank"])[0], "")
			if t != "":
				titles[id] = t
	return entries_from_order(order, titles, roster, only)


## The banzuke `order` (ids, top first) describes, with `titles` (id ->
## "yokozuna" / "ozeki") at its head, as entries (see entries()). For
## transitions: a past basho's order, or a made-up one.
static func entries_from_order(order: Array, titles := {}, roster := {}, only := []) -> Array:
	if roster.is_empty():
		roster = load_roster()
	var kanji = _json(data_dir().path_join("kanji.json"))
	var stable_kanji: Dictionary = kanji.get("stables", {}) if kanji is Dictionary else {}
	var labels := rank_labels(order, titles)
	var out := []
	for id in labels:
		if not roster.has(id) or (not only.is_empty() and not only.has(id)):
			continue
		var w: Dictionary = roster[id]
		var label: String = labels[id]
		var tier := "YOSKM".find(label[0])
		out.append({
			"id": id, "shikona": w.get("shikona", id), "kanji": str(w.get("shikona_kanji", "")),
			"stable": str(stable_kanji.get(w.get("stable", ""), "")),
			"stable_name": str(_stable_name(w.get("stable", ""))),
			"stable_id": str(w.get("stable", "")),
			"label": label, "group": GROUPS[maxi(tier, 0)], "tier": maxi(tier, 0),
			"num": int(label.substr(1, label.length() - 2)),
			"side": "west" if label.ends_with("W") else "east",
		})
	out.sort_custom(func(a, c): return sort_key(a["label"]) < sort_key(c["label"]))
	for i in out.size():
		out[i]["place"] = i
	return out


## The banzuke basho `n` was fought on, from the wrestlers' histories (each
## entry's "rank" is the one held then): [order (ids, top first), titles].
## Empty order if no history has basho `n`.
static func order_at(n: int) -> Array:
	var roster := load_roster()
	var held := {}
	for id in roster:
		for h in roster[id].get("history", []):
			if int(h.get("basho", 0)) == n and str(h.get("rank", "")).length() >= 3:
				held[id] = str(h["rank"])
	var order: Array = held.keys()
	order.sort_custom(func(x, y):
		var kx := sort_key(held[x])
		var ky := sort_key(held[y])
		return kx < ky if kx != ky else str(x) < str(y))
	var titles := {}
	for id in order:
		var t: String = {"Y": "yokozuna", "O": "ozeki"}.get(held[id][0], "")
		if t != "":
			titles[id] = t
	return [order, titles]


## As honbasho.rank_labels: id -> "Y1E", "S1W", "M7E", ...
## (For files written by honbasho these are the files' own labels back.)
static func rank_labels(order: Array, titles: Dictionary) -> Dictionary:
	var count := {}
	var n_s := 0
	var n_k := 0
	var out := {}
	for id in order:
		var g: String = titles.get(id, "")
		if g == "":
			if n_s < 2:
				g = "sekiwake"
				n_s += 1
			elif n_k < 2:
				g = "komusubi"
				n_k += 1
			else:
				g = "maegashira"
		var j: int = count.get(g, 0)
		count[g] = j + 1
		out[id] = "%s%d%s" % [g[0].to_upper(), j / 2 + 1, "EW"[j % 2]]
	return out


static func _stable_name(id) -> String:
	var st = _json(data_dir().path_join("stables").path_join(str(id) + ".json"))
	return str(st.get("name", id)) if st is Dictionary else str(id)


## Smaller is higher: Y1E < Y1W < O1E < ... < M17W.
static func sort_key(label: String) -> int:
	return "YOSKM".find(label[0]) * 10000 + int(label.substr(1, label.length() - 2)) * 2 + (1 if label.ends_with("W") else 0)


## "east" / "west" -> that side's entries, top first.
static func sides(all: Array) -> Dictionary:
	var out := {"east": [], "west": []}
	for e in all:
		out[e["side"]].append(e)
	return out


## 1 -> 一, 12 -> 十二, 20 -> 二十.
static func kanji_number(n: int) -> String:
	if n < 10:
		return DIGITS[n]
	var tens := n / 10
	return ("" if tens == 1 else DIGITS[tens]) + "十" + ("" if n % 10 == 0 else DIGITS[n % 10])


## The rank as written: 横綱, 大関, ..., 前頭五 (with the number for maegashira).
static func rank_kanji(e: Dictionary, with_number := true) -> String:
	var s: String = GROUP_KANJI[e["group"]]
	if e["group"] == "maegashira" and with_number:
		s += kanji_number(int(e["num"]))
	return s


## The first `n` gyoji (data/gyoji.json, most senior first): each a dictionary
## with "name" (English, "Kimura Lantern-nosuke"), "kanji", "rank" (tate,
## sanyaku, makuuchi) and the colours "skin", "robe", "gunbai" (hex).
static func gyoji(n := 4) -> Array:
	var d = _json(data_dir().path_join("gyoji.json"))
	if not d is Dictionary:
		return []
	return (d.get("gyoji", []) as Array).slice(0, n)


## How strongly a rank is lettered in the English banzukes: 1 yokozuna, down
## to 0 for the last maegashira.
static func strength(e: Dictionary) -> float:
	match e["group"]:
		"yokozuna":
			return 1.0
		"ozeki":
			return 0.86
		"sekiwake":
			return 0.74
		"komusubi":
			return 0.65
	return clampf(0.52 - 0.031 * (int(e["num"]) - 1), 0.0, 1.0)


## Every stable (data/stables), sorted by id.
static func load_stables() -> Array:
	var out := []
	var dir := data_dir().path_join("stables")
	for f in DirAccess.get_files_at(dir):
		if f.ends_with(".json"):
			var st = _json(dir.path_join(f))
			if st is Dictionary:
				out.append(st)
	out.sort_custom(func(a, b): return str(a["id"]) < str(b["id"]))
	return out


## The stable whose arena hosts basho `n` (1 = the first): they take turns,
## in order of id, like the real calendar's fixed round of venues. ({} if none.)
static func host(stables: Array, n: int) -> Dictionary:
	if stables.is_empty():
		return {}
	return stables[posmod(n - 1, stables.size())]
