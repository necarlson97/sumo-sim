// A big impact's ring on the clay (dust.gd): a flat annulus on a quad lying on
// the ground, its outer radius and width (m) per instance, so one material
// serves every ring. Hard edged, in the dust's shade (an ink rim outside if ink_m > 0);
// a win ring (dust.gd win()) is in the winner's colour instead (`tint`, its alpha
// > 0) with its own pull toward the clay (`tint_mix`), the ink darkened from it.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, fog_disabled, depth_draw_never;

uniform vec3 color : source_color = vec3(0.72, 0.70, 0.84);
uniform vec3 ink : source_color = vec3(0.36, 0.35, 0.46);
uniform float ink_m = 0.006;      // m, the rim (world space, like the wrestlers' outline)
uniform vec3 clay : source_color = vec3(0.80, 0.79, 0.77);    // the dohyo's (dohyo.gdshader)
uniform float clay_mix = 0.35;                                // both colours this far toward it
instance uniform float radius = 0.3;     // m, the ring's outer edge
instance uniform float width = 0.03;     // m, the band, inward from it
instance uniform vec4 tint : source_color = vec4(0.0);    // a win ring's colour (alpha 0: the dust's)
instance uniform float fade = 1.0;      // opacity: dust.gd fades it out at the end of its life
instance uniform float tint_mix = 0.12;  // how far a win ring's colours go toward the clay

varying vec2 local;

void vertex() {
	local = VERTEX.xz;     // the quad is 1 m across, scaled to the ring's size
}

void fragment() {
	// world metres from the centre: the quad's scale is in MODEL_MATRIX
	float s = length(MODEL_MATRIX[0].xyz);
	float r = length(local) * s;
	// the rim thins with the band once that's under a few rims wide, so a ring
	// shrinking to nothing takes its outline with it
	float ink_w = ink_m * clamp(width / max(3.0 * ink_m, 1e-6), 0.0, 1.0);
	float d_out = r - radius;                   // > 0 outside the band
	float d_in = (radius - width) - r;          // > 0 inside the hole
	float band = max(d_out, d_in);
	if (band > ink_w || width <= 0.0) {
		discard;
	}
	ALPHA = fade;
	if (tint.a > 0.0) {
		vec3 rim = mix(tint.rgb * 0.45, ink, 0.35);
		ALBEDO = mix(band > 0.0 ? rim : tint.rgb, clay, tint_mix);
	} else {
		ALBEDO = mix(band > 0.0 ? ink : color, clay, clay_mix);
	}
}
