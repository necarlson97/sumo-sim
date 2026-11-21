// A body part's mark in the stencil (Style.toon with `body`), for
// outline_through.gdshader: drawn after everything opaque, so it marks only the
// pixels where the body is what's seen (not a sunk part under the clay, as the
// opaque passes' depth prepass would). Writes nothing else.
shader_type spatial;
render_mode unshaded, cull_back, depth_draw_never, shadows_disabled;
stencil_mode write, compare_always, 60;     // outline_through.gdshader's ref

#include "res://skin.gdshaderinc"

// m it is pulled toward the camera along each vertex's own view ray, so it wins the
// depth test against the body itself while covering exactly the body's pixels (a
// lift along the normal widened it, marking a sliver of clay round a sunk part as
// body, where outline_through.gdshader's line then left a gap). Only enough to beat
// rounding against the body's own depth: more lets a foot's underside, resting
// within it of the clay round the contact, mark a pixel row of clay
const float PULL = 0.00002;

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
	vec4 v = MODELVIEW_MATRIX * vec4(VERTEX, 1.0);
	if (PROJECTION_MATRIX[3][3] > 0.5) {
		v.z += PULL;     // orthographic: every view ray runs along -z
	} else {
		float d = length(v.xyz);
		v.xyz *= max(d - PULL, 0.5 * d) / d;
	}
	POSITION = PROJECTION_MATRIX * v;
}

void fragment() {
	ALBEDO = vec3(0.0);
	ALPHA = 0.0;
}
