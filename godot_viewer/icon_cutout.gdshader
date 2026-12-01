// An icon card that is solid, not blended (icon_decal.gdshader's look, alpha cut at
// half): drawn with the opaque geometry and writing depth, so later passes (the
// bodies' outlines) sort against it properly. For props held in front of bodies
// (interview.gd's mic).
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;
#include "res://icon.gdshaderinc"

void fragment() {
	icon_fragment(UV, ALBEDO, ALPHA);
	ALPHA_SCISSOR_THRESHOLD = 0.5;
}
