// Swaying plants in the toon look (venues/forest_kit.gd: camphor canopies and
// bark, grass, ferns, vines): flat colour with the viewer's soft lit / shaded split
// (look.gdshaderinc, as toon.gdshader), moved by forest.gdshaderinc in world space.
// Both faces draw (blades and fronds are single sheets); `normal_up` bends the
// shading normal toward up, so a lawn of blades shades as one surface instead of
// a speckle of blade normals. `tip` colours what lies past `tip_at` along UV.y
// (0 root .. 1 tip; > 1: none), a crisp step, so blades and fronds get a
// lighter tip. A MultiMesh's INSTANCE_CUSTOM.x (0..1) shifts each instance's
// lightness by `vary` (with `use_custom`).
shader_type spatial;
render_mode world_vertex_coords, cull_disabled, specular_disabled;
#include "res://look.gdshaderinc"
#include "res://venues/forest.gdshaderinc"

uniform vec3 albedo : source_color = vec3(0.6, 0.75, 0.5);
uniform vec3 tip : source_color = vec3(0.7, 0.85, 0.6);
uniform float tip_at = 2.0;
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float normal_up = 0.0;
uniform float grain = 0.03;
uniform bool use_custom = false;
uniform float vary = 0.06;
uniform float rim = 0.0;
uniform float shading = 1.0;        // 0: flat colour, no light / shade split or cast shadows (thin vines read oddly shaded)

varying vec3 wpos;
varying float lift;

void vertex() {
	wpos = VERTEX;
	VERTEX += forest_offset(VERTEX, COLOR);
	NORMAL = normalize(mix(NORMAL, vec3(0.0, 1.0, 0.0), normal_up));
	lift = use_custom ? (INSTANCE_CUSTOM.x - 0.5) * 2.0 * vary : 0.0;
}

void fragment() {
	vec3 c = albedo;
	if (tip_at <= 1.0) {
		float e = max(fwidth(UV.y), 1e-4);
		c = mix(albedo, tip, smoothstep(tip_at - e, tip_at + e, UV.y));
	}
	c *= 1.0 + lift;
	float n = look_noise(wpos * 40.0) * 0.6 + look_noise(wpos * 7.0) * 0.4;
	c *= 1.0 + grain * (n - 0.5) * 2.0;
	ALBEDO = c;
	ROUGHNESS = 1.0;
	if (rim > 0.0) {
		float fres = pow(1.0 - clamp(abs(dot(NORMAL, VIEW)), 0.0, 1.0), 3.0);
		EMISSION = mix(c, vec3(1.0), 0.5) * fres * rim;
	}
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth) * shading;
	vec3 k = mix(vec3(1.0), shade, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
