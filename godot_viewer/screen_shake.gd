extends RefCounted
## A subtle camera shake on the replay's ground thuds (events "thuds"), each one's
## size proportional to its smacking force (a foot's at FOOT_SHARE, so footsteps
## barely stir it). Closed form in the replay clock like the dust and skin:
## slowmo, pause and scrubbing just work. It shifts the view (Camera3D h_offset /
## v_offset), never the camera's aim, so follow, collisions and the portraits'
## nudge don't see it. `--shake=K` scales it (0 off); off for --shot stills unless
## --shake is given.

const FOOT_SHARE := 0.35        # of a foot's thud that counts
const MIN_SMACK := 1500.0       # N (after FOOT_SHARE): lighter thuds don't shake
const FULL_SMACK := 15000.0     # N: amount 1 (amount = smack / FULL_SMACK)
const MAX_AMOUNT := 1.5         # amounts capped here (the hardest falls reach ~27 kN)
const SCREEN := 0.005           # of the view's height at the target the view moves at amount 1
const DECAY := 0.11             # s: the shake's e-folding time
const LIFE := 0.6               # s after a thud it is dropped
const HZ := Vector2(17.0, 13.0) # horizontal, vertical wobble rate
const SIDEWAYS := 0.45          # horizontal share (a thud is mostly a jolt up and down)

var scale := 1.0
var _thuds: Array = []          # [t, amount, sideways sign], by t


func _init() -> void:
	var args := OS.get_cmdline_user_args()
	var given := false
	var still := false
	for a in args:
		if a.begins_with("--shake="):
			scale = float(a.substr(8))
			given = true
		elif a.begins_with("--shot="):
			still = true
	if still and not given:
		scale = 0.0


## The replay's thuds (dicts with "t", "smack", "part").
func plan(thuds: Array) -> void:
	_thuds.clear()
	var i := 0
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		if smack >= MIN_SMACK:
			var side := 1.0 if hash(i * 7919 + int(float(th["t"]) * 1000.0)) & 1 else -1.0
			_thuds.append([float(th["t"]), minf(smack / FULL_SMACK, MAX_AMOUNT), side])
		i += 1
	_thuds.sort_custom(func(a, b): return a[0] < b[0])


## The view's shift at replay time `t`, as a share of the view's height.
func offset(t: float) -> Vector2:
	var o := Vector2.ZERO
	if scale == 0.0:
		return o
	for th in _thuds:
		var dt: float = t - th[0]
		if dt < 0.0:
			break
		if dt > LIFE:
			continue
		var k: float = th[1] * exp(-dt / DECAY)
		# from rest: the view drops first (a jolt down), swaying a little to a random side
		o.x += SIDEWAYS * k * th[2] * sin(TAU * HZ.x * dt)
		o.y -= k * sin(TAU * HZ.y * dt)
	return o * SCREEN * scale


## Sets `cam`'s h / v offset for replay time `t`, `dist` from what it looks at.
func apply(cam: Camera3D, t: float, dist: float) -> void:
	var o := offset(t)
	var view_h := 2.0 * dist * tan(deg_to_rad(cam.fov) * 0.5)
	cam.h_offset = o.x * view_h
	cam.v_offset = o.y * view_h
