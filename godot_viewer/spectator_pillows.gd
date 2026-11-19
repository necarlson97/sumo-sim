extends RefCounted
## Where spectators can sit: cushions (zabuton) round a venue, each one that
## may or may not get a spectator (spectator_seater.gd decides), plus the five
## shimpan (judges') cushions. Only the dohyo for now; other venues get their
## own function here returning the same shape.
##
## Compass (the world's): north -Z (shomen), south +Z, east +X, west -X; the
## shikiri lines run across X, so the wrestlers come from east and west.
##
## A pillow: {"at": Vector3 (its top, where the spectator's y = 0 is), "yaw":
## radians (Basis(UP, yaw) turns a spectator's +Z forward to face the ring),
## "score": m (how far back it is, plus a little for being off the middle of its
## face: the seater fills low scores first), "group": int (masu boxes share one,
## single rows each their own), "kind": "row" | "masu"}.

const DohyoShape = preload("res://dohyo_shape.gd")

const CUSHION := Vector3(0.56, 0.07, 0.56)   # m, as drawn (crowd.gd)
const SHIMPAN_GAP := 0.6        # m from the mound's foot to the judges' cushions
const FIRST_ROW := 1.35         # m from the mound's foot to the first spectator row
const ROWS := 3                 # single-cushion rows (sunakaburi) ...
const ROW_GAP := 0.85           # ... this far apart ...
const SEAT_GAP := 0.72          # ... cushions this far apart along them
const MASU_RINGS := 1           # then rings of masu boxes (four cushions each) ...
const MASU := 1.45              # ... this big
const MASU_FIRST := 0.5         # m past the last row to the first box's near edge
const CORNER := 0.6             # m kept clear at each row's ends (the diagonal aisles)
const AISLE := 0.85             # m half-width of the hanamichi, the wrestlers' aisles through east and west
const OFF_MIDDLE := 0.08        # score per m off the middle of the face

const FACES := {"north": [Vector3(0, 0, -1), 0.0], "south": [Vector3(0, 0, 1), PI],
	"east": [Vector3(1, 0, 0), -PI / 2.0], "west": [Vector3(-1, 0, 0), PI / 2.0]}


## The dohyo's seats. `floor_y`: the floor's height (the mound's foot; 0 on the
## flat stages). Returns {"pillows": [...], "shimpan": [...]} (the shimpan's
## have a "name" too: north, east, west, south_e, south_w).
static func dohyo(floor_y: float) -> Dictionary:
	var base := DohyoShape.value("clay_base_half")
	var top_y := floor_y + CUSHION.y
	var pillows: Array = []
	var group := 0
	for f in FACES:
		var out: Vector3 = FACES[f][0]
		var along := Vector3(-out.z, 0, out.x)
		var yaw: float = FACES[f][1]
		var aisle: bool = f in ["east", "west"]
		for r in ROWS:
			var d := base + FIRST_ROW + r * ROW_GAP
			var half := d - CORNER
			var n := int(floor(2.0 * half / SEAT_GAP)) + 1
			var span := (n - 1) * SEAT_GAP
			for i in n:
				var u := -span * 0.5 + i * SEAT_GAP
				if aisle and absf(u) < AISLE:
					continue
				pillows.append({"at": out * d + along * u + Vector3(0, top_y, 0), "yaw": yaw,
					"score": d - base + OFF_MIDDLE * absf(u), "group": group, "kind": "row"})
				group += 1
		for m in MASU_RINGS:
			var near := base + FIRST_ROW + (ROWS - 1) * ROW_GAP + MASU_FIRST + m * MASU
			var d := near + MASU * 0.5
			var half := d - CORNER
			var n := int(floor(2.0 * half / MASU))
			var span := (n - 1) * MASU
			for i in n:
				var u := -span * 0.5 + i * MASU
				if aisle and absf(u) < AISLE + MASU * 0.5:
					continue
				for k in 4:
					var off := Vector2((k % 2 - 0.5) * MASU * 0.5, (k / 2 - 0.5) * MASU * 0.5)
					pillows.append({"at": out * (d + off.y) + along * (u + off.x) + Vector3(0, top_y, 0), "yaw": yaw,
						"score": d - base + OFF_MIDDLE * absf(u), "group": group, "kind": "masu"})
				group += 1
	var s := base + SHIMPAN_GAP
	var shimpan: Array = []
	for e in [["north", Vector3(0, 0, -s)], ["east", Vector3(s, 0, -1.4)], ["west", Vector3(-s, 0, -1.4)],
			["south_e", Vector3(1.3, 0, s)], ["south_w", Vector3(-1.3, 0, s)]]:
		var at: Vector3 = e[1]
		var face := "north" if at.z <= -s + 1e-3 else ("south" if at.z >= s - 1e-3 else ("east" if at.x > 0.0 else "west"))
		shimpan.append({"at": at + Vector3(0, top_y, 0), "yaw": FACES[face][1], "name": e[0]})
	return {"pillows": pillows, "shimpan": shimpan}
