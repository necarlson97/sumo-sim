// Wrestler bodies: flat colour with a soft lit / shaded split, shadows tinted a
// light cool lilac instead of darkened, fine paper grain stuck to the surface,
// faint hatching in the shade and a pale rim that lifts the silhouette.
// Bruises (bruises.gd): spheres in the mesh's own frame; wherever the surface
// lies inside any of them it takes the flat bruise colour, so overlapping
// bruises merge into one patch with no seam. Large, low-detail noise wobbles
// the edge (bruise_wobble); bruise_blur softens it but is kept off (crisp style).
// Swelling (swelling.gd): a hurt joint's flush, set per mesh with instance
// uniforms (so the cached shared materials stay shared): full swell_color at
// and past the joint end, fading along the segment over swell_dir.w metres.
// Skin (skin.gdshaderinc): dents, rings, grip pulls and jiggle move the
// vertices; obj_pos stays where it was, so bruises ride the skin.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"
#include "res://skin.gdshaderinc"

uniform vec3 albedo : source_color = vec3(0.8);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float grain = 0.03;
uniform float hatch = 0.06;
instance uniform float hatch_px = 1.0;   // render pixels per screen pixel (portraits render supersampled)
uniform float rim = 0.12;
uniform int bruise_count = 0;
uniform vec4 bruises[32];                // xyz centre (mesh frame), w radius; keep the size in step with bruises.gd MAX
uniform vec3 bruise_color : source_color = vec3(0.5, 0.3, 0.4);
uniform float bruise_blur = 0.0;         // m: half-width of the soft edge (0: crisp, antialiased only)
uniform float bruise_wobble = 0.0;       // m: how far low-detail noise pushes the edge in / out
uniform float bruise_wobble_freq = 25.0; // 1/m: that noise's scale (25: blobs ~4 cm across)
instance uniform vec4 swell_at = vec4(0.0);                    // xyz the joint end (mesh frame), w strength 0..1
instance uniform vec4 swell_dir = vec4(0.0, 1.0, 0.0, 0.1);    // xyz away from the joint along the segment, w fade length (m)
instance uniform vec4 swell_color : source_color = vec4(0.8, 0.3, 0.3, 1.0);
// screen-space outlines (screen_outline.gdshader, --outlines=screen): which body this
// is, written into the roughness. 0 not a body, 1 a body's part without a line, 2 an
// outlined body part, whose wrestler and part colour `line_id` tells: wrestler * 4
// + slot (a 0, b 1, others 3; the slot indexes that body's line colours,
// Style.screen_tag), written as 2 levels a slot within the body's code.
uniform int line_kind = 0;
instance uniform float line_id : instance_index(15) = 12.0;

varying vec3 obj_pos;
varying float skin_press;     // m the skin moved out (< 0 in): skin.gdshaderinc

void vertex() {
	obj_pos = VERTEX;
	skin_press = skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
}

void fragment() {
	vec3 base = albedo;
	if (bruise_count > 0) {
		float d = 1e3;     // signed distance into the nearest bruise's edge (< 0 inside)
		for (int i = 0; i < bruise_count; i++) {
			d = min(d, distance(obj_pos, bruises[i].xyz) - bruises[i].w);
		}
		if (bruise_wobble > 0.0) {
			vec3 q = obj_pos * bruise_wobble_freq;
			float w = look_noise(q) * 0.7 + look_noise(q * 2.03 + 17.0) * 0.3;
			d += bruise_wobble * (w - 0.5) * 2.0;
		}
		float aa = max(fwidth(d), 1e-5);
		float e = max(aa, bruise_blur);
		base = mix(bruise_color, albedo, smoothstep(-e, e, d));
	}
	if (swell_at.w > 0.0) {
		float along = dot(obj_pos - swell_at.xyz, swell_dir.xyz);    // < 0 past the joint end
		float k = 1.0 - smoothstep(0.15 * swell_dir.w, swell_dir.w, along);
		base = mix(base, swell_color.rgb, k * swell_at.w);
	}
	base = skin_tint(base, shade, skin_press);
	float n = look_noise(obj_pos * 90.0) * 0.6 + look_noise(obj_pos * 14.0) * 0.4;
	vec3 c = base * (1.0 + grain * (n - 0.5) * 2.0);
	ALBEDO = c;
	float bucket = line_kind < 2 ? float(line_kind) : 2.0 + floor(line_id / 4.0);
	float slot = line_kind < 2 ? 0.0 : mod(line_id, 4.0);
	ROUGHNESS = (127.0 - 8.0 * bucket - 2.0 * slot) / 127.0;
	float fres = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 3.0);
	EMISSION = mix(c, vec3(1.0), 0.5) * fres * rim;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s) * (1.0 - hatch * s * look_hatch(FRAGCOORD.xy / hatch_px));
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
