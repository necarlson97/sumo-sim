// The dohyo's clay (dohyo.gdshaderinc) on any face: walls, ceilings and floors of a
// training room (venues/parts/training_room.gd), each face mapped along its own
// world axis (DOHYO_FACE_P), the clay's patches, grit and pebbles alone (no mound,
// sand, lines or spill). `clay` / `clay_dark` and the grain settings as the dohyo's.
shader_type spatial;
render_mode specular_disabled;
#define DOHYO_FACE_P
#include "res://dohyo.gdshaderinc"
