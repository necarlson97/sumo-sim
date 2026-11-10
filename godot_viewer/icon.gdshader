// Event icons (event_icons.gd): camera-facing stickers drawn over everything.
// `spin` turns one in the view plane (radians, about the quad's origin, which
// the mesh's offset sets as its anchor); `mirror` flips it left-right first.
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_disabled, shadows_disabled;
#include "res://icon.gdshaderinc"

instance uniform float mirror = 1.0;   // -1 flips the art left-right (before the spin)

void vertex() {
	vec2 v = VERTEX.xy * vec2(mirror, 1.0);
	VERTEX.xy = vec2(v.x * cos(spin) - v.y * sin(spin), v.x * sin(spin) + v.y * cos(spin));
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
	MODELVIEW_MATRIX = MODELVIEW_MATRIX * mat4(
		vec4(length(MODEL_MATRIX[0].xyz), 0.0, 0.0, 0.0),
		vec4(0.0, length(MODEL_MATRIX[1].xyz), 0.0, 0.0),
		vec4(0.0, 0.0, length(MODEL_MATRIX[2].xyz), 0.0),
		vec4(0.0, 0.0, 0.0, 1.0));
	MODELVIEW_NORMAL_MATRIX = mat3(MODELVIEW_MATRIX);
}

void fragment() {
	icon_fragment(UV, ALBEDO, ALPHA);
}
