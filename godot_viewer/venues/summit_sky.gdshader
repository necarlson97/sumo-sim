// The sky over a summit above the clouds (venues/parts/summit_sky.gd; Cyclone
// Hall): a pale high-altitude gradient by elevation, a small harsh sun, the
// night sky's stars (sky_stars.gdshaderinc) faint against the day, and under
// the cloud's horizon (`cloud_depth` m under the eye on the curved earth) one
// flat horizon tone: the cloud itself is cloud_layer.gd's, real geometry under
// the summit. All a function of the view direction and `now`. fwidth only at
// the top level (inside a branch it draws dashed seams).
shader_type sky;
render_mode use_debanding;

const int MAX_STOPS = 8;

uniform float now = 0.0;
uniform vec4 stops[MAX_STOPS];          // colour (linear), sin of the elevation
uniform int stop_n = 0;
uniform vec3 below : source_color = vec3(0.5);     // (unused here: the cloud sea is under the horizon)

#include "res://venues/sky_stars.gdshaderinc"

// sun
uniform vec3 sun_dir = vec3(0.0, 0.3, -1.0);
uniform float sun_size = 0.008;          // rad, radius
uniform vec3 sun_color : source_color = vec3(1.0);
uniform vec4 sun_ring = vec4(1.0, 1.0, 1.0, 0.0);   // colour (linear), opacity: one crisp ring round it
uniform float ring_size = 2.6;           // sun radii
// cloud sea
uniform float cloud_depth = 2000.0;      // m under the eye
uniform float earth_r = 7.45e6;          // m: the earth's radius (with refraction)
uniform vec3 horizon : source_color = vec3(0.92);

vec3 gradient(float e) {
	e = max(e, 0.0);
	vec3 c = stops[0].rgb;
	for (int i = 1; i < MAX_STOPS; i++) {
		if (i >= stop_n) {
			break;
		}
		c = mix(c, stops[i].rgb, clamp((e - stops[i - 1].a) / max(stops[i].a - stops[i - 1].a, 1e-4), 0.0, 1.0));
	}
	return c;
}

// distance along d to a level `dep` m under the eye on the curved earth (a
// sphere earth_r round a centre dep + earth_r under the eye), or -1 past its horizon
float level_t(vec3 d, float dep) {
	float rc = earth_r + dep;
	float b = d.y * rc;
	float disc = b * b - (rc * rc - earth_r * earth_r);
	if (d.y >= 0.0 || disc < 0.0) {
		return -1.0;
	}
	return -b - sqrt(disc);
}



void sky() {
	vec3 d = normalize(EYEDIR);
	float px = max(length(fwidth(EYEDIR)), 1e-5);     // (top level: see the note above)
	// the cloud sea's point along every ray (clamped past its horizon), so its
	// footprint can be taken here at the top level
	float tc = level_t(d, cloud_depth);
	float rc = earth_r + cloud_depth;
	float dip = -sqrt(max(1.0 - (earth_r * earth_r) / (rc * rc), 0.0));     // sin of the cloud horizon's elevation
	vec3 c = gradient(d.y);
	if (tc > 0.0) {
		c = horizon;     // (the cloud itself is cloud_layer.gd's, under the summit)
	}
	if (!AT_CUBEMAP_PASS) {
		if (d.y > dip) {
			c = sky_stars(c, d, px);
		}
		// the sun: a small crisp disc, one thin ring
		float sd = length(d - normalize(sun_dir));
		float disc = clamp((sun_size - sd) / px + 0.5, 0.0, 1.0);
		float rr = sun_size * ring_size;
		float ring = clamp((rr - sd) / px + 0.5, 0.0, 1.0) * clamp((sd - rr * 0.82) / px + 0.5, 0.0, 1.0);
		float above = clamp((d.y - dip) / px + 0.5, 0.0, 1.0);
		c = mix(c, sun_ring.rgb, ring * sun_ring.a * above);
		c = mix(c, sun_color, disc * above);
	}
	COLOR = c;
}
