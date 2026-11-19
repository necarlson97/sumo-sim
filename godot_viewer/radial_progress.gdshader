// A radial progress bar (radial_progress.gd): a 270-degree gauge ring, open at
// the bottom (assets/icons/radial progress.png drawn analytically), paper white
// when empty, the `tint` growing along it with `value` (0..1): from the left end,
// from the right end, or out both ways from the top (`grow` 0 / 1 / 2). A thin
// edge in a dark shade of the tint keeps the empty ring readable on paper or clay.
// A camera-facing sticker drawn over everything, like icon.gdshader; `spin` turns
// it in the view plane (radians, counter-clockwise).
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_disabled, shadows_disabled;

uniform float outer = 0.46;         // ring radii, in quad units (the quad is 1 x 1)
uniform float inner = 0.30;
uniform float sweep = 4.712389;     // the arc's span, radians (270 degrees)
uniform float edge = 0.03;          // the dark rim's width, quad units
uniform vec3 paper : source_color = vec3(0.98, 0.97, 0.95);

instance uniform vec4 tint : source_color = vec4(1.0);
instance uniform float value = 0.0;
instance uniform float grow = 2.0;
instance uniform float spin = 0.0;
instance uniform float fade = 1.0;

void vertex() {
	vec2 v = VERTEX.xy;
	VERTEX.xy = vec2(v.x * cos(spin) - v.y * sin(spin), v.x * sin(spin) + v.y * cos(spin));
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
	MODELVIEW_MATRIX = MODELVIEW_MATRIX * mat4(
		vec4(length(MODEL_MATRIX[0].xyz), 0.0, 0.0, 0.0),
		vec4(0.0, length(MODEL_MATRIX[1].xyz), 0.0, 0.0),
		vec4(0.0, 0.0, length(MODEL_MATRIX[2].xyz), 0.0),
		vec4(0.0, 0.0, 0.0, 1.0));
	MODELVIEW_NORMAL_MATRIX = mat3(MODELVIEW_MATRIX);
}

// signed distance to the gauge's band (a ring cut flat at +-sweep/2 from the top);
// `along` is 0 at the left end .. 1 at the right
float band(vec2 p, out float along) {
	float ang = atan(p.x, p.y);                 // 0 at the top, + clockwise (to the right)
	along = ang / sweep + 0.5;
	float lim = 0.5 * sweep;
	if (abs(ang) <= lim) {
		return abs(length(p) - 0.5 * (outer + inner)) - 0.5 * (outer - inner);
	}
	// past an end: the distance to that end's flat edge
	float s = sign(ang);
	vec2 dir = vec2(sin(s * lim), cos(s * lim));
	vec2 a = dir * inner;
	vec2 ab = dir * (outer - inner);
	float h = clamp(dot(p - a, ab) / dot(ab, ab), 0.0, 1.0);
	return length(p - a - ab * h);
}

void fragment() {
	vec2 p = vec2(UV.x - 0.5, 0.5 - UV.y);
	float along;
	float d = band(p, along);
	float aa = fwidth(d) + 1e-4;
	float shape = 1.0 - smoothstep(-aa, aa, d - edge);       // band plus its rim
	float body = 1.0 - smoothstep(-aa, aa, d);               // band alone
	float v = clamp(value, 0.0, 1.0);
	float filled;
	if (grow < 0.5) {
		filled = along - v;                     // from the left end
	} else if (grow < 1.5) {
		filled = (1.0 - along) - v;             // from the right end
	} else {
		filled = abs(along - 0.5) * 2.0 - v;    // out both ways from the top
	}
	float fill = 1.0 - smoothstep(-fwidth(filled), fwidth(filled), filled);
	if (v <= 0.0) {
		fill = 0.0;
	}
	vec3 rim = tint.rgb * 0.45;
	ALBEDO = mix(rim, mix(paper, tint.rgb, fill), body);
	ALPHA = shape * fade;
}
