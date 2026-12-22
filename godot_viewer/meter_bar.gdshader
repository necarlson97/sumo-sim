// A small progress bar facing the camera (carry_marks.gd's drop meter): a capsule in ink round a paper
// track, filled from the left to `fill` in `fill_color`, and a dotted ink line across it at `mark` (< 0: none;
// weight_gauge.gd's belly bar). Drawn on a QuadMesh of `size` m; crisp edges.
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_disabled, blend_mix, shadows_disabled;

uniform vec2 size = vec2(0.32, 0.03);    // m, the quad's
uniform float border = 0.006;            // m of ink
uniform float fill : hint_range(0.0, 1.0) = 0.0;
uniform vec4 fill_color : source_color = vec4(0.6, 0.85, 0.7, 1.0);
uniform float mark = -1.0;
uniform float mark_w = 0.006;            // m, the mark line's width
uniform float mark_dot = 0.011;          // m, its dots' period
uniform vec4 ink : source_color = vec4(0.2, 0.2, 0.25, 1.0);
uniform vec4 paper : source_color = vec4(0.97, 0.95, 0.9, 1.0);

void vertex() {
	// billboard: the quad's own x / y along the camera's
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
}

float capsule(vec2 p, vec2 half_size) {
	float r = half_size.y;
	vec2 q = vec2(max(abs(p.x) - (half_size.x - r), 0.0), p.y);
	return length(q) - r;
}

void fragment() {
	vec2 h = 0.5 * size;
	vec2 p = (UV - 0.5) * size;
	p.y = -p.y;
	float d = capsule(p, h);
	float aa = max(fwidth(d), 1e-5);
	float cover = clamp(0.5 - d / aa, 0.0, 1.0);
	float inner = clamp(0.5 - (d + border) / aa, 0.0, 1.0);
	// the fill's edge: a straight cut at fill, inside the track
	float x = p.x + h.x - border;
	float span = size.x - 2.0 * border;
	float fx = clamp(0.5 - (x - fill * span) / max(fwidth(x), 1e-5), 0.0, 1.0);
	vec3 track = mix(paper.rgb, fill_color.rgb, fx * step(1e-4, fill));
	if (mark >= 0.0) {
		float mw = max(fwidth(x), 1e-5);
		float line = clamp(0.5 - (abs(x - mark * span) - 0.5 * mark_w) / mw, 0.0, 1.0);
		track = mix(track, ink.rgb, line * step(0.5, fract(p.y / mark_dot + 0.25)));
	}
	ALBEDO = mix(ink.rgb, track, inner);
	ALPHA = cover;
}
