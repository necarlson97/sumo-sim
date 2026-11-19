// The world map's names as if lying under the water (world_map_overlay.gd's
// label layer, live view only): each letter's silhouette is pushed about by
// slow crossing ripples (sampling the glyph a pixel or so
// off), and its colour shimmers a little, like something seen through waves.
// The ripples run in the glyph atlas's pixels (the labels are always
// rasterized at one size, world_map_overlay.gd LABEL_FS), so they travel with
// the letters as the camera moves instead of the letters sliding through them.
shader_type canvas_item;

uniform float t = 0.0;
uniform float amp = 1.6;          // atlas px the silhouette is pushed about at most
uniform float freq = 0.14;        // ripple phase per atlas px
uniform float shimmer = 0.1;      // brightness swing

varying vec4 tint;

void vertex() {
	tint = COLOR;     // the draw call's colour (the glyph atlas is white)
}

void fragment() {
	vec2 fc = UV / TEXTURE_PIXEL_SIZE;   // atlas px
	vec2 off = vec2(
		sin(fc.y * freq + t * 2.1) * 0.65 + sin(fc.y * freq * 2.3 - t * 1.3 + fc.x * 0.03) * 0.35,
		sin(fc.x * freq * 0.8 + t * 1.7) * 0.65 + sin(fc.x * freq * 1.9 + t * 2.6 + fc.y * 0.04) * 0.35) * amp;
	float a = texture(TEXTURE, UV + off * TEXTURE_PIXEL_SIZE).a;
	float lum = 1.0 + shimmer * sin(fc.x * 0.045 + fc.y * 0.07 - t * 1.4);
	COLOR = vec4(tint.rgb * lum, tint.a * a);
}
