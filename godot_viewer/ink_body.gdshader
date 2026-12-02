// A wrestler part in the ink view (ink_view.gd): only an occluder, hiding the hull lines
// behind it as the drawn body does, writing 0 (no ink).
shader_type spatial;
render_mode unshaded, shadows_disabled, fog_disabled;

#include "res://skin.gdshaderinc"

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);     // the drawn body's shape (skin.gd)
}

void fragment() {
	ALBEDO = vec3(0.0);
}
