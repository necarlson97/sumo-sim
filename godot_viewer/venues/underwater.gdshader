// The camera under the sea (calm_sea.gd shows this full-screen quad only
// then): the frame as seen through water and a little lens. The screen is
// sampled through a gentle barrel distortion (straight lines bow out, scaled
// so the corners stay on screen), every pixel fogs toward the water's own
// colour by how far it is (from the depth buffer), darker looking down and
// lighter looking up, the whole is colour-graded (desaturated, tinted toward
// the water, shadows lifted) and a gradient vignette darkens the corners
// toward the deep colour. With `bounds` the water is a tank (aquarium.gd):
// only a ray's stretch inside its walls fogs. The screen copy is taken before
// anything transparent draws, so the bodies' ink lines (ink_view.gd's composite, a
// transparent pass) are laid in here instead, at the lens's own uv, depth tested as
// ink_composite.gdshader is: ink_view.gd sets `ink_tex` / `ink_palette` / `ink_on` on
// every mesh in the "ink_lens" group.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_test_disabled, depth_draw_never, fog_disabled, shadows_disabled;

uniform sampler2D screen : hint_screen_texture, filter_linear_mipmap, repeat_disable;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;

uniform vec3 water_up : source_color = vec3(0.62, 0.78, 0.86);     // the water's colour looking up ...
uniform vec3 water_down : source_color = vec3(0.30, 0.46, 0.62);   // ... and down
uniform vec3 tint : source_color = vec3(0.80, 0.94, 1.0);          // the grade's multiply
uniform vec3 vignette_color : source_color = vec3(0.18, 0.30, 0.45);
uniform float water_y = 0.0;          // the sea's height: only the water's stretch of a ray fogs (calm_sea.gd sets it)
uniform vec4 bounds[6];               // more walls of the water (a tank's: aquarium.gd): world planes, xyz outward normal, w offset (n.p = w on it) ...
uniform int bound_count = 0;          // ... how many (0: open water)
uniform float visibility = 28.0;      // m: the water's 1/e distance
uniform float fog_max = 0.85;         // how far the fog goes over the scene
uniform float saturation = 0.9;
uniform float lift = 0.06;            // toward the up-colour in the shadows
uniform float barrel = 0.18;          // distortion: + bows out
uniform vec2 vignette = vec2(0.45, 1.05);   // radius (of the half-diagonal) where it starts and is full
uniform float vignette_amount = 0.65;
uniform sampler2D ink_tex : filter_nearest;     // ink_fx.gd's out_tex (palette index, cover, nearest depth, notch fill)
uniform vec4 ink_palette[32];
uniform bool ink_on = false;

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

void fragment() {
	vec2 asp = vec2(VIEWPORT_SIZE.x / VIEWPORT_SIZE.y, 1.0);
	vec2 c = (SCREEN_UV - 0.5) * asp;
	float rmax2 = dot(asp * 0.5, asp * 0.5);
	float r2 = dot(c, c) / rmax2;           // 0 middle .. 1 corner
	vec2 uv = c * (1.0 + barrel * (r2 - 1.0)) / asp + 0.5;   // corners fixed, the middle pulled in: bows out

	vec3 col = textureLod(screen, uv, 0.0).rgb;
	float depth = textureLod(depth_tex, uv, 0.0).r;
	if (ink_on) {
		ivec2 isz = textureSize(ink_tex, 0);
		vec4 o = texelFetch(ink_tex, clamp(ivec2(uv * vec2(isz)), ivec2(0), isz - 1), 0);
		if (o.y > 0.0 && o.x >= 0.0 && depth <= o.z + 1e-5) {     // (reverse z: nothing nearer stands there)
			col = mix(col, ink_palette[clamp(int(o.x + 0.5), 0, 31)].rgb, clamp(o.y, 0.0, 1.0));
		}
	}
	vec4 vp = INV_PROJECTION_MATRIX * vec4(uv * 2.0 - 1.0, depth, 1.0);
	vp.xyz /= vp.w;
	float d = length(vp.xyz);
	vec4 np = INV_PROJECTION_MATRIX * vec4(uv * 2.0 - 1.0, 1.0, 1.0);     // (the near plane: a direction even where there's nothing)
	vec3 wd = normalize((INV_VIEW_MATRIX * vec4(np.xyz / np.w, 0.0)).xyz);

	vec3 wc = mix(water_down, water_up, smoothstep(-0.45, 0.6, wd.y));
	if (depth <= 1e-6) d = 1e6;          // nothing there (the sky, through the window or past the sea's edge)
	vec3 cam = INV_VIEW_MATRIX[3].xyz;
	if (wd.y > 1e-4) d = min(d, (water_y - cam.y) / wd.y);     // through the surface: only the water's stretch
	for (int i = 0; i < bound_count; i++) {                       // through a tank's glass and walls: the same
		float dn = dot(bounds[i].xyz, wd);
		if (dn > 1e-5) d = min(d, (bounds[i].w - dot(bounds[i].xyz, cam)) / dn);
	}
	float f = (1.0 - exp(-d / visibility)) * fog_max;
	col = mix(col, wc, f);

	float l = dot(col, vec3(0.299, 0.587, 0.114));
	col = mix(vec3(l), col, saturation) * tint;
	col = mix(col, water_up, lift * (1.0 - l));

	float rv = sqrt(r2);
	col = mix(col, vignette_color, smoothstep(vignette.x, vignette.y, rv) * vignette_amount);
	ALBEDO = col;
}
