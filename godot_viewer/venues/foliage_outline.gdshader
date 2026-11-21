// The ink outline (inverted hull, as outline.gdshader) for swaying meshes
// (foliage.gdshader's next pass): moved by the same forest.gdshaderinc, so it
// stays wrapped round the canopy clumps and trunks as they sway.
shader_type spatial;
render_mode world_vertex_coords, unshaded, cull_front, shadows_disabled;
#include "res://venues/forest.gdshaderinc"

uniform vec3 color : source_color = vec3(0.25, 0.24, 0.32);
uniform float width = 0.012;

void vertex() {
	VERTEX += forest_offset(VERTEX, COLOR) + NORMAL * width;
}

void fragment() {
	ALBEDO = color;
}
