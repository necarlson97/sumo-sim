// The drawn (ukiyo-e) face features on face.gd's patches, the default (`--faces=NAME`; assets/ukiyoe_face/,
// scripts/ukiyoe_face3d.py). Like face_art.gdshader (flat ink, rides the skin, marks the stencil for the late
// outline), in four modes:
//   0 picture  a mouth (or 3D art standing in): black becomes `ink`, white and colours stay
//   1 eye      R the lines, G the white, B the pupil's room: the white, then the pupil (a disc at `pupil`, frame
//              px, masked by the white, so the lids cover it), then the lines over both
//   2 brow     the brow texture turned `tilt` (radians, inner end up), bent up in its middle by `arch` (of its half
//              length) and raised `lift` frame px about its inner end, which sits at `place` (frame px)
//   3 nose     black lines over a white shape that is drawn in `skin` (covering the eyes where it overlaps them)
// The patch's UV spans the 720 px face frame (mirrored on the wrestler's left side by the mesh); `face_scale` zooms
// the frame about its centre (face_ukiyoe.gd SCALE, `--face-scale=K`).
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled;
stencil_mode write, compare_always, 61;
#include "res://skin.gdshaderinc"

uniform int mode = 0;
uniform sampler2D art : source_color, filter_linear_mipmap_anisotropic;    // mode 0
uniform sampler2D mask : filter_linear_mipmap_anisotropic;                 // modes 1, 2: channels as stored
uniform vec3 ink : source_color = vec3(0.0);
uniform float frame = 720.0;
uniform vec3 pupil = vec3(0.0, 0.0, 0.0);      // centre x, y and radius, frame px; radius 0: none
uniform vec2 place = vec2(330.0, 200.0);       // the brow's inner end on the frame
uniform vec2 brow_inner = vec2(0.0);           // ... in the brow texture's px
uniform vec2 brow_size = vec2(1.0);            // the brow texture's px
uniform float brow_scale = 1.0;                // frame px per brow texture px
uniform float brow_half = 100.0;               // half the brow's length, brow texture px
uniform float brow_keep = 1e6;                 // frame px from the inner end drawn as is; past it the brow is
uniform float brow_stretch = 1.0;              // ... stretched along its length this much (longer, as thick)
uniform float tilt = 0.0;
uniform float arch = 0.0;
uniform float lift = 0.0;
uniform vec3 skin : source_color = vec3(1.0);   // mode 3
uniform float face_scale = 1.0;                // everything drawn this much bigger about the frame's centre

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
}

void fragment() {
	vec2 uv = (UV - 0.5) / face_scale + 0.5;
	vec2 p = uv * frame;
	if (mode == 1) {
		vec4 c = texture(mask, uv);
		float px = fwidth(p.x) + 1e-4;                     // frame px per screen px
		float disc = pupil.z > 0.0 ? clamp((pupil.z - distance(p, pupil.xy)) / px + 0.5, 0.0, 1.0) : 0.0;
		vec3 col = mix(vec3(1.0), ink, disc * c.g);
		col = mix(col, ink, c.r / max(c.a, 1e-4));        // the lines over (c.r: their cover; c.a: cover of lines or white)
		ALBEDO = col;
		ALPHA = c.a;
	} else if (mode == 2) {
		// frame px -> the brow's own px: about its inner end, undo the lift, the turn, the bend
		vec2 q = p - place + vec2(0.0, lift);
		float ct = cos(tilt), st = sin(tilt);
		// the brow turned by -tilt in the image (inner end up: its outer end, to the left, goes down); undo it
		q = vec2(ct * q.x - st * q.y, st * q.x + ct * q.y);
		if (-q.x > brow_keep) {
			q.x = -(brow_keep + (-q.x - brow_keep) / brow_stretch);
		}
		q /= brow_scale;
		float u = clamp((-q.x - brow_half) / brow_half, -1.0, 1.0);   // -1 at the inner end, 1 at the outer
		q.y += arch * brow_half * (1.0 - u * u);
		vec2 t = (brow_inner + q) / brow_size;
		if (t.x < 0.0 || t.y < 0.0 || t.x > 1.0 || t.y > 1.0) {
			discard;
		}
		vec4 c = texture(mask, t);
		ALBEDO = ink;
		ALPHA = c.a * (1.0 - dot(c.rgb, vec3(0.3333)));
	} else if (mode == 3) {
		vec4 c = texture(art, uv);                          // a nose: black lines over its white skin shape
		ALBEDO = mix(ink, skin, max(c.r, max(c.g, c.b)));
		ALPHA = c.a;
	} else {
		vec4 c = texture(art, uv);
		float lum = max(c.r, max(c.g, c.b));
		ALBEDO = c.rgb + ink * (1.0 - lum);
		ALPHA = c.a;
	}
}
