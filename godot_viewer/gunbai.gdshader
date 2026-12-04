// The gyoji's gunbai: icon_decal.gdshader's look, blended (its edge stays smooth), drawn
// before the ink lines (gyoji.gd: priority 7, the composite's 8, after the face art's
// 0..2) with its depth (gunbai_depth.gdshader, its next pass) written where the art is
// solid: the eyes and lines behind it stay behind it, the lines' soft edge blends over it
// rather than over what lay behind it, and a line passing behind its soft rim still shows
// there (a depth written over the rim too hid it, leaving the background in a fringe).
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, depth_draw_never;
#include "res://gunbai.gdshaderinc"

void fragment() {
	icon_fragment(UV, ALBEDO, ALPHA);
	DEPTH = gunbai_depth(UV, VERTEX, PROJECTION_MATRIX);
}
