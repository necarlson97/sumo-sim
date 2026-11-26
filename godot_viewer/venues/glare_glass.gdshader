// Flat see-through glass with a toon glare that behaves like a reflection
// (prism_kit.gd glare_mat / pane_into). The glass is one crisp tint. The glare
// is two bright bars hung round `source` (world direction, e.g. the sun):
// bands in the space of reflected directions, so a pane shows them where the
// eye's ray, reflected off it, lands on a bar. They slide over the panes as the
// camera moves, run edge to edge, and are cut by the pane's frame. Whole panes
// take part or not by the reflection at their centre (CUSTOM0.xyz, the pane's
// centre in the mesh's frame): within `window` of the source; so the glare
// passes over the panes one by one instead of ending mid-pane. Crisp edges (a
// pixel's antialiasing), no blur.
shader_type spatial;
render_mode unshaded, blend_mix, cull_disabled, depth_draw_never, shadows_disabled;

uniform vec4 tint : source_color = vec4(0.9, 0.9, 1.0, 0.15);
uniform vec4 glare : source_color = vec4(1.0, 1.0, 1.0, 0.45);   // rgb, and its alpha
uniform vec3 source = vec3(0.0, 0.7, 0.7);    // world: the bars' middle
uniform vec3 bar_up = vec3(0.3, 1.0, 0.0);    // world: the bars run toward this (tilted for a slant)
uniform float window = 0.45;                  // rad round the source a pane's centre reflection must be in
uniform vec4 bars = vec4(-0.05, 0.045, 0.035, 0.02);   // first bar's start, its width, the gap, the second's width (sin of the angle off the source)

varying vec3 v_world;
varying vec3 v_centre;

void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_centre = (MODEL_MATRIX * vec4(CUSTOM0.xyz, 1.0)).xyz;
}

float band(float s, float a, float b, float aa) {
	return smoothstep(a - aa, a + aa, s) * (1.0 - smoothstep(b - aa, b + aa, s));
}

void fragment() {
	vec3 n = normalize((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz);
	vec3 src = normalize(source);
	vec3 rc = reflect(normalize(v_centre - CAMERA_POSITION_WORLD), n);
	float g = 0.0;
	if (dot(rc, src) > cos(window)) {
		vec3 r = reflect(normalize(v_world - CAMERA_POSITION_WORLD), n);
		vec3 across = normalize(cross(src, normalize(bar_up)));
		float s = dot(r, across);
		float aa = fwidth(s) * 0.75;
		float a0 = bars.x;
		float b0 = a0 + bars.y;
		float a1 = b0 + bars.z;
		float b1 = a1 + bars.w;
		g = max(band(s, a0, b0, aa), band(s, a1, b1, aa));
	}
	ALBEDO = mix(tint.rgb, glare.rgb, g);
	ALPHA = mix(tint.a, glare.a, g);
}
