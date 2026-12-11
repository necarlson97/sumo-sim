extends RefCounted
## Plans a before / after transition of boxes on a page (banzuke_shuffle.gd):
## each box, by id, has a rect before and / or after. Boxes in both stay or
## move; boxes only before exit off the nearest page edge, boxes only after
## enter from theirs. Moving boxes squeeze past each other: every path is a
## curve, the straight line bowed sideways by a quadratic bump, and boxes
## shrink a little mid-flight (more the further they go); each mover's bow
## (side and amount) and start delay are picked to keep boxes from overlapping
## (coordinate descent over a few discrete choices per box, scored by the
## pairwise overlap area summed over sampled times; boxes that stay count
## for less, as they can't get out of the way, and the flying box is drawn
## over them, lifted). Staged as Heer & Robertson (2007) advise: exits, then
## moves, then entries, overlapping a little.
##
## Everything is closed form in the transition's progress T (0..1): plan()
## once, then rect_at(track, T) / progress(track, T) any time.

## [start, end] of each kind's window in T; a box's own move takes the window
## less the largest delay, so every delay still ends in it.
const WINDOWS := {"exit": [0.0, 0.42], "move": [0.12, 0.9], "enter": [0.6, 1.0], "stay": [0.0, 1.0]}
const BOWS := [0.0, 1.0, -1.0, 2.0, -2.0]   # in units of bow_unit(); the lane rule: + first
const DELAYS := [0.0, 0.05, 0.1, 0.15, 0.2, 0.25]
const SAMPLES := 28
const PASSES := 4
const STAY_W := 0.35            # overlap with a box that stays counts this much
const BOW_COST := 0.015         # per unit of bow, in box-areas x samples
const DELAY_COST := 0.04        # per unit of delay
const OUT_W := 2.0              # a mover's area off the page counts this much (exits and entries' don't)
const DIP_MAX := 0.35           # the most a box shrinks mid-flight ...
const DIP_REACH := 0.5          # ... at this share of the page's diagonal or further
const DIP_MIN := 0.08           # ... and the least, for any move at all


## before, after: id -> Rect2. page: the visible page. Returns id -> track:
## {kind, from, to, bow (px), delay, start, dur, dip, normal (unit Vector2)}.
static func plan(before: Dictionary, after: Dictionary, page: Rect2) -> Dictionary:
	var tracks := {}
	var ids: Array = before.keys()
	for id in after:
		if not before.has(id):
			ids.append(id)
	for id in ids:
		var tr := {}
		if before.has(id) and after.has(id):
			tr["from"] = before[id]
			tr["to"] = after[id]
			tr["kind"] = "stay" if _same(before[id], after[id]) else "move"
		elif before.has(id):
			tr["from"] = before[id]
			tr["to"] = _off_page(before[id], page)
			tr["kind"] = "exit"
		else:
			tr["from"] = _off_page(after[id], page)
			tr["to"] = after[id]
			tr["kind"] = "enter"
		var d: Vector2 = tr["to"].get_center() - tr["from"].get_center()
		var dist := d.length()
		tr["normal"] = Vector2(-d.y, d.x) / dist if dist > 1e-3 else Vector2.ZERO
		tr["unit"] = bow_unit(tr["from"], tr["to"])
		tr["dip"] = 0.0 if tr["kind"] == "stay" else lerpf(DIP_MIN, DIP_MAX, clampf(dist / (page.size.length() * DIP_REACH), 0.0, 1.0))
		_choose(tr, 0, 0)
		tracks[id] = tr
	tracks["__page__"] = page
	_optimise(tracks)
	tracks.erase("__page__")
	return tracks


## How far one unit of bow pushes a path sideways: half a box's width, and a
## little more for long paths.
static func bow_unit(a: Rect2, b: Rect2) -> float:
	var w := (a.size.x + b.size.x) * 0.25
	return w + 0.1 * a.get_center().distance_to(b.get_center())


## The track's own progress at T: 0 before its start, 1 after its end, eased.
static func progress(tr: Dictionary, T: float) -> float:
	if tr["kind"] == "stay":
		return 1.0 if T >= 0.5 else 0.0
	var u := clampf((T - float(tr["start"])) / float(tr["dur"]), 0.0, 1.0)
	return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


## The box at T.
static func rect_at(tr: Dictionary, T: float) -> Rect2:
	return _rect_s(tr, progress(tr, T))


## The box at its own progress s (0..1): the bowed curve, size lerped and dipped.
static func _rect_s(tr: Dictionary, s: float) -> Rect2:
	var a: Rect2 = tr["from"]
	var b: Rect2 = tr["to"]
	var bump := 4.0 * s * (1.0 - s)
	var c: Vector2 = a.get_center().lerp(b.get_center(), s) + tr["normal"] * float(tr["bow"]) * bump
	var size: Vector2 = a.size.lerp(b.size, s) * (1.0 - float(tr["dip"]) * bump)
	return Rect2(c - size / 2.0, size)


static func _choose(tr: Dictionary, bow_i: int, delay_i: int) -> void:
	var w: Array = WINDOWS[tr["kind"]]
	tr["bow_i"] = bow_i
	tr["delay_i"] = delay_i
	tr["bow"] = BOWS[bow_i] * float(tr["unit"])
	tr["delay"] = DELAYS[delay_i]
	tr["start"] = float(w[0]) + DELAYS[delay_i]
	tr["dur"] = float(w[1]) - float(w[0]) - DELAYS[-1]


static func _same(a: Rect2, b: Rect2) -> bool:
	return a.position.distance_to(b.position) < 0.5 and a.size.distance_to(b.size) < 0.5


## `r` moved just past the nearest of the page's left, right and bottom edges.
static func _off_page(r: Rect2, page: Rect2) -> Rect2:
	var c := r.get_center()
	var gap := 0.02 * page.size.x
	var left := c.x - page.position.x
	var right := page.end.x - c.x
	var bottom := page.end.y - c.y
	var m := minf(left, minf(right, bottom))
	if m == left:
		return Rect2(Vector2(page.position.x - r.size.x - gap, r.position.y), r.size)
	if m == right:
		return Rect2(Vector2(page.end.x + gap, r.position.y), r.size)
	return Rect2(Vector2(r.position.x, page.end.y + gap), r.size)


static func _times() -> Array:
	var out := []
	for k in SAMPLES:
		out.append((k + 0.5) / SAMPLES)
	return out


static func _samples(tr: Dictionary, times: Array) -> Array:
	var out := []
	for T in times:
		out.append(rect_at(tr, T))
	return out


static func _bounds(rs: Array) -> Rect2:
	var b: Rect2 = rs[0]
	for r in rs:
		b = b.merge(r)
	return b


## Coordinate descent: each mover (longest first) takes the bow and delay that
## overlap the others least, given everyone else's current choice; repeated.
static func _optimise(tracks: Dictionary) -> void:
	var times := _times()
	var ids: Array = tracks.keys().filter(func(id): return id != "__page__")
	var movers := ids.filter(func(id): return tracks[id]["kind"] != "stay")
	movers.sort_custom(func(x, y):
		var lx: float = tracks[x]["from"].get_center().distance_to(tracks[x]["to"].get_center())
		var ly: float = tracks[y]["from"].get_center().distance_to(tracks[y]["to"].get_center())
		return lx > ly)
	var area := 0.0
	for id in ids:
		area += tracks[id]["to"].get_area() if tracks[id]["kind"] != "exit" else tracks[id]["from"].get_area()
	area /= maxf(ids.size(), 1)
	var rects := {}
	var bounds := {}
	for id in ids:
		rects[id] = _samples(tracks[id], times)
		bounds[id] = _bounds(rects[id])
	var page_r: Rect2 = tracks.get("__page__", Rect2())
	for pass_i in PASSES:
		var changed := false
		for id in movers:
			var tr: Dictionary = tracks[id]
			var best := [INF, tr["bow_i"], tr["delay_i"]]
			for bi in BOWS.size():
				for di in DELAYS.size():
					_choose(tr, bi, di)
					var rs := _samples(tr, times)
					var bb := _bounds(rs)
					var cost: float = absf(BOWS[bi]) * BOW_COST * SAMPLES + DELAYS[di] * DELAY_COST * SAMPLES
					if tr["kind"] == "move":
						for r in rs:
							cost += OUT_W * (r.get_area() - r.intersection(page_r).get_area()) / area
					for other in ids:
						if other == id or not bb.intersects(bounds[other]):
							continue
						var w: float = STAY_W if tracks[other]["kind"] == "stay" else 1.0
						var ors: Array = rects[other]
						for k in SAMPLES:
							var r: Rect2 = rs[k]
							var o: Rect2 = ors[k]
							if r.intersects(o):
								cost += w * r.intersection(o).get_area() / area
					if cost < best[0] - 1e-6:
						best = [cost, bi, di]
			if best[1] != tr["bow_i"] or best[2] != tr["delay_i"]:
				changed = true
			_choose(tr, best[1], best[2])
			rects[id] = _samples(tr, times)
			bounds[id] = _bounds(rects[id])
		if not changed:
			break


## The summed overlap of all pairs (in box-areas x samples), for reports.
static func overlap(tracks: Dictionary) -> float:
	var times := _times()
	var ids: Array = tracks.keys()
	var rects := {}
	var area := 0.0
	for id in ids:
		rects[id] = _samples(tracks[id], times)
		area += tracks[id]["to"].get_area()
	area /= maxf(ids.size(), 1)
	var total := 0.0
	for i in ids.size():
		for j in range(i + 1, ids.size()):
			if tracks[ids[i]]["kind"] == "stay" and tracks[ids[j]]["kind"] == "stay":
				continue
			for k in SAMPLES:
				var r: Rect2 = rects[ids[i]][k]
				if r.intersects(rects[ids[j]][k]):
					total += r.intersection(rects[ids[j]][k]).get_area() / area
	return total
