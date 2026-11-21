extends Node3D
## Nosebleeds in a replay: nosebleed.gd (the hit lab's) run on the replay clock.
## Each blow to the head from the replay's impacts is handed to it when the
## clock passes it, as a blow of strength = the impact's bruise size (what
## hit_fx.gd sizes a hit by), so it bleeds exactly when nosebleed.gd says: from
## MIN_STRENGTH, within NOSE_CONE of the nose (data/canon/conditions.json's
## "nosebleed" mirrors that rule for questions after the bout). The sim steps at
## STEP; a scrub back re-runs it from 0, a jump forward catches up (with the body
## as it is now, so a long jump's paths are close, not exact).
##
## The blood lives in the wrestler's wounds.gd (shared with their card).

const Nosebleed = preload("res://nosebleed.gd")
const Wounds = preload("res://wounds.gd")

const STEP := 1.0 / 60.0

var nb                       # nosebleed.gd, the sim
var blows: Array = []        # [t, body Node3D, local Vector3 (that body's frame), strength], by time
var _next := 0
var _drawn := -1.0


## The replay's blows that could bleed: head impacts from MIN_STRENGTH up.
## `bodies`: the replay's body nodes; `names`: their names (replay "bodies").
static func blows_of(impacts: Array, bodies: Array, names: Array, prefix: String) -> Array:
	var out := []
	for imp in impacts:
		var b := int(imp.get("body", -1))
		if b < 0 or b >= bodies.size() or str(names[b]).trim_prefix(prefix) != "head":
			continue
		var k := Wounds.impact_size(imp)
		if k < Nosebleed.MIN_STRENGTH:
			continue
		var l: Array = imp["local"]
		out.append([float(imp["t"]), bodies[b], Vector3(l[0], l[1], l[2]), k])
	out.sort_custom(func(a, c): return a[0] < c[0])
	return out


## `geoms`: kind -> [MeshInstance3D, replay geom] (the replay viewer's kinds[prefix]).
func setup(geoms: Dictionary, wounds, blows_: Array) -> void:
	blows = blows_
	nb = Nosebleed.new()
	add_child(nb)
	nb.setup({"geoms": geoms}, wounds)
	nb.reset()


func update(t: float) -> void:
	if t < nb.t - 1e-6:
		nb.reset()
		_next = 0
		_drawn = -1.0
	while nb.t + STEP <= t + 1e-9:
		_fire(nb.t)
		nb.step(STEP)
	_fire(t)
	if nb.t != _drawn:
		nb.redraw()
		_drawn = nb.t


func _fire(until: float) -> void:
	while _next < blows.size() and float(blows[_next][0]) <= until:
		var b: Array = blows[_next]
		var point: Vector3 = (b[1] as Node3D).global_transform * (b[2] as Vector3)
		nb.on_hit({"part": "head", "point": point, "strength": b[3]})
		_next += 1
