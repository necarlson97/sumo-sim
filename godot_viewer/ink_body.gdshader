// A wrestler part in the ink view (ink_view.gd): only an occluder, hiding the hull lines
// behind it as the drawn body does, writing 0 (no ink), and marking the stencil as
// body_mark.gdshader does in the main view, so no seam line (ink_seam.gdshader) paints
// over a body.
shader_type spatial;
render_mode unshaded, shadows_disabled, fog_disabled;
stencil_mode write, compare_always, 60;

#include "res://skin.gdshaderinc"

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);     // the drawn body's shape (skin.gd)
}

void fragment() {
	ALBEDO = vec3(0.0);
}
