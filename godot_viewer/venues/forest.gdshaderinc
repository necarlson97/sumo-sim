// Shared by the forest's swaying shaders (foliage.gdshader, foliage_outline.gdshader;
// Sunstone Hall's trees, grass, ferns and vines: venues/forest_kit.gd). Vertices are in
// world space (render_mode world_vertex_coords), and every offset is a closed-form
// function of the replay clock `now`, so scrubbing and slowmo just work.
//
// Each vertex carries its weights in COLOR (baked by the part that made the mesh):
//   r  bend: how far the gust bends it (0 at a root .. 1 at a tip; trees: by height)
//   g  flutter: how far it shivers on its own (leaf clumps, a vine's length)
//   b  phase: its own phase for the flutter (0..1)
// The gust is a slow wave travelling downwind over the whole venue (its phase from
// the vertex's own world position, so neighbouring blades and a tree's whole crown
// lean together and the wave visibly passes); the flutter a faster, smaller sway
// with the vertex's own phase. Thuds (`stirs`) send a ring outward from where they
// land at `stir_speed` that pushes everything away from it, a damped swing.

uniform float now = 0.0;
uniform vec2 wind_dir = vec2(1.0, 0.0);   // world xz, unit: the way the gust bends things
uniform float gust = 0.06;                // m a bend-weight-1 vertex leans on average
uniform float gust_swing = 0.05;          // m it swings about that
uniform float gust_period = 5.0;          // s
uniform float gust_length = 9.0;          // m between wave crests
uniform float flutter = 0.02;             // m
uniform float flutter_period = 1.3;       // s
uniform vec4 stirs[8];                    // x, z (world), t0, strength (0..1)
uniform int stir_n = 0;
uniform float stir_speed = 18.0;          // m/s the ring runs out
uniform float stir_push = 0.12;           // m at strength 1, bend weight 1
uniform float stir_decay = 0.9;           // s
uniform float stir_reach = 14.0;          // m: fades to nothing by here
uniform float stir_period = 0.7;          // s: the swing's period

vec3 forest_offset(vec3 w, vec4 c) {
	float bend = c.r;
	float k = 6.2831853;
	float ph = dot(w.xz, wind_dir) / gust_length;
	float g = gust + gust_swing * (0.6 * sin(k * (now / gust_period - ph))
			+ 0.4 * sin(k * (now / (gust_period * 0.43) - ph * 1.7) + 1.3));
	vec2 side = vec2(-wind_dir.y, wind_dir.x);
	vec2 o = wind_dir * g * bend;
	float fp = c.b * k;
	o += (wind_dir * sin(k * now / flutter_period + fp) * 0.6
			+ side * sin(k * now / (flutter_period * 0.71) + fp * 1.9) * 0.8) * flutter * c.g;
	for (int i = 0; i < stir_n; i++) {
		vec2 d = w.xz - stirs[i].xy;
		float r = length(d);
		float ta = now - stirs[i].z - r / stir_speed;
		if (ta > 0.0 && r < stir_reach) {
			float a = stirs[i].w * stir_push * exp(-ta / stir_decay) * sin(k * ta / stir_period)
					* (1.0 - r / stir_reach) * (bend + 0.5 * c.g);
			o += (r > 1e-3 ? d / r : wind_dir) * a;
		}
	}
	// keep lengths roughly: what leans sideways sinks a little
	float drop = dot(o, o) * 0.5 / max(0.3 + bend * 1.5, 0.3);
	return vec3(o.x, -drop, o.y);
}
