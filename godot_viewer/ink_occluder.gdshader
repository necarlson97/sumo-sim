// The dohyo (mound, bales, floor) in the ink view (ink_view.gd): depth only, writing 0
// (no ink), so the hulls are hidden where the clay stands in front, as in the main view,
// and the seam lines (ink_seam.gdshader) find the clay's surface in the ink view's depth.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, fog_disabled;

void fragment() {
	ALBEDO = vec3(0.0);
}
