extends RefCounted
## Stills from a replay for diagnosis (replay_viewer.gd `--shot`): named moments
## worked out from the replay, `--at` specs that use them, and camera views
## placed from where the wrestlers are at each moment.
##
## Moments (events()), each the first time it happens, in s:
##   start, end             the first / last frame
##   result                 the result's t (when the episode was decided)
##   contact                the wrestlers' capsules first come within CONTACT_GAP
##   grip, a_grip, b_grip   a hand first holds the other wrestler (either / A's / B's)
##   a_tilt, b_tilt         pelvis-to-head line first leans past TILT_DEG from upright
##                          (after the first TILT_SKIP s, so a shikiri crouch isn't it)
##   a_fall, b_fall         pelvis first drops below FALL_SHARE of its highest in the first second
##   a_down, b_down         first touch of the clay by anything but a sole
##   a_out, b_out           first foot down outside the ring
##   win                    the bout-ending touch (event_icons.gd win_touch)
##   plan, plan_lift        recover's planned catch footstep (footstep_plan.gd) first made / its foot
##                          first up
##   plan_land, plan_drop   a plan first closed by a landing (paid or not) / dropped
## B is often a prop (the drill dummy); it still has all of these.
##
## `--at` items (comma separated): a number of seconds, a moment with an
## optional offset (`contact+0.3`, `end-0.5`), or a range of N evenly spaced
## stills, ends included (`a_tilt..end:4`, N defaults to 3).
##
## Views (view_camera()), all aimed between the pelvises, A on the left of the
## screen where it makes sense: side, far_side (A on the right), above
## (straight down), three_quarter (high, off A's side), a (over A's
## shoulder at B), b (over B's shoulder at A).

const ReplayGeoms = preload("res://replay_geoms.gd")
const CONTACT_GAP := 0.01     # m between capsule surfaces
const TILT_DEG := 30.0
const TILT_SKIP := 0.3        # s
const FALL_SHARE := 0.6
const VIEWS := ["side", "far_side", "above", "three_quarter", "a", "b"]


## {name: t} for every moment that happens in `data` (win from `win_touch`).
static func events(data: Dictionary, win_touch: Dictionary) -> Dictionary:
	var frames: Array = data["frames"]
	var dt := float(data["dt"])
	var out := {"start": 0.0, "end": (frames.size() - 1) * dt}
	var result = data.get("result")
	if result is Dictionary and result.has("t"):
		out["result"] = float(result["t"])
	if not win_touch.is_empty():
		out["win"] = float(win_touch["t"])
	var sp = data.get("footstep_plan", data.get("step_plan"))   # ("step_plan" in replays before 2026-11-22)
	if sp is Dictionary:
		var rows: Array = sp["rows"]
		for i in rows.size():
			var r = rows[i]
			if r != null:
				_first(out, "plan", i * dt)
				var st := int(r[3])
				if st >= 1 and st <= 3:
					_first(out, "plan_lift", i * dt)
				if st == 2 or st == 3:
					_first(out, "plan_land", i * dt)
				elif st == 4:
					_first(out, "plan_drop", i * dt)
	var names: Array = data["bodies"]
	var index := {}
	for i in names.size():
		index[str(names[i])] = i
	var ws := ReplayGeoms.wrestlers(data)
	# contact: any capsule pair of the first two wrestlers touching
	if ws.size() >= 2:
		for i in frames.size():
			var ca := ReplayGeoms.world(ws[0]["geoms"], frames, [i, i, 0.0])
			var cb := ReplayGeoms.world(ws[1]["geoms"], frames, [i, i, 0.0])
			if _touching(ca, cb):
				out["contact"] = i * dt
				break
	var stride: int = data.get("grip_fields", ["body"]).size()
	for ev in data.get("events", []):
		var pre := str(ev.get("prefix", ""))
		var who := pre.trim_suffix("_")
		# grips: per frame, `stride` fields per hand, body -1 when not holding
		var grips: Array = ev.get("grips", [])
		for i in grips.size():
			var row: Array = grips[i]
			var held := false
			for h in range(0, row.size(), stride):
				if int(row[h]) >= 0:
					held = true
			if held:
				_first(out, who + "_grip", i * dt)
				_first(out, "grip", i * dt)
				break
		for tc in ev.get("touches", []):
			_first(out, who + ("_out" if str(tc.get("kind", "")) == "out" else "_down"), float(tc["t"]))
		# tilt and fall from the pelvis and head bodies
		if index.has(pre + "pelvis") and index.has(pre + "head"):
			var kp: int = index[pre + "pelvis"]
			var kh: int = index[pre + "head"]
			var top := 0.0
			for i in frames.size():
				var p := _pos(frames[i], kp)
				if i * dt <= 1.0:
					top = maxf(top, p.y)
				elif p.y < FALL_SHARE * top:
					_first(out, who + "_fall", i * dt)
				if i * dt >= TILT_SKIP:
					var up := _pos(frames[i], kh) - p
					if up.length() > 0.01 and rad_to_deg(up.angle_to(Vector3.UP)) > TILT_DEG:
						_first(out, who + "_tilt", i * dt)
	return out


static func _first(out: Dictionary, key: String, t: float) -> void:
	if not out.has(key) or t < float(out[key]):
		out[key] = t


static func _pos(f: Dictionary, k: int) -> Vector3:
	var p: Array = f["p"][k]
	return Vector3(p[0], p[1], p[2])


static func _touching(ca: Array, cb: Array) -> bool:
	for a in ca:
		for b in cb:
			var pts := Geometry3D.get_closest_points_between_segments(a[0], a[1], b[0], b[1])
			if pts[0].distance_to(pts[1]) - float(a[2]) - float(b[2]) < CONTACT_GAP:
				return true
	return false


## The stills `spec` asks for: [[label, t]], or [[error message, -1]] for
## items naming a moment that doesn't happen (or can't be read).
static func times(spec: String, ev: Dictionary) -> Array:
	var out: Array = []
	for item in spec.split(",", false):
		item = item.strip_edges()
		if item.contains(".."):
			var n := 3
			var body := item
			if item.contains(":"):
				n = maxi(int(item.get_slice(":", 1)), 1)
				body = item.get_slice(":", 0)
			var a = _time(body.get_slice("..", 0), ev)
			var b = _time(body.get_slice("..", 1), ev)
			if a == null or b == null:
				out.append(["no %s" % item, -1.0])
				continue
			for k in n:
				var t: float = float(a) if n == 1 else lerpf(float(a), float(b), float(k) / (n - 1))
				# inner stills read as the range's start plus their offset: "a_tilt+0.25"
				var label: String = body.get_slice("..", 0) if k == 0 else (
					body.get_slice("..", 1) if k == n - 1 else "%s+%.2f" % [body.get_slice("..", 0), t - float(a)])
				out.append([label, t])
		else:
			var t = _time(item, ev)
			out.append([item, t] if t != null else ["no %s" % item, -1.0])
	return out


## "1.2", "contact", "contact+0.3", "end-0.5" -> seconds within the replay, or null; up to
## END_HOLD past its end ("end+1": the last frame with the verdict's icons popped in).
const END_HOLD := 1.5     # s, replay_viewer.gd END_HOLD


static func _time(s: String, ev: Dictionary):
	s = s.strip_edges()
	if s.is_valid_float():
		return clampf(float(s), 0.0, ev["end"] + END_HOLD)
	var name := s
	var off := 0.0
	for sign in ["+", "-"]:
		var at := s.rfind(sign)
		if at > 0 and s.substr(at + 1).is_valid_float():
			name = s.substr(0, at)
			off = float(s.substr(at + 1)) * (1.0 if sign == "+" else -1.0)
			break
	if not ev.has(name):
		return null
	return clampf(float(ev[name]) + off, 0.0, ev["end"] + END_HOLD)


## Camera for `view` with wrestlers' pelvises at `pa` (A) and `pb` (B, or null
## alone; `fwd` is then the lone one's facing): {target, yaw, pitch, dist}.
## `dist` < 0 picks a distance that fits both.
static func view_camera(view: String, pa: Vector3, pb, fwd: Vector3, dist: float) -> Dictionary:
	var mid: Vector3 = pa if pb == null else (pa + (pb as Vector3)) * 0.5
	var u: Vector3 = fwd if pb == null else (pb as Vector3) - pa
	u.y = 0.0
	var sep := u.length() if pb != null else 0.0
	u = u.normalized() if u.length() > 1e-4 else Vector3(1, 0, 0)
	# the camera's offset o from the target puts A on the left when o = (-u.z, 0, u.x)
	var o := Vector3(-u.z, 0.0, u.x)
	var cam := {"target": Vector3(mid.x, 0.75, mid.z), "pitch": -0.12, "dist": maxf(3.4, sep * 0.9 + 2.6)}
	match view:
		"far_side":
			o = -o
		"above":
			cam["pitch"] = -1.5
			cam["dist"] = maxf(4.0, sep + 3.0)
		"three_quarter":
			o = (o - u).normalized()
			cam["pitch"] = -0.5
		"a":
			o = -u
			cam["pitch"] = -0.3
			cam["dist"] = sep * 0.5 + 2.6
		"b":
			o = u
			cam["pitch"] = -0.3
			cam["dist"] = sep * 0.5 + 2.6
	cam["yaw"] = atan2(o.x, o.z)
	if dist > 0.0:
		cam["dist"] = dist
	return cam
