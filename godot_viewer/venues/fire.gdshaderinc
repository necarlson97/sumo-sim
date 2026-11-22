// Shared by the fire's shaders (fire_flame / fire_glow / fire_embers.gdshader,
// venues/parts/fire_pit.gd): the flame's motion as a pure function of the
// replay clock, so the embers can be born exactly where the flame is.

uniform float now = 0.0;
uniform float flame_height = 0.75;     // m
uniform float flame_radius = 0.2;      // m at its widest
uniform float sway = 0.07;             // m the tip swings
uniform float flicker = 0.12;          // share the height jumps
uniform vec2 wind = vec2(0.0);         // m/s (x, z): the venue's, in the part's frame
uniform float lean = 0.6;              // m the tip leans downwind per m/s
uniform float gust = 0.0;              // how far the wind's push swings (0 steady; Cyclone Hall's buffeting)
instance uniform float seed = 0.0;     // per fire

float fire_hash(float n) {
	return fract(sin(n * 12.9898 + 4.1414) * 43758.5453);
}

float fire_hash3(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.x + p.y) * p.z);
}

float fire_noise(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(mix(fire_hash3(i), fire_hash3(i + vec3(1, 0, 0)), f.x),
			mix(fire_hash3(i + vec3(0, 1, 0)), fire_hash3(i + vec3(1, 1, 0)), f.x), f.y),
		mix(mix(fire_hash3(i + vec3(0, 0, 1)), fire_hash3(i + vec3(1, 0, 1)), f.x),
			mix(fire_hash3(i + vec3(0, 1, 1)), fire_hash3(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

// how tall the flame is at time t (a share of flame_height)
float flame_stretch(float t, float sd) {
	return 1.0 + flicker * (0.5 * sin(t * 9.1 + sd * 2.0) + 0.3 * sin(t * 14.3 + sd * 5.1) + 0.2 * sin(t * 23.7 + sd));
}

// the flame's radius at height share s, a share of flame_radius (the unit
// teardrop fire_pit.gd's teardrop() lathes: a round bottom up to `neck`, a long taper)
float flame_profile(float s) {
	const float neck = 0.3;
	if (s < 0.0 || s > 1.0) {
		return 0.0;
	}
	if (s < neck) {
		float c = 1.0 - s / neck;
		return sqrt(max(1.0 - c * c, 0.0));
	}
	float q = (s - neck) / (1.0 - neck);
	return pow(1.0 - q, 1.25) * (1.0 - 0.15 * q);
}

// the flame's sideways offset at height share s (0 base .. 1 tip) at time t
// (fire_pit.gd tip_offset() mirrors it at the tip: keep in step)
vec2 flame_offset(float s, float t, float sd) {
	float a = s * s;
	float ox = 0.6 * sin(t * 1.7 + sd) + 0.4 * sin(t * 2.9 + sd * 1.3 - s * 2.0);
	float oz = 0.6 * sin(t * 1.3 + sd * 2.7) + 0.4 * sin(t * 3.4 + sd * 0.7 - s * 2.0);
	// the wind's push, buffeted: a gust swells and drops it, the upper flame
	// a moment later than the base, and it flicks the tip sideways too
	float g = 1.0 + gust * (0.55 * sin(t * 1.9 + sd * 3.0 - s * 1.2) + 0.3 * sin(t * 4.7 + sd - s * 2.5) + 0.15 * sin(t * 11.3 + sd * 2.0));
	vec2 side = vec2(-wind.y, wind.x) * gust * 0.35 * sin(t * 3.1 + sd * 1.7 - s * 2.0);
	return vec2(ox, oz) * sway * a + (wind * max(g, 0.0) + side) * lean * pow(max(s, 0.0), 1.5);
}
