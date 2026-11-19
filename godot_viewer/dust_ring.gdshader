// A big impact's ring on the clay (dust.gd): a flat annulus on a quad lying on
// the ground, its outer radius and width (m) per instance, so one material
// serves every ring. Hard edged, in the dust's shade with an ink rim outside.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, fog_disabled;

uniform vec3 color : source_color = vec3(0.72, 0.70, 0.84);
uniform vec3 ink : source_color = vec3(0.36, 0.35, 0.46);
uniform float ink_px = 1.6;
uniform vec3 clay : source_color = vec3(0.80, 0.79, 0.77);    // the dohyo's (dohyo.gdshader)
uniform float clay_mix = 0.35;                                // both colours this far toward it
instance uniform float radius = 0.3;     // m, the ring's outer edge
instance uniform float width = 0.03;     // m, the band, inward from it

varying vec2 local;

void vertex() {
	local = VERTEX.xz;     // the quad is 1 m across, scaled to the ring's size
}

void fragment() {
	// world metres from the centre: the quad's scale is in MODEL_MATRIX
	float s = length(MODEL_MATRIX[0].xyz);
	float r = length(local) * s;
	float aa = max(fwidth(r), 1e-5);
	float ink_w = ink_px * aa;
	float d_out = r - radius;                   // > 0 outside the band
	float d_in = (radius - width) - r;          // > 0 inside the hole
	float band = max(d_out, d_in);
	if (band > ink_w) {
		discard;
	}
	ALBEDO = mix(band > 0.0 ? ink : color, clay, clay_mix);
}
