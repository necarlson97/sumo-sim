// icon_decal.gdshader's art again with no depth test, faint (`xray`): a next pass showing what bodies in
// front hide of a floor icon (carry_marks.gd's capture feet under A's legs).
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, depth_test_disabled;
#include "res://icon.gdshaderinc"

uniform float xray = 0.6;

void fragment() {
	icon_fragment(UV, ALBEDO, ALPHA);
	ALPHA *= xray;
}
