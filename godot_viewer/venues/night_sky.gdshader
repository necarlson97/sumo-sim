// A clear night sky (venues/parts/night_sky.gd): a gradient by elevation, lighter
// and hazier at the horizon; stars as small, crisp round dots in a few
// off-white shades, each with a little bloom round it; and now and then a
// shooting star streaking fast across, a bright head and a tapering tail. All
// a function of the view direction and `now` (the replay clock), so scrubbing
// just works. Stars sit on a 3D grid of cells over the direction sphere (no
// seam, no pole pinch), one at a random spot in some cells; shooting stars
// live in `lanes`, each with its own period, one streak per period at a
// hashed moment, drawn in the gnomonic plane round its start (where its great
// circle is a straight line). fwidth only at the top level (inside a branch it
// draws dashed seams).
shader_type sky;
render_mode use_debanding;

const int MAX_STOPS = 8;

uniform float now = 0.0;
uniform vec4 stops[MAX_STOPS];          // colour (linear), sin of the elevation
uniform int stop_n = 0;
uniform vec3 below : source_color = vec3(0.5);

#include "res://venues/sky_stars.gdshaderinc"

vec3 gradient(float e) {
	if (e < 0.0) {
		return below;
	}
	vec3 c = stops[0].rgb;
	for (int i = 1; i < MAX_STOPS; i++) {
		if (i >= stop_n) {
			break;
		}
		c = mix(c, stops[i].rgb, clamp((e - stops[i - 1].a) / max(stops[i].a - stops[i - 1].a, 1e-4), 0.0, 1.0));
	}
	return c;
}

void sky() {
	vec3 d = normalize(EYEDIR);
	float px = max(length(fwidth(EYEDIR)), 1e-5);     // (top level: see the note above)
	float e = d.y;
	vec3 c = gradient(e);
	if (!AT_CUBEMAP_PASS && e > 0.0) {
		c = sky_stars(c, d, px);
	}
	COLOR = c;
}
