// The ground fog (venues/parts/ground_fog.gd): a translucent bank lying on the
// ground, raymarched inside the box mesh it is on (its MODEL_MATRIX is the box:
// centre and full size). Its depth over each spot comes from the field viewport
// (ground_fog_field.gdshader), measured up from the local ground: the floor at
// `floor_y`, and over the dohyo the mound (its slopes and clay top, `mound`),
// where it is `mound_depth` deep rather than `depth`.
//
// Translucent in the viewer's look, without soft mush: the march sums how far
// the ray runs through fog before it meets the scene (the depth texture: so
// feet and bodies stand in it), turns that into an amount, and draws the amount
// in crisp steps (`style`):
//   0 bands      `bands` flat levels of opacity, a hard edge between each
//   1 contours   the bands with a thin ink line round each step
//   2 halftone   a screen of dots sized by the amount, like a riso print
// The colour is flat two-tone from the top surface where the ray came in (lit /
// shade by `sun_dir`), paling toward `thick` as the fog deepens. The scene's
// depth fog is applied by hand (`haze_*`).
shader_type spatial;
render_mode unshaded, cull_front, depth_draw_never, depth_test_disabled, shadows_disabled, fog_disabled, blend_mix;
#include "res://look.gdshaderinc"

uniform sampler2D field : filter_linear, repeat_disable;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform vec2 centre = vec2(0.0);
uniform vec2 half_size = vec2(10.0);
uniform float floor_y = 0.0;
uniform float depth = 0.42;            // m: the bank's full depth on the floor
uniform float mound_depth = 0.25;      // m: ... and over the clay
uniform vec3 mound = vec3(0.0);        // the dohyo under it: top half, foot half, height (0: no mound)
uniform float density = 2.2;           // per m of fog the ray crosses (amount = 1 - exp(-density * length))
uniform float opacity = 0.75;          // the thickest fog's
uniform int style = 0;
uniform float bands = 3.0;
uniform float dot_px = 7.0;            // halftone cell, pixels
uniform vec3 sun_dir = vec3(0.4, 0.8, 0.3);
uniform float shade_at = 0.55;         // n·l below which the top is in shade
uniform vec3 lit : source_color = vec3(0.95, 0.93, 0.97);
uniform vec3 shade : source_color = vec3(0.85, 0.82, 0.92);
uniform vec3 thick : source_color = vec3(0.98, 0.97, 0.99);
uniform vec3 ink : source_color = vec3(0.6, 0.55, 0.7);
uniform float ink_alpha = 0.55;
uniform vec3 haze_color : source_color = vec3(0.9);
uniform vec3 haze = vec3(4.0, 16.0, 0.0);     // the scene fog: begin, end (m), amount

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

// the ground: the dohyo's mound (if any) on the floor
float ground(vec2 xz) {
	if (mound.z <= 0.0) {
		return floor_y;
	}
	float m = max(abs(xz.x), abs(xz.y));
	return floor_y + mound.z * (1.0 - clamp((m - mound.x) / (mound.y - mound.x), 0.0, 1.0));
}

// the fog's top over a spot; none (well under the ground) where there's hardly any
float top(vec2 xz) {
	vec2 uv = (xz - centre) / (2.0 * half_size) + 0.5;
	float f = textureLod(field, uv, 0.0).r;
	float g = ground(xz);
	float on_mound = mound.z > 0.0 ? clamp((g - floor_y) / mound.z, 0.0, 1.0) : 0.0;
	// (eased in from nothing at f = 0.03, so a thin edge isn't a ledge)
	return f < 0.03 ? g - 1.0 : g + (f - 0.03) / 0.97 * mix(depth, mound_depth, on_mound);
}

void fragment() {
	vec3 ro = CAMERA_POSITION_WORLD;
	vec3 rd = normalize(wpos - ro);
	vec3 c = MODEL_MATRIX[3].xyz;
	vec3 h = 0.5 * vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	vec3 inv = 1.0 / rd;
	vec3 tn = min((c - h - ro) * inv, (c + h - ro) * inv);
	float t0 = max(max(max(tn.x, tn.y), tn.z), 0.0);
	float t1 = length(wpos - ro);
	// stop where the scene is (a body standing in it, the ground)
	float zd = texture(depth_tex, SCREEN_UV).r;
	vec4 view = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, zd, 1.0);
	t1 = min(t1, length(view.xyz / view.w));
	if (t1 <= t0) {
		discard;
	}
	// the length inside: above the fog, step as far as is safe (its height
	// above the top over how fast the top can rise along the ray: SLOPE), so a
	// thin layer is never stepped over; inside, small even steps; stop once
	// it's as thick as it can show
	const float SLOPE = 1.5;
	const float IN_STEP = 0.025;
	float run = abs(rd.y) + SLOPE * length(rd.xz);
	float full = 3.0 / max(density, 0.01);
	float inside = 0.0;
	float t_in = -1.0;
	float t = t0;
	for (int i = 0; i < 128; i++) {
		vec3 p = ro + rd * t;
		float sa = p.y - top(p.xz);
		if (sa > 0.0) {
			t += max(sa / run, 0.004);
		} else {
			if (t_in < 0.0) {
				t_in = t;
			}
			float st = min(IN_STEP, t1 - t);
			vec3 pb = ro + rd * (t + st);
			float sb = pb.y - top(pb.xz);
			// leaving within the step: only the part before the crossing counts
			inside += sb <= 0.0 ? st : st * (-sa) / (sb - sa);
			t += st;
			if (inside > full) {
				break;
			}
		}
		if (t >= t1) {
			break;
		}
	}
	if (inside <= 0.0) {
		discard;
	}
	float amount = 1.0 - exp(-density * inside);
	// the top where the ray came in: two-tone (a ray starting inside, from a
	// camera in the bank, takes the lit tone)
	vec3 p = ro + rd * t_in;
	float e = 0.08;
	vec3 n = normalize(vec3(top(p.xz - vec2(e, 0.0)) - top(p.xz + vec2(e, 0.0)), 2.0 * e,
		top(p.xz - vec2(0.0, e)) - top(p.xz + vec2(0.0, e))));
	float l = (t_in <= t0 + 1e-4) ? 1.0 : step(shade_at, dot(n, normalize(sun_dir)));
	vec3 col = mix(mix(shade, lit, l), thick, amount);
	float a;
	if (style == 2) {
		// halftone: a dot per cell, its area the amount
		vec2 cell = FRAGCOORD.xy / dot_px;
		vec2 f = fract(cell) - 0.5;
		float r = sqrt(amount) * 0.62;
		float d = length(f) - r;
		a = opacity * (1.0 - smoothstep(-0.04, 0.04, d));
	} else {
		float x = amount * bands;
		float w = max(fwidth(x), 1e-4);
		float stepped = (floor(x) + smoothstep(1.0 - w, 1.0, fract(x))) / bands;
		a = opacity * stepped;
		if (style == 1) {
			// a thin ink line on each step's edge (pixel wide, antialiased)
			float g = min(fract(x), 1.0 - fract(x)) / w;
			float line = (1.0 - smoothstep(0.5, 1.5, g)) * step(0.5 / bands, amount + 0.5 / bands);
			col = mix(col, ink, line);
			a = max(a, ink_alpha * line);
		}
	}
	if (a <= 0.002) {
		discard;
	}
	float dist = t_in > 0.0 ? t_in : t0;
	col = mix(col, haze_color, haze.z * clamp((dist - haze.x) / max(haze.y - haze.x, 0.01), 0.0, 1.0));
	ALBEDO = col;
	ALPHA = a;
}
