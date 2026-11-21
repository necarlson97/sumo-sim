// The calm sea's underside, Snell's window (calm_sea.gdshaderinc has it all):
// opaque, so the underwater pass (underwater.gdshader) sees it.
shader_type spatial;
render_mode cull_front, specular_disabled;
#include "res://venues/calm_sea.gdshaderinc"
