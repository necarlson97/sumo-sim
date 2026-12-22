// The gyoji's gunbai: icon_decal.gdshader's look, blended (its edge stays smooth), drawn
// before the ink lines (gyoji.gd: priority 7, the composite's 8, after the face art's
// 0..2) with its depth (gunbai_depth.gdshader, its next pass) written where the art is
// solid: the eyes and lines behind it stay behind it, the lines' soft edge blends over it
// rather than over what lay behind it, and a line passing behind its soft rim still shows
// there (a depth written over the rim too hid it, leaving the background in a fringe).
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, depth_draw_never;
#include "res://gunbai.gdshaderinc"

// The rank's tassel colours (gyoji_dress.gd gunbai_rim, after real gyoji's: purple, purple
// and white, red, red and white): the art's outline in the rim's colours in place of its
// paper one (rim_out 1), or a band rim_w wide just inside the edge (rim_out 0); the
// handle wholly rim_color, as the cord wrapped round it. rim_w 0: no rim. A second
// colour (rim_alt) splits the rim by rim_split: 0 dashes radiating from the blade's
// middle, 1 dashes along the contour (rim_dash: the art's outline phase, baked by
// GyojiDress.gunbai_dashes, cos / sin of it in r / g), 2 the left half one colour
// and the right the other. Every edge here is a pixel wide (crisp).
instance uniform vec4 rim_color : source_color = vec4(1.0);
instance uniform vec4 rim_alt : source_color = vec4(1.0);
instance uniform float rim_w = 0.0;          // art uv, the inside band's width
instance uniform float rim_out = 0.0;
instance uniform float rim_split = 2.0;
uniform sampler2D rim_dash : filter_linear, repeat_disable;
const float HANDLE_Y = 0.57;                 // art uv: below this the handle (assets/icons/gunbai.png)
const vec2 BLADE_C = vec2(0.5, 0.33);        // art uv: the blade's middle, the radial dashes' centre
const float DASHES = 14.0;                   // radial dashes round

// Coverage (0..1, a pixel wide) of where `f` > 0.
float crisp(float f) {
	return clamp(0.5 + f / max(fwidth(f), 1e-5), 0.0, 1.0);
}

void fragment() {
	icon_fragment(UV, ALBEDO, ALPHA);
	if (rim_w > 0.0) {
		vec2 art = (UV - 0.5) * (1.0 + 2.0 * pad) + 0.5;
		vec4 a = icon_art(UV);
		float inside = a.a;
		float white = smoothstep(0.8, 0.95, dot(a.rgb, vec3(0.333)) / max(a.a, 0.001));
		vec3 middle = mix(tint.rgb, outline_color, white);
		// which of the two colours
		float alt;
		if (rim_split > 1.5) {
			alt = crisp(art.x - 0.5);
		} else if (rim_split > 0.5) {
			alt = crisp(texture(rim_dash, art).g * 2.0 - 1.0);
		} else {
			vec2 d = art - BLADE_C;
			alt = crisp(sin(atan(d.y, d.x) * DASHES));
		}
		vec3 rc = mix(rim_color.rgb, rim_alt.rgb, alt);
		float handle = crisp(art.y - HANDLE_Y);
		if (rim_out > 0.5) {
			// the outline ring is rim, the art its middle: one blend at the art's edge, no paper between
			ALBEDO = mix(rc, mix(middle, rim_color.rgb, handle), inside);
		} else {
			float edge = 1.0;
			for (int i = 0; i < 12; i++) {
				float ang = float(i) * TAU / 12.0;
				edge = min(edge, icon_art(UV + rim_w / (1.0 + 2.0 * pad) * vec2(cos(ang), sin(ang))).a);
			}
			float band = clamp(inside - edge, 0.0, 1.0);
			ALBEDO = mix(ALBEDO, rc, band * (1.0 - handle));
			ALBEDO = mix(ALBEDO, rim_color.rgb, handle * inside);
		}
	}
	DEPTH = gunbai_depth(UV, VERTEX, PROJECTION_MATRIX);
}
