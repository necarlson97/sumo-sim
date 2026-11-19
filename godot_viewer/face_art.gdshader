// Face art (face.gd): an eye or mouth picture on a patch bent round the head,
// flat ink like the UI. It includes skin.gdshaderinc so it dents, rings and
// pulls with the head's skin beneath it (skin.gd finds it under the head part).
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled;
#include "res://skin.gdshaderinc"

uniform sampler2D art : source_color, filter_linear_mipmap_anisotropic;

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
}

void fragment() {
	vec4 c = texture(art, UV);
	ALBEDO = c.rgb;
	ALPHA = c.a;
}
