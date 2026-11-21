// The calm sea's top (calm_sea.gdshaderinc has it all). Drawn with the
// transparent things, after the opaque ones, to read the depth behind it:
// what's under the water shows through as a light silhouette. It still writes
// depth, and draws first among the transparent (calm_sea.gd's render_priority).
shader_type spatial;
render_mode cull_back, specular_disabled, depth_draw_always;
#define SEA_TOP
#include "res://venues/calm_sea.gdshaderinc"
