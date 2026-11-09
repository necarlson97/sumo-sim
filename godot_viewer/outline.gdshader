// Soft ink outline (inverted hull), drawn as a next pass behind toon.gdshader.
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled;

uniform vec3 color : source_color = vec3(0.25, 0.24, 0.32);
uniform float width = 0.007;

void vertex() {
	VERTEX += NORMAL * width;
}

void fragment() {
	ALBEDO = color;
}
