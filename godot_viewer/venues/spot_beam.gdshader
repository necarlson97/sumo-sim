// A spotlight's beam (venues/parts/light_truss.gd): a cone lathe from the
// can's lens (y 0) down its axis (to y -beam_length), drawn as light in the
// air: a flat see-through tint of the light's colour (`alpha`, as the flame's
// see-through tip), and over it halftone dots on the cone's own surface (world
// space: rows `cell` m apart down the beam, each row as many dots round as fit,
// odd rows staggered), full size down to `dots_hold` m and shrinking to nothing
// by `dots_reach` m down the beam. Soft where it meets geometry (depth fade), so it never cuts a line
// across the clay or a wrestler, and gone right by the camera. Both faces
// draw the tint (no culling): seen from outside, the far side shows through
// the near. The dots are on the near side only: the front face from outside
// the cone, the back face from inside it (looking up the beam).
shader_type spatial;
render_mode unshaded, blend_mix, depth_draw_never, cull_disabled, shadows_disabled;

uniform vec3 color : source_color = vec3(0.996, 0.725, 0.369);
uniform float alpha = 0.25;                // the tint's opacity
uniform float dots_alpha = 0.8;            // the dots' opacity
uniform float dots_hold = 0.0;             // m from the lens where the dots start to shrink
uniform float dots_reach = 2.0;            // m from the lens where the dots are gone
uniform float cell = 0.06;                 // m between dots, on the cone's surface
uniform float beam_length = 10.0;          // m: the cone's
uniform float radius = 1.4;                // m: at its far end
uniform float apex = 0.15;                 // m: at the lens
uniform float soft = 0.5;                  // m: fades in over this much air in front of geometry
uniform vec2 near_fade = vec2(0.6, 2.5);   // m from the camera: gone .. whole
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;

varying float dist_m;                     // m down the beam from the lens
varying vec2 round_xz;                    // the cone's local x, z (its angle round)
varying flat float inside;                // the camera is in the cone

void vertex() {
	dist_m = max(-VERTEX.y, 0.0);
	round_xz = VERTEX.xz;
	vec3 cam = (inverse(MODEL_MATRIX) * vec4(CAMERA_POSITION_WORLD, 1.0)).xyz;
	float along = -cam.y;
	float r = apex + max(along, 0.0) * (radius - apex) / max(beam_length, 1e-3);
	inside = (along > 0.0 && along < beam_length && length(cam.xz) < r) ? 1.0 : 0.0;
}

void fragment() {
	// soft against geometry, and out of the camera's way
	float scene = texture(depth_tex, SCREEN_UV).r;
	vec4 sp = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, scene, 1.0);
	float scene_z = -sp.z / sp.w;
	float k = clamp((scene_z + VERTEX.z) / soft, 0.0, 1.0) * smoothstep(near_fade.x, near_fade.y, -VERTEX.z);
	// the dots: half a cell across down to dots_hold, shrinking to nothing at dots_reach
	float dots = 0.0;
	float t = 1.0 - clamp((dist_m - dots_hold) / max(dots_reach - dots_hold, 1e-3), 0.0, 1.0);
	if (t > 0.0 && dots_alpha > 0.0 && FRONT_FACING != (inside > 0.5)) {     // (the far side's grid behind the near one's read as noise)
		float slope = (radius - apex) / max(beam_length, 1e-3);
		float row = floor(dist_m / cell);
		float r_row = apex + (row + 0.5) * cell * slope;
		float n = max(3.0, round(TAU * r_row / cell));      // dots round this row
		float u = atan(round_xz.y, round_xz.x) / TAU * n + 0.5 * mod(row, 2.0);
		vec2 q = vec2((fract(u) - 0.5) * TAU * r_row / n, (fract(dist_m / cell) - 0.5) * cell);
		float d = length(q);
		float r = 0.5 * cell * t;
		float aa = max(fwidth(dist_m), 1e-5) * 0.75;
		dots = 1.0 - smoothstep(r - aa, r + aa, d);
	}
	float a = max(alpha, dots_alpha * dots) * k;
	if (a <= 0.002) {
		discard;
	}
	ALBEDO = color;
	ALPHA = a;
}
