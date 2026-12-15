// Behind an inked body in the main view (ink_view.gd puts a copy of each part there): its hull, `back_px`
// screen pixels out, in its line colour, drawn only where the ink view has a line
// (`ink_out`, its ink view's ink_fx.gd out_tex: one material per ink view, so each view's own). At a line's inner edge the body's
// anti-aliased edge pixels otherwise blended with whatever lay behind the body (the pale
// background, mostly), and the composite's partial cover over them showed it: a pale
// hairline between body and line. With this, those pixels blend body with line.
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled, fog_disabled;

#include "res://skin.gdshaderinc"

uniform sampler2D ink_out;
uniform float ink_view_h = 1080.0;     // px: the view's height (ink_view.gd; VIEWPORT_SIZE reads 0 in vertex() here)
instance uniform vec3 color : source_color = vec3(0.2);     // the part's line colour
uniform float back_px = 1.5;

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);     // riding the skin as the drawn body does (skin.gd)
	float z = PROJECTION_MATRIX[3][3] > 0.5 ? 1.0 : -(MODELVIEW_MATRIX * vec4(VERTEX, 1.0)).z;     // (orthographic: no depth scaling)
	VERTEX += NORMAL * back_px * z * 2.0 / (abs(PROJECTION_MATRIX[1][1]) * max(ink_view_h, 1.0));     // ([1][1] is negative: Vulkan's y)
}

void fragment() {
	ivec2 size = textureSize(ink_out, 0);
	ivec2 ii = clamp(ivec2(FRAGCOORD.xy / VIEWPORT_SIZE * vec2(size)), ivec2(0), size - 1);
	vec4 o = texelFetch(ink_out, ii, 0);
	if (o.y <= 0.0 || o.x < 0.0) {
		discard;
	}
	ALBEDO = color;
}
