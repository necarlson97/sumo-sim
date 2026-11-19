// A hand popping off its hold (event_icons.gd "pop"): a thin camera-facing
// circle, tinted, with a hairline of paper either side so it reads on a body of
// the same colour. The quad is scaled as the ring grows; `width` is the line's
// half width as a share of the quad's radius (kept thin as it grows), `fade` its
// opacity. In the scene (depth tested), so bodies in front hide it.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

uniform vec3 paper : source_color = vec3(0.98, 0.97, 0.95);
instance uniform vec4 tint : source_color = vec4(1.0);
instance uniform float width = 0.05;
instance uniform float fade = 1.0;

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
	float r = length(UV - 0.5) * 2.0;                 // 0 centre .. 1 the quad's edge
	float mid = 1.0 - 2.5 * width;                    // the line's centre, room for the paper outside
	float d = abs(r - mid);
	float aa = fwidth(r) + 1e-5;
	float line = 1.0 - smoothstep(width - aa, width + aa, d);
	float halo = 1.0 - smoothstep(1.8 * width - aa, 1.8 * width + aa, d);
	ALBEDO = mix(paper, tint.rgb, line);
	ALPHA = halo * fade;
}
