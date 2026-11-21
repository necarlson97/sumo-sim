// A lit spotlight can's bloom (venues/parts/light_truss.gd): one camera-facing
// quad just in front of the lens, added on top, bright in the middle and
// eased to nothing at its edge (no rim), strongest as the lens turns to face
// the camera (its node's +Z is down the beam) and gone from behind. Soft
// where it meets geometry (depth fade), so it never cuts a line across the
// can or the truss. Fades out close to the camera, and draws before the halo
// (light_truss.gd render_priority), so it never washes out the lens and rings.
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, skip_vertex_transform, fog_disabled;

uniform vec3 color : source_color = vec3(1.0, 0.95, 0.85);
uniform float strength = 0.5;
uniform float size = 0.9;                  // m: the glow's radius
uniform float falloff = 4.0;
uniform vec2 facing = vec2(100.0, 25.0);   // degrees off the beam's axis: none .. full
uniform vec2 near_fade = vec2(2.0, 6.0);   // m from the camera: gone .. whole (close up it swamped the lens and halo)
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;

varying vec2 q;
varying flat float bright;

void vertex() {
	vec3 A = (MODELVIEW_MATRIX * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
	vec3 cam = (inverse(MODEL_MATRIX) * vec4(CAMERA_POSITION_WORLD, 1.0)).xyz;
	float f = normalize(cam).z;
	bright = strength * smoothstep(cos(radians(facing.x)), cos(radians(facing.y)), f) * smoothstep(near_fade.x, near_fade.y, -A.z);
	q = VERTEX.xy * 2.0;
	A.z += 0.3;                     // in front of the can's mouth
	VERTEX = bright > 0.001 ? A + vec3(VERTEX.xy * 2.0 * size, 0.0) : vec3(0.0, 0.0, 10.0);
}

void fragment() {
	float d2 = dot(q, q);
	float g = (exp(-falloff * d2) - exp(-falloff)) / (1.0 - exp(-falloff));
	g = max(g, 0.0);
	g *= g;              // (eased to nothing at the edge: no rim)
	float scene = texture(depth_tex, SCREEN_UV).r;
	vec4 sp = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, scene, 1.0);
	float scene_z = -sp.z / sp.w;
	float soft = clamp((scene_z + VERTEX.z) / 0.3, 0.0, 1.0);
	ALBEDO = color * g * bright * soft;
}
