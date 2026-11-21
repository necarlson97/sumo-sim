// A lit spotlight can's halo (venues/parts/light_truss.gd): a quad lying in the
// lens's plane just in front of it (its +Z down the beam), drawing a flat disc
// and crisp rings round the lens in the light's colour, so in perspective they
// sit round the can's mouth as the lens does. They grow as the lens turns to
// face the camera: nothing from the side or behind, then the disc, a ring and
// a second ring fading in smoothly as the camera nears the beam. Memphis: hard edges, no blur. The
// lens itself is the can's own glowing disc.
shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled;

uniform vec3 color : source_color = vec3(1.0, 0.97, 0.9);
uniform float lens = 0.17;                       // m: the lens's radius
uniform vec3 rings = vec3(1.45, 2.1, 2.8);       // radii, in lens radii: the disc (at full), ring 1, ring 2
uniform float ring_w = 0.14;                     // ring width, in lens radii
uniform vec2 facing = vec2(82.0, 35.0);          // degrees off the beam's axis: none .. full
uniform float alpha = 0.6;

varying vec2 local;                              // in lens radii
varying flat float k;                            // 0 side on .. 1 facing

void vertex() {
	vec3 cam = (inverse(MODEL_MATRIX) * vec4(CAMERA_POSITION_WORLD, 1.0)).xyz;
	float f = normalize(cam).z;
	k = smoothstep(cos(radians(facing.x)), cos(radians(facing.y)), f);
	float R = rings.z + ring_w;
	local = VERTEX.xy * 2.0 * R;
	VERTEX = k > 0.01 ? vec3(local * lens, 0.0) : vec3(0.0);
}

void fragment() {
	float r = length(local);
	float aa = max(fwidth(r), 1e-4);
	// the disc grows with k; the rings appear one after the other
	float disc = 1.0 - smoothstep(-aa, aa, r - mix(1.0, rings.x, k));
	float r1 = (1.0 - smoothstep(-aa, aa, abs(r - rings.y) - ring_w * 0.5)) * smoothstep(0.1, 0.5, k);
	float r2 = (1.0 - smoothstep(-aa, aa, abs(r - rings.z) - ring_w * 0.5)) * smoothstep(0.3, 0.8, k) * 0.7;
	float cov = max(disc * 0.8, max(r1, r2));
	if (cov <= 0.002) {
		discard;
	}
	ALBEDO = color;
	ALPHA = alpha * cov * mix(0.5, 1.0, k);
}
