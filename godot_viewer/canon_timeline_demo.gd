extends RefCounted
## A made-up canon for the timeline viewer (`--demo[=SEED]`) while the real one
## has no basho yet: the roster fights `n` basho of coin flips weighted by rank
## (neighbours on the banzuke meet), climbs and falls by net wins, ozeki and
## yokozuna come and go by rough rules, one wrestler retires mid-way and a
## newcomer joins at the foot, and a few joint injuries are laid on. Everything
## stays in memory: a ledger (canon_ledger.gd) built from these results, with the
## real calendar plus the retirement.

const CanonTime = preload("res://canon_time.gd")
const Ledger = preload("res://canon_ledger.gd")
const Roster = preload("res://roster_data.gd")
const BanzukeData = preload("res://banzuke_data.gd")
const Conditions = preload("res://conditions.gd")

const KIMARITE := ["yorikiri", "oshidashi", "hatakikomi", "uwatenage", "tsukiotoshi", "yoritaoshi", "hikiotoshi"]
const AREAS := ["knee_l", "knee_r", "ankle_l", "shoulder_r", "lower_back", "elbow_l"]
const ROOKIE := "demo_rookie"


static func make(seed := 1, n := 12):
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var cal = CanonTime.new(CanonTime.shared(true).data.duplicate(true))
	var roster: Dictionary = Roster.all_wrestlers().duplicate(true)
	var order: Array = BanzukeData.entries().map(func(e): return e["id"])
	var titles := {}
	var retiree: String = order[rng.randi_range(8, order.size() - 8)]
	var rookie_at := n / 2 + 1
	var retire_day: int = cal.day_of(rookie_at - 1, CanonTime.BASHO_DAYS) + 20
	cal.data["events"] = cal.data.get("events", []) + [
		{"date": CanonTime.fmt(retire_day), "what": "retired", "who": [retiree]},
		{"date": CanonTime.fmt(retire_day + 9), "what": "Stable master hands over the heya", "who": []}]
	roster[ROOKIE] = {"id": ROOKIE, "shikona": "Demo Rookie", "stable": roster[retiree]["stable"],
		"born": CanonTime.fmt(retire_day - 365 * 22 - 40), "debut": CanonTime.fmt(retire_day + 5),
		"skin_rgb": [0.95, 0.55, 0.45], "history": []}
	for id in roster:
		roster[id]["history"] = []
	var results := {}
	var losing := {}          # ozeki -> losing basho in a row
	var last_yusho := ""
	for b in range(1, n + 1):
		if b == rookie_at:
			order.erase(retiree)
			order.append(ROOKIE)
		var labels := BanzukeData.rank_labels(order, titles)
		var place := {}
		for i in order.size():
			place[order[i]] = i
		var rec := {}
		for id in order:
			rec[id] = {"wins": 0, "losses": 0}
		var days := []
		for d in CanonTime.BASHO_DAYS:
			var bouts := []
			var off := d % 3
			var i := off
			while i + 1 < order.size():
				var e: String = order[i]
				var w: String = order[i + 1 + (d % 2 if i + 2 < order.size() else 0)]
				if e == w:
					i += 2
					continue
				var p := clampf(0.5 + 0.02 * (place[w] - place[e]), 0.15, 0.85)
				var win := e if rng.randf() < p else w
				var lose := w if win == e else e
				rec[win]["wins"] += 1
				rec[lose]["losses"] += 1
				bouts.append({"east": e, "west": w, "winner": win, "how": "out",
					"kimarite": KIMARITE[rng.randi() % KIMARITE.size()]})
				i += 2 + (d % 2)
			days.append(bouts)
		# fewer than 15 bouts for some: fill their record with byes as wins/losses so totals read right
		for id in order:
			var short: int = CanonTime.BASHO_DAYS - rec[id]["wins"] - rec[id]["losses"]
			for k in short:
				rec[id]["wins" if rng.randf() < 0.5 else "losses"] += 1
		var yusho: String = order[0]
		for id in order:
			if rec[id]["wins"] > rec[yusho]["wins"]:
				yusho = id
		for id in order:
			roster[id]["history"].append({"basho": b, "rank": labels[id], "wins": rec[id]["wins"],
				"losses": rec[id]["losses"], "draws": 0, "yusho": id == yusho})
		results[b] = {"basho": b, "banzuke": labels, "days": days, "playoff": [], "yusho": yusho}
		# titles
		for id in order:
			var g: String = labels[id][0]
			if g == "O":
				if rec[id]["wins"] < 8:
					losing[id] = int(losing.get(id, 0)) + 1
					if losing[id] >= 2:
						titles.erase(id)
						losing.erase(id)
				else:
					losing.erase(id)
					if id == yusho and last_yusho == id:
						titles[id] = "yokozuna"
			elif (g == "S" or g == "K") and rec[id]["wins"] >= 11:
				titles[id] = "ozeki"
		last_yusho = yusho
		var net := func(id): return rec[id]["wins"] - rec[id]["losses"]
		var titled: Array = order.filter(func(id): return titles.has(id))
		titled.sort_custom(func(a, c):
			var ta: int = 0 if titles[a] == "yokozuna" else 1
			var tc: int = 0 if titles[c] == "yokozuna" else 1
			return ta < tc if ta != tc else net.call(a) > net.call(c))
		var rest: Array = order.filter(func(id): return not titles.has(id))
		rest.sort_custom(func(a, c): return place[a] - 1.2 * net.call(a) < place[c] - 1.2 * net.call(c))
		order = titled + rest
	var final := BanzukeData.rank_labels(order, titles)
	for id in roster:
		if final.has(id):
			roster[id]["rank"] = final[id]
		else:
			roster[id].erase("rank")
	var led = Ledger.new(cal, results, roster, Conditions.shared())
	for k in 6:
		var id: String = order[rng.randi() % order.size()]
		var b := rng.randi_range(1, n)
		var t: Vector2 = cal.instant(b, rng.randi_range(1, CanonTime.BASHO_DAYS), 3)
		var x := rng.randf_range(15.0, 40.0)
		var area: String = AREAS[rng.randi() % AREAS.size()]
		if not led.onsets.has(id):
			led.onsets[id] = []
		led.onsets[id].append({"condition": "joint_injury", "group": area, "t": t, "x": x,
			"severity": "severe" if x >= 30.0 else "minor", "end": t.x + x * 7.0, "look": "wrap",
			"bout_t": 0.0, "entry": {}})
	return led
