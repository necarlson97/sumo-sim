// Face art (face.gd): an eye or mouth picture on a patch bent round the head,
// flat ink like the UI. It includes skin.gdshaderinc so it dents, rings and
// pulls with the head's skin beneath it (skin.gd finds it under the head part).
// It marks its patch in the stencil (ref 61) for outline_late.gdshader, which
// draws the head's outline over it.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled;
stencil_mode write, compare_always, 61;
#include "res://skin.gdshaderinc"

uniform sampler2D art : source_color, filter_linear_mipmap_anisotropic;
// what the art's black becomes (face.gd tint(): a dark shade of the wearer's skin);
// the art is greyscale, so white stays white and the grey edges blend between
uniform vec3 ink : source_color = vec3(0.0);

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
}

void fragment() {
	vec4 c = texture(art, UV);
	ALBEDO = mix(ink, vec3(1.0), c.rgb);
	ALPHA = c.a;
}
