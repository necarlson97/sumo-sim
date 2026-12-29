extends RefCounted
## The finishing pose of every kimarite, for the museum (kimarite_museum.gd).
##
## pose(id) -> {"W": winner spec, "L": loser spec, "view": camera yaw°,
##              "shift": Vector2 moving both (x, z), "first": "L" | "W"}
## A spec is posed_wrestler.gd's:
##   at     Vector2(x, z) on the clay; yaw° (0 faces +x, 90 faces -z)
##   y      pelvis height (omit to rest the body on the clay; "lift" raises it)
##   lean°  whole-body tip forward, roll° toward the wrestler's right, turn° of
##          the pelvis about its own vertical (twist the hips)
##   j      joint angles, poses.gd style: part -> Vector3(flex, abduct, twist)
##   reach  effector -> target: ["opp" | "self", geom, angle°, height, out],
##          ["clay", forward, left] (own heading frame)
##   pole_<effector>  Vector3(forward, up, left): where that elbow / knee points
##
## The winner starts on the left (x < 0) facing +x; the loser faces them.
## The ring's edge is at x = 2.275: "out" finishes are shifted toward it.

const EDGE := 1.85          # shift that puts the pair's loser at the straw
const PairPoses = preload("res://pair_poses.gd")


static func merge(a: Dictionary, b: Dictionary) -> Dictionary:
	var out := a.duplicate(true)
	for k in b:
		if out.has(k) and out[k] is Dictionary and b[k] is Dictionary:
			out[k] = merge(out[k], b[k])
		else:
			out[k] = b[k]
	return out


static func m(parts: Array) -> Dictionary:
	var out := {}
	for p in parts:
		out = merge(out, p)
	return out


## Standing on both feet: pelvis height and each foot (forward, left) from it.
static func feet(y: float, l: Vector2, r: Vector2) -> Dictionary:
	return {"y": y, "reach": {"foot_l": ["clay", l.x, l.y], "foot_r": ["clay", r.x, r.y]}}


## Bend the spine forward by `deg` (split over abdomen and chest), the head
## coming up to look ahead by `look` of it.
static func bow(deg: float, look := 0.8) -> Dictionary:
	return {"j": {"abdomen": Vector3(-deg * 0.55, 0, 0), "chest": Vector3(-deg * 0.45, 0, 0),
		"head": Vector3(deg * look, 0, 0)}}


## Twist the spine toward the wrestler's left (+) / right (-), and bend sideways.
static func twist(deg: float, side := 0.0) -> Dictionary:
	return {"j": {"abdomen": Vector3(0, side * 0.5, deg * 0.5), "chest": Vector3(0, side * 0.5, deg * 0.5)}}


## A hand onto the opponent's mawashi: `side` "l" / "r" names my hand; `depth`
## 0 front .. 90 side .. 180 back, on my hand's side when we face each other.
static func belt(hand: String, depth: float, height := 0.35) -> Dictionary:
	var ang := -depth if hand == "l" else depth
	return {"reach": {"hand_" + hand: ["opp", "mawashi", ang, height, 0.03]}}


## A hand onto an opponent geom at (angle, height).
static func grab(hand: String, geom: String, angle: float, height := 0.0, out := 0.04) -> Dictionary:
	return {"reach": {"hand_" + hand: ["opp", geom, angle, height, out]}}


static func j(d: Dictionary) -> Dictionary:
	return {"j": d}


# ---------------------------------------------------------------------- stances

## Driving forward: low hips, back foot pushing.
static func drive(lean := 35.0, y := 0.74) -> Dictionary:
	return m([feet(y, Vector2(0.30, 0.26), Vector2(-0.38, -0.24)), bow(lean), {"lean": 8.0}])


## Being driven back at the edge: leaning back over the heels.
static func give(back := 12.0, y := 0.86) -> Dictionary:
	return m([feet(y, Vector2(0.02, 0.24), Vector2(-0.42, -0.24)), bow(-back, 0.5), {"lean": -6.0}])


## Squared up, knees bent.
static func ready(y := 0.80, w := 0.28) -> Dictionary:
	return m([feet(y, Vector2(0.05, w), Vector2(0.05, -w)), bow(15)])


## Arms up in a guard / thrust: hands forward at chest height.
static func thrust_arms(reach_l := 0.55, reach_r := 0.55) -> Dictionary:
	return j({"upper_arm_l": Vector3(70 * reach_l / 0.55, 10, 0), "forearm_l": Vector3(20, 0, 0),
		"upper_arm_r": Vector3(70 * reach_r / 0.55, 10, 0), "forearm_r": Vector3(20, 0, 0)})


static func at(x: float, z := 0.0, yaw := 0.0) -> Dictionary:
	return {"at": Vector2(x, z), "yaw": yaw}


## The loser's default spot: facing the winner.
static func opp(x := 0.38, z := 0.0, yaw := 180.0) -> Dictionary:
	return at(x, z, yaw)


## Toppling backward: tipped `deg`, legs swinging up, arms flung out.
static func fall_back(deg := 60.0, legs := 35.0) -> Dictionary:
	return m([{"lean": -deg}, bow(-10, 0.2), j({"thigh": Vector3(legs, 12, 0), "shin": Vector3(-35, 0, 0),
		"upper_arm": Vector3(110, 45, 0), "forearm": Vector3(30, 0, 0), "foot": Vector3(20, 0, 0)})])


## Pitching forward onto the hands: tipped `deg`, knees buckling, hands out
## to the clay ahead.
static func fall_fwd(deg := 65.0, knees := 50.0, hands := 0.55) -> Dictionary:
	return m([{"lean": deg}, bow(-15, 0.2), j({"thigh": Vector3(knees + 10, 8, 0), "shin": Vector3(-knees * 1.6, 0, 0),
		"head": Vector3(30, 0, 0)}),
		{"reach": {"hand_l": ["clay", hands, 0.28], "hand_r": ["clay", hands, -0.28]}}])


## Going down sideways toward the wrestler's own right (+) or left (-).
static func fall_side(deg := 60.0) -> Dictionary:
	var s := signf(deg)
	return m([{"roll": deg, "lean": 15.0}, j({"thigh_l" if s > 0 else "thigh_r": Vector3(30, 25, 0),
		"shin": Vector3(-40, 0, 0), "upper_arm_l" if s < 0 else "upper_arm_r": Vector3(80, 60, 0),
		"upper_arm_r" if s < 0 else "upper_arm_l": Vector3(40, 30, 0), "forearm": Vector3(30, 0, 0)})])


## Kneeling: both knees on the clay (or one, `one` = "l" / "r" up).
static func kneel(one := "") -> Dictionary:
	var d := {"thigh": Vector3(15, 8, 0), "shin": Vector3(-105, 0, 0), "foot": Vector3(-20, 0, 0)}
	if one != "":
		d["thigh_" + one] = Vector3(85, 10, 0)
		d["shin_" + one] = Vector3(-85, 0, 0)
	return j(d)


## Off the ground, legs dangling.
static func dangle(lift := 0.25) -> Dictionary:
	return m([{"lift": lift}, j({"thigh": Vector3(-8, 8, 0), "shin": Vector3(-30, 0, 0), "foot": Vector3(-25, 0, 0)})])


static func hand_clay(hand: String, fwd: float, left: float) -> Dictionary:
	return {"reach": {"hand_" + hand: ["clay", fwd, left]}}


## A foot onto the opponent (a hooking leg). Pole: where that knee points.
static func hook(foot: String, geom: String, angle: float, height := -0.2, out := 0.08, pole := Vector3(1, 0, 0)) -> Dictionary:
	return {"reach": {"foot_" + foot: ["opp", geom, angle, height, out]}, "pole_foot_" + foot: pole}


## Standing on the left foot only (the right one is busy), pelvis at `y`.
static func on_left(y: float, fwd := 0.0, left := 0.28) -> Dictionary:
	return {"y": y, "reach": {"foot_l": ["clay", fwd, left]}}


static func arms(d: Dictionary) -> Dictionary:
	return j(d)


# ---------------------------------------------------------------------- poses

## Kimarite `id`'s pose, with the pose library's pair edits (pair_poses.gd,
## data/pair_pose_edits.json) laid over what this file builds.
static func pose(id: String) -> Dictionary:
	return PairPoses.kimarite(id, code_pose(id))


## The pose as this file builds it, before any pair edits.
static func code_pose(id: String) -> Dictionary:
	var p := _pose(id)
	if p.is_empty():
		p = {"W": m([at(-0.45), ready()]), "L": m([opp(0.45), ready()])}
	return p


static func _pose(id: String) -> Dictionary:
	match id:
		# ---------------------------------------------- basic
		"yorikiri":
			return {"shift": Vector2(EDGE, 0),
				"W": m([at(-0.36), drive(35), belt("l", 150), belt("r", 150)]),
				"L": m([opp(0.36), give(14), belt("l", 80, 0.6), belt("r", 80, 0.6)])}
		"yoritaoshi":
			return {"shift": Vector2(EDGE - 0.1, 0),
				"W": m([at(-0.30), feet(0.62, Vector2(0.35, 0.28), Vector2(-0.45, -0.25)), bow(30), {"lean": 30.0},
					belt("l", 140, 0.0), belt("r", 140, 0.0)]),
				"L": m([opp(0.42), fall_back(55, 40), {"lift": 0.05}])}
		"oshidashi":
			return {"shift": Vector2(EDGE, 0),
				"W": m([at(-0.42), drive(40), grab("l", "chest", -35, 0.1), grab("r", "chest", 35, 0.1)]),
				"L": m([opp(0.36), give(18), arms({"upper_arm": Vector3(45, 35, 0), "forearm": Vector3(40, 0, 0)})])}
		"oshitaoshi":
			return {"shift": Vector2(EDGE - 0.2, 0),
				"W": m([at(-0.40), feet(0.66, Vector2(0.35, 0.26), Vector2(-0.45, -0.24)), bow(40), {"lean": 22.0},
					grab("l", "chest", -30, 0.3), grab("r", "chest", 30, 0.3)]),
				"L": m([opp(0.45), fall_back(55, 45), {"lift": 0.06}])}
		"tsukidashi":
			return {"shift": Vector2(EDGE, 0),
				"W": m([at(-0.62), drive(25, 0.78), grab("r", "chest", 20, 0.4, 0.02),
					arms({"upper_arm_l": Vector3(25, 20, 0), "forearm_l": Vector3(110, 0, 0)})]),
				"L": m([opp(0.38), give(25, 0.88), arms({"upper_arm": Vector3(70, 55, 0), "forearm": Vector3(20, 0, 0)})])}
		"tsukitaoshi":
			return {"shift": Vector2(EDGE - 0.3, 0),
				"W": m([at(-0.70), drive(25, 0.78), grab("r", "chest", 15, 0.6, 0.02),
					arms({"upper_arm_l": Vector3(25, 20, 0), "forearm_l": Vector3(110, 0, 0)})]),
				"L": m([opp(0.45), fall_back(50, 50), {"lift": 0.15}])}
		"abisetaoshi":
			return {
				"W": m([at(-0.30), feet(0.55, Vector2(0.30, 0.30), Vector2(-0.55, -0.28)), bow(25), {"lean": 45.0},
					belt("l", 150, -0.3), belt("r", 150, -0.3)]),
				"L": m([opp(0.40), fall_back(70, 45)])}

		# ---------------------------------------------- throws
		"uwatenage":
			return {"view": -35.0,
				"W": m([at(-0.35, -0.05, -40.0), feet(0.72, Vector2(0.20, 0.36), Vector2(-0.30, -0.32)), bow(35), twist(-25),
					belt("r", 150, 0.5), grab("l", "upper_arm_r", 180, 0.3)]),
				"L": m([at(0.15, 0.55, -120.0), fall_fwd(62, 45), {"roll": 20.0}])}
		"shitatenage":
			return {"view": -35.0,
				"W": m([at(-0.35, -0.05, -45.0), feet(0.70, Vector2(0.20, 0.36), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					belt("r", 110, -0.2), grab("l", "upper_arm_r", 0, 0.3)]),
				"L": m([at(0.20, 0.50, -150.0), fall_side(-70)])}
		"uwatedashinage":
			return {"view": -20.0,
				"W": m([at(-0.55, -0.40, 40.0), feet(0.70, Vector2(0.10, 0.34), Vector2(-0.35, -0.30)), bow(40), twist(20),
					belt("l", 160, 0.5)]),
				"L": m([at(-0.15, 0.10, 160.0), fall_fwd(68, 40, 0.6)])}
		"shitatedashinage":
			return {"view": -20.0,
				"W": m([at(-0.55, -0.40, 40.0), feet(0.68, Vector2(0.10, 0.34), Vector2(-0.35, -0.30)), bow(35), twist(25),
					belt("l", 110, -0.2)]),
				"L": m([at(-0.12, 0.10, 165.0), fall_fwd(70, 40, 0.6), {"roll": -15.0}])}
		"kotenage":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.05, -35.0), feet(0.72, Vector2(0.20, 0.34), Vector2(-0.30, -0.32)), bow(25), twist(-30),
					grab("r", "upper_arm_l", 90, 0.0, 0.06), grab("l", "chest", -40, 0.2)]),
				"L": m([at(0.20, 0.50, -140.0), fall_side(-65), arms({"upper_arm_l": Vector3(70, 20, 0), "forearm_l": Vector3(20, 0, 0)})])}
		"sukuinage":
			return {"view": -35.0,
				"W": m([at(-0.35, -0.05, -40.0), feet(0.72, Vector2(0.20, 0.36), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					grab("r", "chest", 170, 0.2), grab("l", "upper_arm_r", 0, 0.3)]),
				"L": m([at(0.18, 0.52, -130.0), fall_fwd(55, 40), {"roll": 30.0}])}
		"nichonage":
			return {"view": -30.0,
				"W": m([at(-0.30, 0.0, -30.0), on_left(0.72, 0.0, 0.30), bow(30), twist(-25),
					hook("r", "shin_l", 90, 0.2, 0.08), belt("l", 120, 0.3), belt("r", 150, 0.4)]),
				"L": m([at(0.30, 0.42, -150.0), fall_side(-55), {"lift": 0.12}, j({"thigh_l": Vector3(-30, 30, 0)})])}
		"yaguranage":
			return {"first": "W",
				"W": m([at(-0.25), on_left(0.88, 0.0, 0.26), bow(-5),
					j({"thigh_r": Vector3(85, 5, 0), "shin_r": Vector3(-90, 0, 0)}), belt("l", 150, 0.0), belt("r", 150, 0.0)]),
				"L": m([opp(0.22), dangle(0.35), {"roll": -40.0}, j({"thigh": Vector3(-5, 30, 0)}),
					belt("l", 120, 0.4), belt("r", 120, 0.4)])}
		"kakenage":
			return {"view": 10.0,
				"W": m([at(-0.30, 0.0, -20.0), on_left(0.80), bow(15), twist(-20),
					hook("r", "thigh_l", -60, -0.4, 0.06, Vector3(1, 0.5, -0.5)), grab("r", "chest", 160, 0.1), grab("l", "upper_arm_r", 0, 0.2)]),
				"L": m([opp(0.30, 0.25, -160.0), fall_side(-45), {"lift": 0.12}, j({"thigh_l": Vector3(20, 45, 0)})])}
		"koshinage":
			return {
				"W": m([at(-0.10, 0.0, 180.0), feet(0.70, Vector2(0.10, 0.32), Vector2(0.10, -0.32)), bow(55, 0.6),
					grab("l", "upper_arm_l", 90, 0.0), grab("r", "mawashi", 180, 0.3)]),
				"L": m([{"at": Vector2(-0.30, 0.0), "yaw": 180.0, "y": 1.18, "lean": 105.0, "roll": 25.0},
					j({"thigh": Vector3(-20, 20, 0), "shin": Vector3(-30, 0, 0), "upper_arm": Vector3(140, 30, 0)})])}
		"kubinage":
			return {"view": -35.0,
				"W": m([at(-0.35, -0.05, -40.0), feet(0.72, Vector2(0.15, 0.36), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					grab("r", "head", 120, -0.2, 0.03), grab("l", "upper_arm_r", 0, 0.3)]),
				"L": m([at(0.15, 0.55, -130.0), fall_side(-60), {"lean": 35.0}])}
		"ipponzeoi":
			return {"view": 25.0, "first": "W",
				"W": m([at(-0.25, 0.0, 180.0), feet(0.70, Vector2(0.05, 0.30), Vector2(0.05, -0.30)), bow(45, 0.5),
					arms({"upper_arm": Vector3(140, 0, 0), "forearm": Vector3(40, 0, 0)})]),
				"L": m([{"at": Vector2(-0.45, 0.10), "yaw": 180.0, "y": 1.30, "lean": 120.0, "roll": -15.0},
					j({"thigh": Vector3(-15, 20, 0), "shin": Vector3(-25, 0, 0), "upper_arm_l": Vector3(160, 10, 0),
						"upper_arm_r": Vector3(100, 40, 0)})])}
		"tsukaminage":
			return {
				"W": m([at(-0.25, 0.0, -30.0), feet(0.82, Vector2(0.15, 0.30), Vector2(-0.30, -0.28)), bow(-12, 0.3), twist(-25),
					belt("l", 160, 0.0), belt("r", 170, 0.3)]),
				"L": m([at(0.25, 0.30, -150.0), dangle(0.40), {"roll": -55.0, "lean": 20.0},
					j({"thigh_r": Vector3(40, 30, 0), "upper_arm": Vector3(90, 50, 0)})])}

		# ---------------------------------------------- leg trips
		"uchigake":
			return {"view": -15.0,
				"W": m([at(-0.20), on_left(0.66, 0.15, 0.30), {"lean": 30.0}, bow(30),
					hook("r", "shin_l", -150, 0.1, 0.07, Vector3(1, 0.3, -0.4)), belt("l", 150, 0.0), belt("r", 150, 0.0)]),
				"L": m([opp(0.45), fall_back(55, 30), {"lift": 0.12}, j({"thigh_l": Vector3(45, -5, 0), "shin_l": Vector3(-20, 0, 0)})])}
		"sotogake":
			return {"view": -20.0,
				"W": m([at(-0.20), on_left(0.68, 0.15, 0.25), {"lean": 28.0}, bow(30),
					hook("r", "shin_l", 150, 0.1, 0.08, Vector3(1, 0.3, -0.8)), belt("l", 120, 0.0), belt("r", 160, 0.0)]),
				"L": m([opp(0.45), fall_back(55, 25), {"lift": 0.12}, j({"thigh_l": Vector3(30, 15, 0)})])}
		"chongake":
			return {"view": -10.0,
				"W": m([at(-0.35, 0.0, -20.0), on_left(0.76), bow(15), twist(-20),
					hook("r", "foot_l", -160, 0.2, 0.06, Vector3(1, 0, -0.3)), grab("l", "upper_arm_r", 0, 0.0), grab("r", "chest", 30, 0.2)]),
				"L": m([opp(0.45, 0.05, -170.0), fall_back(50, 30), {"lift": 0.15, "roll": -15.0}, j({"thigh_l": Vector3(55, 5, 0)})])}
		"kirikaeshi":
			return {"view": -25.0,
				"W": m([at(-0.15, 0.0, -25.0), on_left(0.70, 0.10, 0.30), bow(25), twist(-30),
					hook("r", "shin_l", 170, 0.6, 0.10, Vector3(1, 0, -0.5)), grab("l", "chest", -60, 0.2), grab("r", "upper_arm_l", 180, 0.0)]),
				"L": m([opp(0.40, 0.10, -150.0), fall_back(55, 20), {"roll": -25.0, "lift": 0.1}])}
		"kawazugake":
			return {"view": -15.0,
				"W": m([at(-0.30), on_left(0.62, -0.10, 0.30), {"lean": -40.0}, bow(15),
					hook("r", "shin_l", -150, 0.1, 0.07, Vector3(1, 0.3, -0.4)), grab("l", "head", 160, -0.3), belt("r", 150, 0.2)]),
				"L": m([opp(0.25, 0.20, -160.0), fall_back(70, 30), {"roll": 25.0, "lift": 0.18}])}
		"kekaeshi":
			return {"view": -25.0,
				"W": m([at(-0.40, -0.25, 20.0), on_left(0.82, -0.10, 0.28), bow(10), twist(15),
					hook("r", "foot_l", -90, 0.0, 0.08, Vector3(0.5, 0, -1)), grab("l", "upper_arm_r", 180, 0.2), grab("r", "upper_arm_r", 90, -0.4)]),
				"L": m([at(0.10, 0.10, 170.0), fall_fwd(55, 35), {"roll": -15.0}, j({"thigh_l": Vector3(-10, 35, 0)})])}
		"ketaguri":
			return {"view": -25.0,
				"W": m([at(-0.45, -0.35, 30.0), on_left(0.82, -0.10, 0.28), bow(15), twist(20),
					hook("r", "shin_l", -90, -0.6, 0.08, Vector3(0.5, 0, -1)), grab("l", "chest", 180, 0.3)]),
				"L": m([at(0.05, 0.10, 165.0), fall_fwd(70, 30, 0.7), j({"thigh_l": Vector3(-10, 40, 0), "shin_l": Vector3(-10, 0, 0)})])}
		"mitokorozeme":
			return {"view": -20.0, "first": "W",
				"W": m([at(-0.15), on_left(0.62, 0.10, 0.32), {"lean": 40.0}, bow(30, 0.3),
					hook("r", "shin_l", -150, 0.1, 0.07, Vector3(1, 0.3, -0.4)), grab("l", "thigh_r", 170, 0.0), belt("r", 160, 0.2)]),
				"L": m([opp(0.42), fall_back(55, 30), {"lift": 0.18}, j({"thigh_r": Vector3(55, 10, 0), "shin_r": Vector3(-50, 0, 0)})])}
		"watashikomi":
			return {"view": -20.0,
				"W": m([at(-0.42), feet(0.66, Vector2(0.30, 0.28), Vector2(-0.40, -0.26)), bow(40), {"lean": 15.0},
					grab("r", "thigh_l", 170, 0.2, 0.06), grab("l", "chest", -20, 0.3)]),
				"L": m([opp(0.45), fall_back(55, 30), {"lift": 0.1}, j({"thigh_l": Vector3(55, 5, 0)})])}
		"nimaigeri":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.10, -20.0), on_left(0.82, -0.10, 0.28), bow(15), twist(-25),
					hook("r", "foot_l", 90, 0.0, 0.10, Vector3(0.6, 0, -1)), belt("l", 150, 0.3), grab("r", "upper_arm_l", 0, 0.0)]),
				"L": m([at(0.25, 0.35, -150.0), fall_side(-60), {"lift": 0.08}, j({"thigh_l": Vector3(-10, 35, 0)})])}
		"komatasukui":
			return {"view": -25.0,
				"W": m([at(-0.35, -0.15, 15.0), feet(0.62, Vector2(0.25, 0.32), Vector2(-0.35, -0.28)), bow(45),
					grab("r", "thigh_r", -170, 0.2, 0.06), grab("l", "upper_arm_r", 0, 0.0)]),
				"L": m([at(0.30, 0.15, -170.0), fall_back(45, 15), {"lift": 0.15, "roll": 20.0}, j({"thigh_r": Vector3(70, 15, 0), "shin_r": Vector3(-30, 0, 0)})])}
		"sotokomata":
			return {"view": -25.0,
				"W": m([at(-0.35, -0.15, 15.0), feet(0.62, Vector2(0.25, 0.32), Vector2(-0.35, -0.28)), bow(45),
					grab("l", "thigh_r", -90, 0.2, 0.06), grab("r", "chest", 10, 0.3)]),
				"L": m([at(0.30, 0.15, -170.0), fall_back(45, 15), {"lift": 0.15, "roll": 20.0}, j({"thigh_r": Vector3(70, 25, 0), "shin_r": Vector3(-30, 0, 0)})])}
		"omata":
			return {"view": 20.0,
				"W": m([at(-0.35, 0.15, -15.0), feet(0.62, Vector2(0.25, 0.28), Vector2(-0.35, -0.32)), bow(45),
					grab("l", "thigh_l", 170, 0.2, 0.06), grab("r", "upper_arm_l", 0, 0.0)]),
				"L": m([at(0.30, -0.15, 170.0), fall_back(45, 15), {"lift": 0.15, "roll": -20.0}, j({"thigh_l": Vector3(70, 15, 0), "shin_l": Vector3(-30, 0, 0)})])}
		"tsumatori":
			return {"view": 30.0,
				"W": m([at(-0.60, -0.10, 20.0), feet(0.58, Vector2(0.25, 0.30), Vector2(-0.30, -0.30)), bow(50),
					grab("l", "foot_r", 180, 0.0, 0.05), grab("r", "shin_r", 180, -0.5, 0.05)]),
				"L": m([at(0.10, 0.05, 0.0), fall_fwd(72, 30, 0.6), j({"thigh_r": Vector3(-45, 5, 0), "shin_r": Vector3(-70, 0, 0)})])}
		"kozumatori":
			return {"view": -20.0,
				"W": m([at(-0.45), feet(0.60, Vector2(0.25, 0.30), Vector2(-0.35, -0.28)), bow(45),
					grab("l", "shin_r", 0, -0.6, 0.05), grab("r", "shin_r", 180, -0.5, 0.05)]),
				"L": m([opp(0.40, 0.05), fall_back(45, 10), {"lift": 0.12}, j({"thigh_r": Vector3(70, 0, 0), "shin_r": Vector3(-5, 0, 0)})])}
		"ashitori":
			return {"shift": Vector2(EDGE - 0.2, 0), "view": -20.0,
				"W": m([at(-0.45), feet(0.60, Vector2(0.25, 0.30), Vector2(-0.40, -0.28)), bow(40),
					grab("l", "shin_r", 90, 0.3, 0.06), grab("r", "shin_r", -90, -0.3, 0.06)]),
				"L": m([opp(0.30), {"y": 0.92, "reach": {"foot_l": ["clay", -0.15, 0.15]}}, bow(-20, 0.3),
					j({"thigh_r": Vector3(75, 0, 0), "shin_r": Vector3(-35, 0, 0), "upper_arm": Vector3(70, 60, 0), "forearm": Vector3(30, 0, 0)})])}
		"susoharai":
			return {"view": -30.0,
				"W": m([at(-0.40, -0.10, -10.0), on_left(0.72, 0.10, 0.30), bow(30), twist(-20),
					hook("r", "shin_l", 180, -0.2, 0.08, Vector3(0.8, 0, -0.6)), grab("l", "upper_arm_r", 180, 0.2), belt("r", 160, 0.3)]),
				"L": m([opp(0.35, 0.20, -160.0), fall_back(50, 20), {"lift": 0.12}, j({"thigh_l": Vector3(45, 0, 0)})])}
		"susotori":
			return {"view": -30.0,
				"W": m([at(-0.40, -0.25, 20.0), feet(0.55, Vector2(0.25, 0.32), Vector2(-0.35, -0.30)), bow(55),
					grab("l", "foot_l", 180, 0.3, 0.05), grab("r", "shin_l", -90, -0.6, 0.05)]),
				"L": m([opp(0.25, 0.20, -170.0), fall_fwd(55, 30), {"roll": 25.0}, j({"thigh_l": Vector3(-30, 20, 0), "shin_l": Vector3(-40, 0, 0)})])}
	return _pose2(id)


static func _pose2(id: String) -> Dictionary:
	match id:
		# ---------------------------------------------- twists
		"tsukiotoshi":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.10, -25.0), feet(0.74, Vector2(0.20, 0.34), Vector2(-0.30, -0.30)), bow(25), twist(-20),
					grab("l", "chest", 100, 0.2, 0.03), grab("r", "upper_arm_l", 0, -0.2)]),
				"L": m([at(0.20, 0.45, -140.0), fall_side(-55), {"lean": 35.0}, hand_clay("l", 0.3, 0.6)])}
		"makiotoshi":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.05, -40.0), feet(0.72, Vector2(0.20, 0.36), Vector2(-0.30, -0.32)), bow(30), twist(-35),
					grab("r", "chest", 150, 0.0), grab("l", "chest", -60, 0.0)]),
				"L": m([at(0.15, 0.50, -150.0), fall_side(-70), {"lift": 0.05}])}
		"tottari":
			return {"view": -30.0,
				"W": m([at(-0.45, -0.25, 30.0), feet(0.70, Vector2(0.10, 0.34), Vector2(-0.35, -0.30)), bow(30), twist(30),
					grab("l", "forearm_r", 0, -0.4, 0.05), grab("r", "upper_arm_r", -90, 0.0, 0.06)]),
				"L": m([at(0.05, 0.10, 165.0), fall_fwd(70, 40, 0.6), {"reach": {"hand_r": ["opp", "chest", 30, 0.0, 0.2]}}])}
		"sakatottari":
			return {"view": 30.0,
				"W": m([at(-0.45, 0.25, -30.0), feet(0.70, Vector2(0.10, 0.30), Vector2(-0.35, -0.34)), bow(30), twist(-30),
					grab("r", "forearm_l", 0, -0.4, 0.05), grab("l", "upper_arm_l", 90, 0.0, 0.06)]),
				"L": m([at(0.05, -0.10, -165.0), fall_fwd(65, 40, 0.6), {"roll": 15.0}, {"reach": {"hand_l": ["opp", "chest", -30, 0.0, 0.2]}}])}
		"katasukashi":
			return {"view": -35.0,
				"W": m([at(-0.55, -0.40, 40.0), feet(0.72, Vector2(0.10, 0.32), Vector2(-0.40, -0.30)), bow(25), twist(20),
					grab("l", "chest", 160, 0.8, 0.03), grab("r", "upper_arm_r", 180, 0.4)]),
				"L": m([at(-0.05, 0.10, 165.0), fall_fwd(65, 45, 0.6)])}
		"sotomuso":
			return {"view": -25.0,
				"W": m([at(-0.40, -0.15, -20.0), feet(0.64, Vector2(0.25, 0.32), Vector2(-0.30, -0.30)), bow(40), twist(-30),
					grab("r", "thigh_l", 90, -0.6, 0.06), grab("l", "upper_arm_r", 0, 0.2)]),
				"L": m([at(0.20, 0.40, -150.0), fall_side(-60), {"lift": 0.1}, j({"thigh_l": Vector3(20, 30, 0)})])}
		"uchimuso":
			return {"view": -25.0,
				"W": m([at(-0.40, -0.15, -20.0), feet(0.64, Vector2(0.25, 0.32), Vector2(-0.30, -0.30)), bow(40), twist(-30),
					grab("l", "thigh_l", -90, -0.2, 0.06), grab("r", "upper_arm_l", 0, 0.2)]),
				"L": m([at(0.25, 0.35, -150.0), fall_side(-60), {"lift": 0.15}, j({"thigh_l": Vector3(45, 40, 0), "shin_l": Vector3(-10, 0, 0)})])}
		"zubuneri":
			return {"view": -30.0,
				"W": m([at(-0.30, -0.05, -25.0), feet(0.62, Vector2(0.25, 0.34), Vector2(-0.35, -0.30)), bow(55, 0.3), twist(-25),
					grab("l", "upper_arm_r", 0, 0.2), grab("r", "chest", 120, 0.0)]),
				"L": m([at(0.25, 0.40, -150.0), fall_side(-55), {"lean": 25.0}])}
		"uwatehineri":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.05, -30.0), feet(0.64, Vector2(0.20, 0.36), Vector2(-0.35, -0.32)), bow(45), twist(-30),
					belt("r", 150, 0.6), grab("l", "upper_arm_r", 180, 0.2)]),
				"L": m([at(0.20, 0.42, -130.0), kneel("l"), bow(30), {"roll": 15.0}, hand_clay("r", 0.35, -0.35)])}
		"shitatehineri":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.05, -30.0), feet(0.64, Vector2(0.20, 0.36), Vector2(-0.35, -0.32)), bow(45), twist(-30),
					belt("r", 100, -0.2), grab("l", "upper_arm_r", 0, 0.2)]),
				"L": m([at(0.20, 0.42, -130.0), kneel("r"), bow(30), {"roll": 20.0}, hand_clay("l", 0.35, 0.35)])}
		"amiuchi":
			return {"view": 20.0,
				"W": m([at(-0.20, 0.10, 150.0), feet(0.72, Vector2(0.05, 0.32), Vector2(-0.10, -0.32)), bow(25), twist(30),
					grab("l", "forearm_r", 0, -0.3, 0.05), grab("r", "forearm_r", 180, 0.0, 0.05)]),
				"L": m([at(-0.55, 0.30, 160.0), fall_fwd(70, 30, 0.6), {"reach": {"hand_r": ["opp", "chest", 0, 0.0, 0.25]}}])}
		"sabaori":
			return {"view": -15.0,
				"W": m([at(-0.35), feet(0.72, Vector2(0.15, 0.32), Vector2(-0.30, -0.30)), bow(45), {"lean": 10.0},
					belt("l", 165, 0.4), belt("r", 165, 0.4)]),
				"L": m([opp(0.22), kneel(), bow(-15, 0.3), {"lean": -10.0}, belt("l", 90, 0.5), belt("r", 90, 0.5)])}
		"harimanage":
			return {"view": -35.0,
				"W": m([at(-0.35, -0.05, -40.0), feet(0.70, Vector2(0.20, 0.36), Vector2(-0.30, -0.32)), bow(40), twist(-30),
					belt("r", 175, 0.8), grab("l", "upper_arm_r", 180, 0.3)]),
				"L": m([at(0.05, 0.55, -100.0), fall_fwd(68, 40), {"roll": 15.0}])}
		"osakate":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.05, -35.0), feet(0.72, Vector2(0.20, 0.34), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					grab("r", "upper_arm_l", 0, 0.5, 0.06), grab("l", "chest", -20, 0.0)]),
				"L": m([at(0.20, 0.50, -140.0), fall_side(-65), arms({"upper_arm_l": Vector3(100, 10, 0)})])}
		"kainahineri":
			return {"view": 30.0,
				"W": m([at(-0.40, 0.20, -25.0), feet(0.70, Vector2(0.15, 0.30), Vector2(-0.30, -0.34)), bow(35), twist(-30),
					grab("l", "upper_arm_l", 90, 0.4, 0.06), grab("r", "forearm_l", -90, -0.2, 0.06)]),
				"L": m([at(0.20, -0.30, 150.0), fall_side(55), {"lean": 30.0}, arms({"upper_arm_l": Vector3(100, 20, 0)})])}
		"gasshohineri":
			return {"view": -30.0,
				"W": m([at(-0.35, -0.05, -35.0), feet(0.70, Vector2(0.20, 0.36), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					grab("l", "abdomen", 180, 0.4, 0.05), grab("r", "abdomen", 175, 0.3, 0.09)]),
				"L": m([at(0.15, 0.48, -150.0), fall_side(-70), {"lift": 0.08}])}
		"tokkurinage":
			return {"view": -30.0,
				"W": m([at(-0.40, -0.05, -25.0), feet(0.70, Vector2(0.20, 0.34), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					grab("l", "head", -90, 0.0, 0.03), grab("r", "head", 90, 0.0, 0.03)]),
				"L": m([at(0.20, 0.45, -140.0), fall_side(-60), {"lean": 40.0}])}
		"kubihineri":
			return {"view": -30.0,
				"W": m([at(-0.40, -0.05, -30.0), feet(0.70, Vector2(0.20, 0.34), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					grab("r", "head", 150, -0.3, 0.03), grab("l", "upper_arm_r", 0, 0.2)]),
				"L": m([at(0.20, 0.48, -140.0), fall_side(-65), {"lean": 30.0}])}
		"kotehineri":
			return {"view": -30.0,
				"W": m([at(-0.40, -0.10, -30.0), feet(0.70, Vector2(0.20, 0.34), Vector2(-0.30, -0.32)), bow(30), twist(-35),
					grab("r", "forearm_l", 90, 0.0, 0.06), grab("l", "upper_arm_l", 0, 0.4)]),
				"L": m([at(0.15, 0.48, -130.0), fall_fwd(50, 40), {"roll": 35.0}, arms({"upper_arm_l": Vector3(70, 30, 0)})])}

		# ---------------------------------------------- backward body drops
		"izori":
			return {"view": 20.0, "first": "W",
				"W": m([at(-0.10), feet(0.50, Vector2(0.25, 0.32), Vector2(-0.25, -0.32)), bow(-35, 0.5), {"lean": -25.0},
					grab("l", "thigh_r", 180, -0.3, 0.05), grab("r", "thigh_l", 180, -0.3, 0.05)]),
				"L": m([{"at": Vector2(-0.35, 0.0), "yaw": 180.0, "y": 1.05, "lean": 150.0},
					j({"thigh": Vector3(60, 10, 0), "shin": Vector3(-50, 0, 0), "upper_arm": Vector3(170, 30, 0)})])}
		"kakezori":
			return {"view": -15.0,
				"W": m([at(-0.15, 0.0, 30.0), on_left(0.62, -0.10, 0.30), bow(55, 0.3),
					hook("r", "shin_l", 180, -0.1, 0.08, Vector3(1, 0, -0.5)), grab("l", "thigh_r", 180, 0.0), grab("r", "chest", 160, 0.2)]),
				"L": m([opp(0.35, 0.10, -165.0), fall_back(55, 20), {"lift": 0.12}])}
		"tasukizori":
			return {"view": 30.0, "first": "W",
				"W": m([at(-0.10, 0.0, 90.0), feet(0.78, Vector2(0.05, 0.32), Vector2(0.0, -0.32)), bow(-25, 0.3),
					arms({"upper_arm": Vector3(170, 20, 0), "forearm": Vector3(50, 0, 0)})]),
				"L": m([{"at": Vector2(-0.12, 0.05), "yaw": 0.0, "y": 1.78, "lean": -20.0, "roll": 85.0},
					j({"thigh": Vector3(20, 15, 0), "shin": Vector3(-40, 0, 0), "upper_arm": Vector3(140, 50, 0), "head": Vector3(30, 0, 0)})])}
		"sototasukizori":
			return {
				"W": m([at(-0.15), feet(0.72, Vector2(0.15, 0.32), Vector2(-0.20, -0.32)), bow(-15, 0.3), {"lean": -12.0},
					grab("r", "thigh_l", 90, 0.0, 0.06), grab("l", "upper_arm_r", -90, 0.3, 0.06)]),
				"L": m([opp(0.30, 0.15, -160.0), dangle(0.35), {"roll": -70.0, "lean": -20.0}])}
		"shumokuzori":
			return {"first": "W",
				"W": m([at(-0.25), {"lean": -70.0, "lift": 0.02}, bow(-10, 0.3), j({"thigh": Vector3(70, 10, 0), "shin": Vector3(-90, 0, 0),
					"upper_arm": Vector3(170, 15, 0), "forearm": Vector3(30, 0, 0)})]),
				"L": m([{"at": Vector2(-0.35, 0.0), "yaw": 90.0, "y": 0.75, "roll": 85.0, "lean": 10.0},
					j({"thigh": Vector3(25, 15, 0), "shin": Vector3(-30, 0, 0), "upper_arm": Vector3(150, 40, 0)})])}
		"tsutaezori":
			return {"view": -40.0,
				"W": m([at(-0.10, -0.30, 60.0), feet(0.66, Vector2(0.15, 0.32), Vector2(-0.30, -0.30)), bow(45), twist(20),
					grab("l", "upper_arm_r", 0, 0.5, 0.06), grab("r", "chest", 180, 0.0)]),
				"L": m([opp(0.30, 0.20, -160.0), fall_back(55, 20), {"lift": 0.12}, arms({"upper_arm_r": Vector3(120, 30, 0)})])}

		# ---------------------------------------------- special
		"hatakikomi":
			return {"view": -30.0,
				"W": m([at(-0.50, -0.45, 40.0), feet(0.80, Vector2(0.10, 0.32), Vector2(-0.35, -0.30)), bow(20), twist(15),
					grab("l", "chest", 180, 0.6, 0.03), arms({"upper_arm_r": Vector3(40, 30, 0), "forearm_r": Vector3(60, 0, 0)})]),
				"L": m([at(-0.10, 0.0, 170.0), fall_fwd(75, 40, 0.65)])}
		"hikiotoshi":
			return {"view": -25.0, "first": "W",
				"W": m([at(-0.80, -0.10), feet(0.80, Vector2(-0.05, 0.30), Vector2(-0.40, -0.30)), bow(15), {"lean": -8.0},
					grab("l", "forearm_r", 0, -0.4, 0.05), grab("r", "forearm_l", 0, -0.4, 0.05)]),
				"L": m([at(-0.05, 0.0, 180.0), fall_fwd(68, 40, 0.5), arms({"upper_arm": Vector3(90, 5, 0)})])}
		"hikkake":
			return {"shift": Vector2(EDGE, 0), "view": -30.0,
				"W": m([at(-0.15, -0.55, 50.0), feet(0.76, Vector2(0.10, 0.30), Vector2(-0.30, -0.30)), bow(15), twist(25),
					grab("l", "forearm_l", 90, -0.2, 0.05), grab("r", "upper_arm_l", 90, 0.2, 0.06)]),
				"L": m([at(0.25), feet(0.82, Vector2(0.42, 0.20), Vector2(-0.35, -0.25)), bow(30), {"lean": 15.0},
					arms({"upper_arm_l": Vector3(60, 40, 0), "upper_arm_r": Vector3(80, 30, 0)})])}
		"kimedashi":
			return {"shift": Vector2(EDGE, 0),
				"W": m([at(-0.34), drive(25, 0.76), grab("l", "upper_arm_r", -90, -0.6, 0.07), grab("r", "upper_arm_l", 90, -0.6, 0.07)]),
				"L": m([opp(0.34), give(12), arms({"upper_arm": Vector3(35, 15, 0), "forearm": Vector3(70, 0, 0)})])}
		"kimetaoshi":
			return {"shift": Vector2(EDGE - 0.15, 0),
				"W": m([at(-0.30), feet(0.62, Vector2(0.35, 0.28), Vector2(-0.45, -0.25)), bow(30), {"lean": 32.0},
					grab("l", "upper_arm_r", -90, -0.6, 0.07), grab("r", "upper_arm_l", 90, -0.6, 0.07)]),
				"L": m([opp(0.42), fall_back(55, 35), {"lift": 0.05}, arms({"upper_arm": Vector3(35, 15, 0), "forearm": Vector3(70, 0, 0)})])}
		"okuridashi":
			return {"shift": Vector2(EDGE, 0), "view": -30.0,
				"W": m([at(-0.40), drive(25, 0.76), grab("l", "chest", 160, 0.3), grab("r", "chest", -160, 0.3)]),
				"L": m([at(0.25), feet(0.84, Vector2(0.45, 0.22), Vector2(-0.15, -0.24)), bow(15), {"lean": 10.0},
					arms({"upper_arm": Vector3(40, 45, 0), "forearm": Vector3(30, 0, 0)})])}
		"okuritaoshi":
			return {"view": -30.0,
				"W": m([at(-0.55), drive(30, 0.72), grab("l", "chest", 160, 0.5), grab("r", "chest", -160, 0.5)]),
				"L": m([at(0.15), fall_fwd(70, 35, 0.6)])}
		"okurinage":
			return {"view": -30.0,
				"W": m([at(-0.50, 0.0, -25.0), feet(0.72, Vector2(0.20, 0.34), Vector2(-0.30, -0.32)), bow(30), twist(-25),
					belt("l", 180, 0.4), belt("r", 150, 0.4)]),
				"L": m([at(0.10, 0.35, -60.0), fall_side(-65), {"lift": 0.05}])}
		"okurigake":
			return {"view": -30.0,
				"W": m([at(-0.45, -0.05), on_left(0.74), bow(30), {"lean": 10.0},
					hook("r", "shin_r", 0, -0.3, 0.08, Vector3(1, 0, -0.5)), grab("l", "chest", 160, 0.3), grab("r", "chest", -150, 0.3)]),
				"L": m([at(0.15), fall_fwd(55, 30), {"lift": 0.1}, j({"thigh_r": Vector3(-35, 0, 0), "shin_r": Vector3(-20, 0, 0)})])}
		"okurihikiotoshi":
			return {"view": -30.0,
				"W": m([at(-0.60), feet(0.74, Vector2(0.05, 0.30), Vector2(-0.40, -0.30)), bow(20), {"lean": -5.0},
					grab("l", "mawashi", 170, 0.4), grab("r", "mawashi", -170, 0.4)]),
				"L": m([at(-0.05), fall_back(60, 40), {"lift": 0.15}])}
		"okuritsuridashi":
			return {"shift": Vector2(EDGE, 0), "view": -30.0,
				"W": m([at(-0.25), feet(0.82, Vector2(0.15, 0.26), Vector2(-0.30, -0.26)), bow(-12, 0.3), {"lean": -4.0},
					grab("l", "mawashi", 150, 0.0), grab("r", "mawashi", -150, 0.0)]),
				"L": m([at(0.18), dangle(0.28), {"lean": -10.0}, arms({"upper_arm": Vector3(60, 50, 0), "forearm": Vector3(40, 0, 0)})])}
		"okuritsuriotoshi":
			return {"view": -30.0,
				"W": m([at(-0.35), feet(0.70, Vector2(0.25, 0.30), Vector2(-0.30, -0.30)), bow(35),
					grab("l", "mawashi", 150, 0.0), grab("r", "mawashi", -150, 0.0)]),
				"L": m([at(0.20), fall_fwd(55, 50, 0.55), {"lift": 0.12}])}
		"sokubiotoshi":
			return {"view": -30.0,
				"W": m([at(-0.55, -0.35, 35.0), feet(0.78, Vector2(0.10, 0.32), Vector2(-0.35, -0.30)), bow(25), twist(10),
					grab("l", "head", 180, -0.2, 0.03), grab("r", "chest", 150, 0.8, 0.03)]),
				"L": m([at(-0.10, 0.0, 170.0), fall_fwd(78, 35, 0.6)])}
		"tsuridashi":
			return {"shift": Vector2(EDGE, 0),
				"W": m([at(-0.30), feet(0.82, Vector2(0.15, 0.26), Vector2(-0.30, -0.26)), bow(-12, 0.3), {"lean": -4.0},
					belt("l", 120, 0.0), belt("r", 120, 0.0)]),
				"L": m([opp(0.26), dangle(0.28), {"lean": 18.0}, bow(10), arms({"upper_arm": Vector3(40, 40, 0), "forearm": Vector3(40, 0, 0)})])}
		"tsuriotoshi":
			return {
				"W": m([at(-0.35), feet(0.62, Vector2(0.30, 0.30), Vector2(-0.35, -0.28)), bow(45), {"lean": 15.0},
					belt("l", 120, -0.2), belt("r", 120, -0.2)]),
				"L": m([opp(0.30), fall_back(45, 25), {"lift": 0.10}])}
		"ushiromotare":
			return {"shift": Vector2(EDGE - 0.1, 0), "view": -20.0, "first": "W",
				"W": m([at(0.0, 0.0, 180.0), feet(0.80, Vector2(0.10, 0.28), Vector2(-0.35, -0.28)), bow(-15, 0.4), {"lean": -12.0},
					arms({"upper_arm": Vector3(20, 25, 0), "forearm": Vector3(60, 0, 0)})]),
				"L": m([at(0.50, 0.0, 180.0), give(18), grab("l", "mawashi", 160, 0.3), grab("r", "mawashi", -160, 0.3)])}
		"utchari":
			return {"shift": Vector2(EDGE - 0.05, 0), "view": -20.0,
				"W": m([at(0.05, 0.0, -24.0), feet(0.80, Vector2(0.10, 0.28), Vector2(-0.20, -0.28)), bow(-30, 0.4), {"lean": -15.0}, twist(-20),
					belt("l", 140, 0.0), belt("r", 140, 0.0)]),
				"L": m([at(0.55, 0.22, 156.0), dangle(0.32), {"lean": 25.0}, belt("l", 120, 0.4), belt("r", 120, 0.4)])}
		"waridashi":
			return {"shift": Vector2(EDGE, 0), "view": 20.0,
				"W": m([at(-0.30, 0.10), drive(25, 0.76), belt("l", 90, 0.3), grab("r", "upper_arm_l", 90, 0.2, 0.06)]),
				"L": m([at(0.30, 0.05, 130.0), feet(0.82, Vector2(0.10, 0.36), Vector2(-0.05, -0.40)), bow(10), {"roll": 12.0},
					arms({"upper_arm": Vector3(30, 40, 0)})])}
		"yobimodoshi":
			return {"view": -35.0,
				"W": m([at(-0.35, -0.05, -45.0), feet(0.70, Vector2(0.20, 0.36), Vector2(-0.30, -0.32)), bow(30), twist(-30),
					belt("r", 110, 0.0), grab("l", "chest", -30, 0.2)]),
				"L": m([at(0.15, 0.50, -160.0), fall_side(-75), {"lift": 0.10}])}

		# ---------------------------------------------- non-techniques
		"fumidashi":
			return {"shift": Vector2(EDGE, 0),
				"W": m([at(-0.90), ready(0.80)]),
				"L": m([opp(0.30), feet(0.86, Vector2(0.10, 0.24), Vector2(-0.45, -0.24)), bow(-10, 0.4),
					arms({"upper_arm_l": Vector3(110, 50, 0), "upper_arm_r": Vector3(60, 70, 0), "forearm": Vector3(30, 0, 0)})])}
		"isamiashi":
			return {"shift": Vector2(EDGE, 0), "first": "W",
				"W": m([at(0.30, 0.0, 180.0), give(16, 0.86), grab("l", "mawashi", -80, 0.4), grab("r", "mawashi", 80, 0.4)]),
				"L": m([at(-0.20), feet(0.66, Vector2(0.75, -0.30), Vector2(-0.40, 0.26)), bow(35), {"lean": 10.0},
					belt("l", 140, 0.2), belt("r", 140, 0.2)])}
		"koshikudake":
			return {
				"W": m([at(-0.70), ready(0.80), arms({"upper_arm": Vector3(40, 15, 0), "forearm": Vector3(50, 0, 0)})]),
				"L": m([opp(0.35), fall_back(55, 35), {"lift": 0.12}])}
		"tsukihiza":
			return {
				"W": m([at(-0.70), ready(0.80), arms({"upper_arm": Vector3(40, 15, 0), "forearm": Vector3(50, 0, 0)})]),
				"L": m([opp(0.40), kneel("l"), bow(25), {"lean": 10.0}, arms({"upper_arm": Vector3(40, 30, 0), "forearm": Vector3(40, 0, 0)})])}
		"tsukite":
			return {
				"W": m([at(-1.05, -0.15, 20.0), ready(0.80), arms({"upper_arm": Vector3(40, 15, 0), "forearm": Vector3(50, 0, 0)})]),
				"L": m([opp(0.35, 0.05), feet(0.60, Vector2(0.30, 0.28), Vector2(-0.35, -0.26)), bow(40), {"lean": 35.0},
					hand_clay("l", 0.75, 0.25), arms({"upper_arm_r": Vector3(60, 30, 0)})])}
		# ---------------------------------------------- rulings (no kimarite: the kimarite deck's own cards)
		# a draw on time: both still up, squared off and spent, hands on their knees
		"hikiwake":
			return {"view": 0.0,
				"W": m([at(-0.70), ready(0.78, 0.30), {"lean": 12.0},
					arms({"upper_arm": Vector3(55, 12, 0), "forearm": Vector3(15, 0, 0)})]),
				"L": m([opp(0.70), ready(0.78, 0.30), {"lean": 12.0},
					arms({"upper_arm": Vector3(55, 12, 0), "forearm": Vector3(15, 0, 0)})])}
		# both lost in the same step: going down together at the edge, the winner (east) forward, the loser back
		"dotai":
			return {"shift": Vector2(EDGE - 0.35, 0),
				"W": m([at(-0.30), fall_fwd(55, 45, 0.70), grab("l", "chest", -30, 0.2), grab("r", "chest", 30, 0.2)]),
				"L": m([opp(0.45), fall_back(50, 40), {"lift": 0.05}])}
		# the foul: the loser (the fouler) lands a closed fist on the winner's face, who reels back
		"hansoku":
			return {"first": "W",
				"W": m([at(-0.55), give(22, 0.84), twist(-15),
					arms({"upper_arm": Vector3(50, 40, 0), "forearm": Vector3(70, 0, 0)})]),
				"L": m([opp(0.30), drive(25, 0.80), grab("r", "head", 0, 0.0, 0.0),
					arms({"upper_arm_l": Vector3(40, 15, 0), "forearm_l": Vector3(90, 0, 0)})])}
	return {}


