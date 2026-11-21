// Falling leaves (venues/parts/falling_leaves.gd): each instance is one leaf
// (forest_kit.gd's rounded diamond, lying in the mesh's XZ plane), its whole
// life a pure function of the replay clock `now`, so nothing is simulated.
// Every `period` (its own, give or take) it starts again under a canopy clump
// (`sources`: xyz centre, w radius, in the part's frame; the clump and the spot
// under it hashed from the cycle's count), falls at `fall_speed`, zigzags side
// to side (`sway_amp`, `sway_period`), tumbling with the swing, drifts down the
// breeze (`drift` along the venue's wind) and rides the same gust wave and thud
// rings as the trees and vines (forest.gdshaderinc, bend weight `breeze`,
// faded out over the last half metre so it settles); then lies flat on the
// floor until it shrinks away just before its next fall. Never over the ring:
// a leaf inside the square `keep_out` (half-width, m) isn't drawn. It lands on
// raised ground where there is some (`raised`: boxes' tops, as block.gd's and
// hinadan.gd's raised_ground(), in the part's frame).
shader_type spatial;
render_mode cull_disabled, specular_disabled;
#include "res://look.gdshaderinc"
#include "res://venues/forest.gdshaderinc"

const int MAX_SOURCES = 64;     // keep in step with falling_leaves.gd
const int MAX_RAISED = 16;

uniform vec4 sources[64];
uniform int source_n = 0;
uniform vec4 raised[MAX_RAISED];     // min x, min z, max x, max z
uniform float raised_y[MAX_RAISED];  // each one's top
uniform int raised_n = 0;
uniform float period = 26.0;
uniform float fall_speed = 0.55;
uniform float sway_amp = 0.45;
uniform float sway_period = 2.8;
uniform float drift = 0.2;
uniform float breeze = 3.0;
uniform float size = 0.22;
uniform float keep_out = 5.5;
uniform float seed = 0.0;
uniform vec3 albedo : source_color = vec3(0.7, 0.8, 0.55);
uniform vec3 albedo_back : source_color = vec3(0.6, 0.72, 0.5);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;

float h1(float n) {
	return fract(sin(n * 12.9898 + 4.1414) * 43758.5453);
}

float ground_at(vec2 p) {
	float g = 0.0;
	for (int i = 0; i < MAX_RAISED; i++) {
		if (i >= raised_n) {
			break;
		}
		vec4 r = raised[i];
		if (p.x >= r.x && p.x <= r.z && p.y >= r.y && p.y <= r.w) {
			g = max(g, raised_y[i]);
		}
	}
	return g;
}

mat3 euler(float yaw, float pitch, float roll) {
	float cy = cos(yaw), sy = sin(yaw), cp = cos(pitch), sp = sin(pitch), cr = cos(roll), sr = sin(roll);
	mat3 Y = mat3(vec3(cy, 0.0, -sy), vec3(0.0, 1.0, 0.0), vec3(sy, 0.0, cy));
	mat3 X = mat3(vec3(1.0, 0.0, 0.0), vec3(0.0, cp, sp), vec3(0.0, -sp, cp));
	mat3 Z = mat3(vec3(cr, sr, 0.0), vec3(-sr, cr, 0.0), vec3(0.0, 0.0, 1.0));
	return Y * X * Z;
}

void vertex() {
	float id = float(INSTANCE_ID) + seed * 1000.0;
	float P = period * (0.8 + 0.4 * h1(id * 3.7));
	float tt = now + h1(id * 1.3) * P;
	float cyc = floor(tt / P);
	float age = tt - cyc * P;
	float s = id * 17.17 + cyc * 3.31;
	int k = clamp(int(h1(s) * float(source_n)), 0, max(source_n - 1, 0));
	vec4 src = sources[k];
	float a = h1(s + 1.1) * 6.2831853;
	float r = sqrt(h1(s + 2.2)) * src.w * 0.85;
	vec3 start = src.xyz + vec3(cos(a) * r, -src.w * 0.35, sin(a) * r);
	float fall_t = max(start.y - ground_at(start.xz), 0.0) / fall_speed;
	float af = min(age, fall_t);
	float ph = h1(s + 3.3) * 6.2831853;
	vec2 side = vec2(-wind_dir.y, wind_dir.x);
	float swing = sin(6.2831853 * af / sway_period + ph);
	vec3 pos = start;
	pos.y = start.y - fall_speed * af;
	pos.xz += wind_dir * drift * af + side * sway_amp * swing;
	float g = ground_at(pos.xz);
	float air = clamp((pos.y - g) / 0.5, 0.0, 1.0);
	pos += forest_offset(pos, vec4(breeze * air, 0.0, 0.0, 0.0)) * vec3(1.0, 0.0, 1.0);
	pos.y = max(pos.y, ground_at(pos.xz) + 0.006 + h1(s + 5.5) * 0.012);
	// tumbling with the swing while it falls, flat once down
	float yaw = ph + af * 0.5;
	float pitch = air * (0.5 * cos(6.2831853 * af / sway_period + ph) + 0.35 * sin(af * 2.3 + ph));
	float roll = air * (0.9 * swing);
	mat3 R = euler(yaw, pitch, roll);
	float sc = size * (0.8 + 0.4 * h1(s + 6.6)) * smoothstep(0.0, 0.5, age) * (1.0 - smoothstep(P - 2.0, P, age));
	if (max(abs(pos.x), abs(pos.z)) < keep_out || source_n == 0) {
		sc = 0.0;
	}
	VERTEX = pos + R * (VERTEX * sc);
	NORMAL = R * NORMAL;
}

void fragment() {
	ALBEDO = FRONT_FACING ? albedo : albedo_back;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
