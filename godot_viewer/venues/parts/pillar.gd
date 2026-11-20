@tool
extends "res://venues/venue_part.gd"
## A thick round pillar standing on this node's origin: a stone plinth, the
## shaft wrapped in cloth (`cloth` role) between two corded bands (`cord`), and
## a square capital block under whatever it holds up.

@export var radius := 0.45:
	set(v):
		radius = v
		changed()
@export var height := 5.6:
	set(v):
		height = v
		changed()
@export var shaft := "wood":
	set(v):
		shaft = v
		changed()
@export var cloth := "base":
	set(v):
		cloth = v
		changed()
@export var cord := "gold":
	set(v):
		cord = v
		changed()
@export var plinth := "deep":
	set(v):
		plinth = v
		changed()
@export var wrap := Vector2(0.9, 0.82):     # the cloth from this height to this share of the pillar
	set(v):
		wrap = v
		changed()


func _make(v: Node) -> void:
	var r := radius
	var h := height
	put_lathe(v, VenueMesh.cylinder_profile(r * 1.38, 0.0, 0.32, 0.06), plinth, Transform3D.IDENTITY, 0.016)
	put_lathe(v, VenueMesh.cylinder_profile(r * 1.2, 0.30, 0.42, 0.04), plinth, Transform3D.IDENTITY, 0.014)
	put_lathe(v, VenueMesh.cylinder_profile(r, 0.4, h - 0.25, 0.02), shaft, Transform3D.IDENTITY, 0.016)
	var y0 := wrap.x
	var y1 := h * wrap.y
	# the cloth: a sleeve a little proud of the shaft, gathered in at each band
	var sleeve := PackedVector2Array([Vector2(0, y0), Vector2(r * 1.04, y0)])
	for k in 9:
		var s := float(k) / 8.0
		sleeve.append(Vector2(r * (1.06 + 0.025 * sin(PI * s)), lerpf(y0 + 0.05, y1 - 0.05, s)))
	sleeve.append(Vector2(r * 1.04, y1))
	sleeve.append(Vector2(0, y1))
	put_lathe(v, sleeve, cloth, Transform3D.IDENTITY, 0.016)
	for y in [y0, y1, lerpf(y0, y1, 0.5)]:
		put_lathe(v, VenueMesh.cylinder_profile(r * 1.11, y - 0.06, y + 0.06, 0.05), cord, Transform3D.IDENTITY, 0.012)
	# capital: a square block, then a wider bearing block
	put_box(v, Vector3(r * 2.3, 0.22, r * 2.3), shaft, Transform3D(Basis(), Vector3(0, h - 0.3, 0)), 0.04, 0.016)
	put_box(v, Vector3(r * 2.9, 0.2, r * 2.9), plinth, Transform3D(Basis(), Vector3(0, h - 0.1, 0)), 0.04, 0.016)
	var c := CylinderShape3D.new()
	c.radius = r * 1.38
	c.height = h
	collide([c], [Transform3D(Basis(), Vector3(0, h * 0.5, 0))])
