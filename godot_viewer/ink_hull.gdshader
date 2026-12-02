// A wrestler part's ink hull in the ink view (ink_view.gd): outline.gdshader's inflated
// back faces, but writing a code instead of a colour, so the opening pass
// (ink_open.comp) can tell ink from body from background after MSAA has blended them:
// R its line colour's palette index ((idx + 1) / 32), G 1 (coverage), B R squared (where
// two lines' colours blend, the squares' spread shows it: ink_open.comp). Bodies in
// that view write 0 (ink_body.gdshader), the background is 0: after the resolve G is
// the pixel's ink coverage and R / G its index.
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled, fog_disabled;
// marked like the bodies (ink_body.gdshader): a seam (ink_seam.gdshader) draws only where
// the hull itself is hidden, at the clay, never over the hull's own line (a part's hull
// in front of another part left that part unmarked, and the seam read the hull as a
// surface it touched: the tapers came back as seams)
stencil_mode write, compare_always, 60;

#include "res://skin.gdshaderinc"

uniform float width = 0.010;
instance uniform float index : instance_index(15) = 0.0;     // per dup (ink_view.gd): its palette slot

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);     // riding the skin as the drawn body does (skin.gd)
	VERTEX += NORMAL * width;
}

void fragment() {
	float i = (index + 1.0) / 32.0;
	ALBEDO = vec3(i, 1.0, i * i);
}
