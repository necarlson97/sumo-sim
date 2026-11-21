// Nosebleed strokes (nosebleed.gd): flat vector ribbons and dots laid on the
// skin. UV carries how wet the blood was when laid (x: 1 fresh .. 0 dried) and
// when (y, s); it dries from there over `dry_time` to `now` (set per frame), so
// the strokes of drops that have stopped never need rebuilding. Shown as a
// smooth blend from `fresh` to `dry` (or in `bands` flat steps, if set).
// Lit with toon.gdshader's light so it shades with the skin beneath it, and
// moved with it (skin.gdshaderinc: dents, rings, pulls, jiggle) on the fly, so
// nothing rippled is ever laid into the path itself.
//
// Drawn in the transparent pass with no depth writes: everything in one mesh
// paints in submission order, so a newer droplet's trail lies over an older one.
shader_type spatial;
render_mode specular_disabled, cull_disabled, depth_draw_never, shadows_disabled;
#include "res://look.gdshaderinc"
#include "res://skin.gdshaderinc"

uniform vec3 fresh : source_color = vec3(0.941, 0.337, 0.416);   // #f0566a (nosebleed.gd sets these)
uniform vec3 dry : source_color = vec3(0.604, 0.290, 0.384);     // #9a4a62
uniform float bands = 0.0;            // 0: smooth
uniform float dry_time = 3.0;         // s for laid blood's wetness to fall to 1/e (nosebleed.gd DRY_TIME)
instance uniform float now = 0.0;     // the blood's clock (s)
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;        // keep these three in step with toon.gdshader
uniform float shadow_depth = 0.75;
uniform float hatch = 0.06;
instance uniform float hatch_px = 1.0;

varying vec3 n_view;

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
	n_view = (MODELVIEW_MATRIX * vec4(NORMAL, 0.0)).xyz;
}

void fragment() {
	// the skin's outward normal whichever way a triangle winds (double-sided
	// drawing flips NORMAL on back faces, which shaded the dots darker)
	NORMAL = normalize(n_view);
	float wet = clamp(UV.x * exp(-max(now - UV.y, 0.0) / dry_time), 0.0, 1.0);
	if (bands > 0.0) {
		wet = ceil(wet * bands - 0.001) / bands;
	}
	ALBEDO = mix(dry, fresh, wet);
	ALPHA = 1.0;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s) * (1.0 - hatch * s * look_hatch(FRAGCOORD.xy / hatch_px));
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
