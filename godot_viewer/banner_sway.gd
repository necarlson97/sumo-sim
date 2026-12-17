extends RefCounted
## A hanging banner's sway (the kenshō parade's scrolls and sponsor cloths):
## the cloth as two point masses down its middle line (the middle, and the
## bottom bar with the lower half of the cloth) on inextensible halves from the
## crossbar, a bending spring keeping the middle near the chord, gravity, air
## drag (strong across the cloth, weak along it) in a light gusting breeze, the
## pole behind the cloth as a stop, and the bottom bar's twist about the hang
## (a bifilar pendulum, sqrt(g / L)) driven by the crossbar's yaw and the gusts.
##
## The crossbar is carried rigidly (`pivot(t)`: the cloth's top centre, x along
## the bar, z out of the face); it is stepped at DT from t = 0 (after SETTLE s
## held still at the start) to the end, and recorded, so any moment is a lookup
## (scrubbing, stills, a show's clock): `at(t)` -> [u1, u2, twist], the upper and
## lower halves' directions in the crossbar's frame and the bottom bar's twist
## (rad). unfurl.gdshader's `sway_*` (UnfurlPaper.set_sway) bends the page along
## them.

const G := 9.81
const DT := 1.0 / 120.0
const SETTLE := 3.0          # s held at the start pose before recording
const ITER := 4              # constraint passes a step
const SIGMA := 0.25          # kg/m²: the cloth (or paper)
const ROD := 0.15            # kg: the bottom bar
const RHO_CD := 0.5 * 1.2 * 1.2    # ½ ρ C_d across the cloth
const C_ALONG := 0.7         # 1/s: drag along the cloth (edge on), linear
const DAMP := 0.004          # share of velocity lost a step (the cloth's own losses)
const BEND := 0.06           # share of the middle's bend taken out a step (cloth stiffness)
const GUST := 0.35           # m/s: the breeze's swing
const TWIST_K := 1.0         # the twist's stiffness, times sqrt(g / L)
const TWIST_ZETA := 0.12     # its damping ratio
const TWIST_GUST := 0.3      # rad/s²: the gusts' twisting

var length := 1.45           # m, top to bottom bar
var u1 := PackedVector3Array()
var u2 := PackedVector3Array()
var tw := PackedFloat32Array()


## Steps a banner `length` m tall, `width` wide, its top at `pivot(t)` (a
## Transform3D), from 0 to `t_end`, the pole `clear` m behind the cloth's plane;
## `phase` seeds its breeze.
static func simulate(pivot: Callable, t_end: float, length_m: float, width: float, clear: float, phase: float):
	var s = load("res://banner_sway.gd").new()
	s.length = length_m
	s._run(pivot, t_end, width, clear, phase)
	return s


## [u1, u2, twist] at `t` (between recorded steps, linear).
func at(t: float) -> Array:
	if tw.is_empty():
		return [Vector3.DOWN, Vector3.DOWN, 0.0]
	var x := clampf(t / DT, 0.0, float(tw.size() - 1))
	var i := mini(int(x), tw.size() - 2) if tw.size() > 1 else 0
	var f := x - i
	var j := mini(i + 1, tw.size() - 1)
	return [u1[i].lerp(u1[j], f).normalized(), u2[i].lerp(u2[j], f).normalized(), lerpf(tw[i], tw[j], f)]


func _wind(t: float, ph: float) -> Vector3:
	return GUST * Vector3(
		0.55 * sin(0.83 * t + ph) + 0.30 * sin(2.11 * t + 1.7 * ph) + 0.15 * sin(3.7 * t + 0.3 * ph),
		0.0,
		0.55 * sin(0.61 * t + 2.3 * ph) + 0.30 * sin(1.73 * t + 0.9 * ph) + 0.15 * sin(4.1 * t + 2.9 * ph))


func _run(pivot: Callable, t_end: float, width: float, clear: float, ph: float) -> void:
	var half := length * 0.5
	var area := width * half
	var m_mid := SIGMA * area
	var m_bot := SIGMA * area * 0.5 + ROD      # (half the upper half's cloth hangs on the middle, ...)
	m_mid += SIGMA * area * 0.5                # (... the lower half's split between the two)
	var k_mid := RHO_CD * area / m_mid
	var k_bot := RHO_CD * area / m_bot
	var w_mid := 1.0 / m_mid
	var w_bot := 1.0 / m_bot
	var om := TWIST_K * sqrt(G / length)
	var c_tw := 2.0 * TWIST_ZETA * om
	var gdt2 := Vector3(0.0, -G, 0.0) * DT * DT

	var x0: Transform3D = pivot.call(0.0)
	var top := x0.origin
	var pm := top + Vector3.DOWN * half
	var pb := top + Vector3.DOWN * length
	var qm := pm
	var qb := pb
	var th := 0.0
	var thd := 0.0
	var yaw_prev := [_yaw(x0.basis), _yaw(x0.basis)]
	var n_settle := int(SETTLE / DT)
	var n := int(ceil(t_end / DT)) + 1
	u1.resize(n)
	u2.resize(n)
	tw.resize(n)
	var yaw_unwrap := 0.0
	for step in range(-n_settle, n):
		var t := maxf(step, 0) * DT
		var x: Transform3D = x0 if step <= 0 else pivot.call(t)
		var b := x.basis.orthonormalized()
		top = x.origin
		# the crossbar's yaw, unwrapped, and its angular acceleration
		var y := _yaw(b)
		var dy := wrapf(y - float(yaw_prev[1]), -PI, PI)
		yaw_unwrap += dy
		var y1 := float(yaw_prev[1])
		var yaw_acc := (dy - wrapf(y1 - float(yaw_prev[0]), -PI, PI)) / (DT * DT) if step > 0 else 0.0
		yaw_prev = [y1, y]
		var wind := _wind(t, ph) if step > 0 else Vector3.ZERO
		# the cloth's normal, from its chord and the twisted bar
		var d := (pb - top).normalized()
		var across := b.x * cos(th) - b.z * sin(th)     # (turned th about the bar's up, as Basis(UP, th))
		var nrm := d.cross(across).normalized()
		# Verlet, each mass with gravity and drag
		var vm := (pm - qm) / DT
		var vb := (pb - qb) / DT
		var am := _drag(vm - wind, nrm, k_mid)
		var ab := _drag(vb - wind, nrm, k_bot)
		var nm := pm + (pm - qm) * (1.0 - DAMP) + gdt2 + am * DT * DT
		var nb := pb + (pb - qb) * (1.0 - DAMP) + gdt2 + ab * DT * DT
		qm = pm
		qb = pb
		pm = nm
		pb = nb
		# the cloth keeps its length, bends a little, and lies against the pole at most
		var chord_mid := (top + pb) * 0.5
		var bend := (chord_mid - pm) * BEND
		pm += bend * (w_mid / (w_mid + w_bot))
		pb -= bend * (w_bot / (w_mid + w_bot))
		for _i in ITER:
			pm = top + (pm - top).normalized() * half
			var e := pb - pm
			var el := e.length()
			var corr := e * ((el - half) / maxf(el, 1e-6))
			pm += corr * (w_mid / (w_mid + w_bot))
			pb -= corr * (w_bot / (w_mid + w_bot))
		pm = top + (pm - top).normalized() * half
		for k in 2:
			var p := pm if k == 0 else pb
			var z := (p - top).dot(b.z)
			if z < -clear:
				var push := b.z * (-clear - z)
				var q := qm if k == 0 else qb
				var vz := minf((p - q).dot(b.z), 0.0)       # (the pole takes the speed into it)
				q += b.z * vz + push
				if k == 0:
					pm += push
					qm = q
				else:
					pb += push
					qb = q
		# the bottom bar's twist against the bar's
		var gust_tw := TWIST_GUST * (sin(1.37 * t + 0.7 * ph) + 0.6 * sin(2.9 * t + 1.9 * ph)) if step > 0 else 0.0
		thd += (-om * om * th - c_tw * thd - yaw_acc + gust_tw) * DT
		th += thd * DT
		if step >= 0:
			var bi := b.inverse()
			u1[step] = (bi * (pm - top)).normalized()
			u2[step] = (bi * (pb - pm)).normalized()
			tw[step] = th


func _drag(v: Vector3, n: Vector3, k: float) -> Vector3:
	var vn := v.dot(n)
	return -k * absf(vn) * vn * n - C_ALONG * (v - vn * n)


static func _yaw(b: Basis) -> float:
	return atan2(-b.x.z, b.x.x)
