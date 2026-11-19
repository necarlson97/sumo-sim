extends "res://announcer_stage.gd"
## The makuuchi dohyo-iri as a set: `[scene: dohyo_iri] [load: makuuchi_dohyo_iri]`
## puts the ceremony (makuuchi_dohyo_iri.gd, a show in this world: its dohyo,
## wrestlers and orbiting camera, which is cam_show) on the Show node, with the
## announcer down on the floor beside the dohyo.



## The dohyo's foot (the show brings its own dohyo, not a replay's).
func floor_y() -> float:
	return -DohyoShape.value("clay_height")
