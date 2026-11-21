// The flame's bloom (venues/parts/fire_pit.gd): one camera-facing quad round
// the flame, added on top, bright in the middle and falling off in a tall
// ellipse, breathing with the flicker. Soft where it meets geometry (depth
// fade), so it never cuts a line across the pit.
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, cull_disabled, shadows_disabled, skip_vertex_transform, fog_disabled;

#include "res://venues/fire.gdshaderinc"

uniform vec3 color : source_color = vec3(1.0, 0.55, 0.25);
uniform float strength = 0.35;
uniform float size = 1.7;           // the quad's height, in flame heights
uniform float falloff = 4.0;
uniform vec2 fade = vec2(3.0, 12.0);   // m from the camera: whole .. gone (the scene's fog hides far flames; an added glow would show through it)
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;

varying vec2 q;
varying float bright;

void vertex() {
	float st = flame_stretch(now, seed);
	float h = flame_height * st;
	vec3 c = vec3(flame_offset(0.5, now, seed).x, h * 0.42, flame_offset(0.5, now, seed).y);
	vec3 A = (MODELVIEW_MATRIX * vec4(c, 1.0)).xyz;
	A.z += flame_radius;            // in front of the flame's middle
	q = VERTEX.xy * 2.0;
	float H = h * size;
	VERTEX = A + vec3(VERTEX.x * H * 0.8, VERTEX.y * H, 0.0);
	bright = strength * (0.8 + 0.4 * (st - 1.0) / max(flicker, 1e-3)) * (1.0 - smoothstep(fade.x, fade.y, -A.z));
}

void fragment() {
	float d2 = dot(q, q);
	float g = (exp(-falloff * d2) - exp(-falloff)) / (1.0 - exp(-falloff));
	g *= g;              // (eased to nothing at the edge: no rim)
	float scene = texture(depth_tex, SCREEN_UV).r;
	vec4 sp = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, scene, 1.0);
	float scene_z = -sp.z / sp.w;
	float soft = clamp((scene_z + VERTEX.z) / 0.25, 0.0, 1.0);
	ALBEDO = color * max(g, 0.0) * bright * soft;
}
