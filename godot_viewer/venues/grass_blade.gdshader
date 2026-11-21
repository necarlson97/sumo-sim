// Grass blades (venues/parts/grass.gd): gently tapered strips with rounded tips,
// a few to a MultiMesh instance (a clump; its transform: the root, the blades'
// width along X, their height along Y; INSTANCE_CUSTOM: tone, rest lean, lean
// heading, phase). Each blade of the clump carries its own root offset (UV2, in
// the clump's X / Z) and in COLOR its height share (r), heading (g, turns),
// phase (b) and lean share (a), so every blade bends from its own root. The blade is bent along a circular arc of total angle
// `theta` (so it keeps its length): the more it is pushed, the further the tip
// goes over and down, falling off toward the root. The push is the breeze: a
// noise field drifting downwind (`push_*`) over a small rest lean, a little
// sway, and the thuds' rings (forest.gdshaderinc, whose gust and flutter are
// left at 0 here). Closed form in `now`, so scrubbing works.
//
// Colour runs from the shadowed ground at the root to a slightly yellower sunlit
// tip (`base` .. `tip`, along the blade), and a blade bent far over catches a
// lighter sheen (`sheen`), so the breeze shows as light bands rolling across.
// Shaded as the ground is (normal straight up), so the carpet reads as one
// surface; it takes shadows but casts none (the part turns casting off).
// Far blades are fewer (the part trims each chunk's visible count by distance,
// `lod_*`) and drawn wider to make up for it.
shader_type spatial;
render_mode world_vertex_coords, cull_disabled, specular_disabled;
#include "res://look.gdshaderinc"
#include "res://venues/forest.gdshaderinc"

uniform vec3 base : source_color = vec3(0.5, 0.58, 0.4);
uniform vec3 body : source_color = vec3(0.66, 0.74, 0.5);
uniform vec3 tip : source_color = vec3(0.82, 0.86, 0.55);
uniform float body_at = 0.45;           // where up the blade the body colour is full
uniform float tall_patches = 0.35;      // low noise makes patches this much taller / shorter
uniform float tall_scale = 0.35;        // 1/m
uniform vec3 sheen_color : source_color = vec3(0.92, 0.94, 0.72);
uniform float sheen = 0.35;             // how much a fully pushed blade's upper part takes it
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float vary = 0.06;              // each blade's lightness, give or take
uniform float rest = 0.12;              // rad every blade leans downwind at rest
uniform float push_strength = 0.9;      // rad the breeze's strongest push adds
uniform float push_scale = 0.22;        // 1/m: the push field's noise
uniform float push_speed = 1.2;         // m/s it drifts downwind
uniform vec2 push_band = vec2(0.35, 0.85);   // noise values that go from no push to full
uniform float sway_amp = 0.05;          // rad
uniform float sway_period = 2.3;        // s
uniform float stir_gain = 4.0;          // rad per m of a thud's push (forest_offset's metres)
uniform vec3 lod = vec3(9.0, 26.0, 0.3);     // m full density .. m least, least share (as grass.gd)
uniform float widen_max = 1.8;

varying float t_up;
varying float lift;
varying float pushed;

float g_hash(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float g_noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(g_hash(i), g_hash(i + vec2(1.0, 0.0)), f.x),
			mix(g_hash(i + vec2(0.0, 1.0)), g_hash(i + vec2(1.0, 1.0)), f.x), f.y);
}

void vertex() {
	vec3 ax_x = MODEL_MATRIX[0].xyz;
	float W = length(ax_x);
	ax_x /= W;
	vec3 ax_z = normalize(MODEL_MATRIX[2].xyz);
	vec3 root = MODEL_MATRIX[3].xyz + ax_x * UV2.x + ax_z * UV2.y;
	float head = COLOR.g * 6.2831853;
	vec3 side = (ax_x * cos(head) + ax_z * sin(head)) * W;
	float H = length(MODEL_MATRIX[1].xyz) * COLOR.r * (1.0 + tall_patches * 2.0 * (g_noise(root.xz * tall_scale + 3.7) - 0.5));
	float t = UV.y;
	t_up = t;
	lift = (INSTANCE_CUSTOM.x - 0.5) * 2.0 * vary;
	// the breeze: a drifting noise field pushes blades over downwind
	vec2 q = root.xz * push_scale - wind_dir * push_speed * push_scale * now;
	float n = g_noise(q) * 0.7 + g_noise(q * 2.3 + 7.1) * 0.3;
	float p = smoothstep(push_band.x, push_band.y, n);
	pushed = p;
	float ph = (INSTANCE_CUSTOM.w + COLOR.b) * 6.2831853;
	float lh = (INSTANCE_CUSTOM.z + COLOR.g) * 6.2831853;
	vec2 lean_dir = vec2(cos(lh), sin(lh));
	vec2 bend = wind_dir * (rest + push_strength * p + sway_amp * sin(6.2831853 * now / sway_period + ph))
			+ lean_dir * INSTANCE_CUSTOM.y * COLOR.a;
	bend += forest_offset(root, vec4(1.0, 0.0, INSTANCE_CUSTOM.w, 0.0)).xz * stir_gain;
	float th = clamp(length(bend), 1e-3, 1.5);
	vec2 d = bend / max(length(bend), 1e-5);
	float ax = H * (1.0 - cos(th * t)) / th;
	float ay = H * sin(th * t) / th;
	// thinner far off: wider blades make up the cover
	float dist = distance(root, CAMERA_POSITION_WORLD);
	float share = mix(1.0, lod.z, smoothstep(lod.x, lod.y, dist));
	float widen = min(inversesqrt(share), widen_max);
	VERTEX = root + side * UV.x * widen + vec3(d.x, 0.0, d.y) * ax + vec3(0.0, ay, 0.0);
	NORMAL = vec3(0.0, 1.0, 0.0);
}

void fragment() {
	float t = clamp(t_up, 0.0, 1.0);
	vec3 c = t < body_at ? mix(base, body, smoothstep(0.0, body_at, t)) : mix(body, tip, smoothstep(body_at, 1.0, t));
	c = mix(c, sheen_color, sheen * pushed * smoothstep(0.3, 1.0, t_up));
	ALBEDO = c * (1.0 + lift);
	ROUGHNESS = 1.0;
	NORMAL = normalize((VIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz);     // (both faces, as the ground)
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
