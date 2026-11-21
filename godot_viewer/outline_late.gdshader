// (Style.toon with `body`; --outline-over=0 leaves it out.) A body part's ink outline
// drawn again after its own face art (face.gd's layers draw at priorities 0..),
// only where that art is (its patch marks the stencil, face_art.gdshader), so
// the head's line runs over the eyes and mouth at its edge instead of under
// them. Depth tested against the opaque scene as outline.gdshader is, so only
// the head's own line (or a body in front of it) lands there.
shader_type spatial;
render_mode unshaded, cull_front, depth_draw_never, shadows_disabled;
stencil_mode read, compare_equal, 61;     // face_art.gdshader's ref

#include "res://skin.gdshaderinc"

uniform vec3 color : source_color = vec3(0.25, 0.24, 0.32);
uniform float width = 0.010;
instance uniform vec3 glow_tint : source_color = vec3(0.98, 0.97, 0.95);
instance uniform float glow = 0.0;

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
	VERTEX += NORMAL * width;
}

void fragment() {
	ALBEDO = mix(color, glow_tint, glow);
	ALPHA = 1.0;
}
