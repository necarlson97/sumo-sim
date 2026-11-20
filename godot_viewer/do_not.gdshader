// The do-not sign's ring and bar (do_not.gd), drawn here rather than from art so
// their thickness can be tuned: a camera-facing sticker like icon.gdshader (drawn
// over everything), a flat `tint`, no outline. Edges are crisp, antialiased over
// one pixel. Sizes are shares of the sign's radius (the quad's half width).
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_disabled, shadows_disabled;

instance uniform vec4 tint : source_color = vec4(1.0, 0.373, 0.29, 1.0);
instance uniform float fade = 1.0;
instance uniform float ring_width = 0.26;   // the ring, inward from the edge
instance uniform float bar_width = 0.26;    // the bar across it, top left to bottom right

void vertex() {
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
	MODELVIEW_MATRIX = MODELVIEW_MATRIX * mat4(
		vec4(length(MODEL_MATRIX[0].xyz), 0.0, 0.0, 0.0),
		vec4(0.0, length(MODEL_MATRIX[1].xyz), 0.0, 0.0),
		vec4(0.0, 0.0, length(MODEL_MATRIX[2].xyz), 0.0),
		vec4(0.0, 0.0, 0.0, 1.0));
	MODELVIEW_NORMAL_MATRIX = mat3(MODELVIEW_MATRIX);
}

void fragment() {
	vec2 p = (UV - 0.5) * 2.0;                  // -1..1 across the sign, y down
	float r = length(p);
	// signed distances, < 0 inside
	float ring = abs(r - (1.0 - 0.5 * ring_width)) - 0.5 * ring_width;
	float bar = max(abs(dot(p, vec2(0.70710678, -0.70710678))) - 0.5 * bar_width, r - 1.0);
	float d = min(ring, bar);
	float aa = max(fwidth(d), 1e-5);
	ALBEDO = tint.rgb;
	ALPHA = (1.0 - smoothstep(-0.5 * aa, 0.5 * aa, d)) * fade;
}
