// Shared bits of the viewer's illustrated look (see style.gd): value noise for
// paper grain and a soft two-tone light ramp with cool, light shadows.

float look_hash(vec3 p) {
	p = fract(p * 0.1031);
	p += dot(p, p.zyx + 31.32);
	return fract((p.x + p.y) * p.z);
}

float look_noise(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(mix(look_hash(i), look_hash(i + vec3(1, 0, 0)), f.x),
	               mix(look_hash(i + vec3(0, 1, 0)), look_hash(i + vec3(1, 1, 0)), f.x), f.y),
	           mix(mix(look_hash(i + vec3(0, 0, 1)), look_hash(i + vec3(1, 0, 1)), f.x),
	               mix(look_hash(i + vec3(0, 1, 1)), look_hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

// look_shade(normal, light, attenuation, softness, shadow_depth), 0 in full
// light .. 1 in full shade: a wrapped lambert squeezed into a soft step,
// darkened further (but never fully) by cast shadows, its edges grained. A
// macro for look_shade_at (below), which needs light()'s FRAGCOORD.

// Adds one light's contribution `c` (what would go on DIFFUSE_LIGHT) from a
// light() function. A local light marked as capped (light_specular 0.25, so
// SPECULAR_AMOUNT 0.5: a venue's spotlights, light_truss.gd) doesn't add up
// where it overlaps another capped one: each surface takes the brightest of
// them, never more than one light's colour. It goes on SPECULAR_LIGHT
// (unused otherwise: these shaders write their own light()) times the
// albedo, kept with max().
void look_light(inout vec3 diffuse, inout vec3 specular, vec3 albedo, vec3 c, bool directional, float amount) {
	if (!directional && amount < 0.75) {
		specular = max(specular, albedo * c);
	} else {
		diffuse += c;
	}
}

// Faint diagonal pen hatching in screen space, for the shaded side.
float look_hatch(vec2 frag) {
	return smoothstep(0.55, 0.85, fract((frag.x + frag.y) / 5.0));
}

// How much of a light reaches the surface: all of a directional light (its
// shadows are look_shade's), but a local light (a venue's lamp) only where
// its attenuation isn't spent, so its pool ends at its range with a crisp,
// antialiased edge rather than on the light clusters' blocky bounds (the ramp
// above never goes fully dark, so without this it would light everything the
// clusters hand it).
float look_reach(float attenuation, bool directional) {
	return directional ? 1.0 : smoothstep(0.0, 0.03, attenuation);
}

// look_reach for a light() that knows more: a capped local light (see
// look_light: SPECULAR_AMOUNT < 0.75, a venue's spotlight) is cut at the
// middle of its shadow's penumbra rather than its first trace (the soft
// filter's penumbra is dithered, and a cut near 0 turned it into ragged
// blotches on the bodies), and only lights surfaces turned toward it (`ndl`),
// so its edge on a body is the clean terminator, not self-shadow acne.
float look_reach_at(float attenuation, bool directional, float amount, float ndl) {
	if (!directional && amount < 0.75) {
		return smoothstep(0.4, 0.6, attenuation) * smoothstep(0.0, 0.08, ndl);
	}
	return look_reach(attenuation, directional);
}

// ------------------------------------------------- gradient and grain (look.gd)
// One pass for every shader that includes this file, its knobs global shader
// parameters (project.godot [shader_globals]; look.gd sets them from the flags
// --grain=K --gradient=K --flush=K --look-set=name=v;...):
//  * grain: look_shade's light / shade edge (and a directional light's cast
//    shadow edge) becomes a density of film-grain specks, each pixel fully lit
//    or fully shaded, so the edge stays two-tone with no blended midtones.
//    Stuck to the surface (object space, from the pixel's depth), its scale
//    stepped by powers of two with distance so a speck stays ~look_grain_px.
//  * look_shade_k scales every shade (0 none .. 1 full): lighter shadows;
//    on the background (look_bg: venues, the crowd) times look_bg_k as well.
//  * gradient (LOOK_GRADIENT, a shader opts in): each object deepens toward its
//    bottom in OKLab (a little darker, more chroma, hue turned a little), most
//    of it in the lower part, after Going Under's shirts and chairs. Top and
//    bottom are the mesh's box in world height (look.gd hands every mesh its
//    box), or a whole figure's (look.gd figure(): a wrestler's parts share one).
//  * flush (LOOK_FLUSH, skin): toward the hands and feet the skin turns a
//    little pinker, by a 0 (core) .. 1 (extremity) value per part (look_core).

global uniform float look_grain;          // 0 the old smooth edge .. 1 all grain
global uniform float look_grain_px;       // px: a speck's size
global uniform float look_grain_spread;   // the edge's band, times the shader's softness, when grained
global uniform float look_shade_k;        // how far shade goes from the lit colour toward the shaded one (1: full)
global uniform float look_bg_k;           // look_shade_k's share on the background (venues, the crowd)
instance uniform float look_bg = 0.0;     // 1: a background mesh (look.gd sets it on venue and crowd meshes)
global uniform vec4 look_grad;            // at an object's bottom: x dL, y chroma (x 1+y), z hue (rad), w curve
global uniform float look_grad_k;         // the gradient's strength (0 off)
global uniform vec4 look_flush;           // at the extremities: x da, y db, z dL (OKLab), w curve
global uniform float look_flush_k;        // the flush's strength (0 off)

// Clumps a speck across at `p` (in specks), with finer ones in them (no
// per-pixel term: that reads as a retro dither, not film grain).
float look_grain_noise(vec3 p) {
	return look_noise(p) * 0.7 + look_noise(p * 2.07 + 7.1) * 0.3;
}

// The pixel `frag` (FRAGCOORD) at depth `depth` as a point in the object's own frame.
vec3 look_obj_at(vec2 frag, float depth, vec2 size, mat4 inv_proj, mat4 inv_view, mat4 inv_model) {
	vec4 v = inv_proj * vec4(frag / size * 2.0 - 1.0, depth, 1.0);
	return (inv_model * (inv_view * vec4(v.xyz / v.w, 1.0))).xyz;
}

// The grain's threshold (0..1, evenly spread) at pixel `frag`: noise stuck to
// the surface in its object's frame, so it holds still as the camera moves and
// rides a moving body. Its scale steps by powers of two with the pixel's size
// on the surface, blending the two levels either side, so a speck stays about
// look_grain_px across at any distance.
float look_grain_at(vec4 frag, vec2 size, mat4 inv_proj, mat4 inv_view, mat4 model) {
	mat4 inv_model = inverse(model);
	vec3 p = look_obj_at(frag.xy, frag.z, size, inv_proj, inv_view, inv_model);
	float px = max(distance(p, look_obj_at(frag.xy + vec2(1.0, 0.0), frag.z, size, inv_proj, inv_view, inv_model)), 1e-7);
	float lv = log2(px * max(look_grain_px, 0.25));
	float l0 = floor(lv);
	float f = lv - l0;
	float n0 = look_grain_noise(p / exp2(l0));
	float n1 = look_grain_noise(p / exp2(l0 + 1.0) + 31.7);
	float n = 0.5 + (mix(n0, n1, f) - 0.5) / sqrt(f * f + (1.0 - f) * (1.0 - f));   // (a blend of two is flatter)
	return clamp((n - 0.5) * 2.6 + 0.5, 0.002, 0.998);   // stretched toward an even spread
}

float look_grained(float v, float g) {
	return mix(v, v > g ? 1.0 : 0.0, look_grain);
}

// look_shade with the grain: callers write look_shade(NORMAL, LIGHT, ATTENUATION,
// softness, shadow_depth) in light(), and the macro below adds the pixel, and
// for a directional light the floor its shadow's attenuation sits on (1 -
// shadow_opacity, which look.gd hands each directional light as its
// light_specular, read back here as SPECULAR_AMOUNT (not doubled for a
// directional light, unlike a local one's; these shaders draw no specular),
// so only the shadow's edge is grained, between floor and 1. A local light's
// attenuation is its falloff too, which stays smooth.
float look_shade_at(vec3 normal, vec3 light, float attenuation, float softness, float shadow_depth, float floor_at,
		vec4 frag, vec2 size, mat4 inv_proj, mat4 inv_view, mat4 model) {
	float soft = min(softness * mix(1.0, look_grain_spread, look_grain), 0.5);
	float wrap = dot(normal, light) * 0.5 + 0.5;
	float lit = smoothstep(0.5 - soft, 0.5 + soft, wrap);
	float a = attenuation;
	bool shadowed = floor_at < 0.95;
	float sa = shadowed ? clamp((a - floor_at) / (1.0 - floor_at), 0.0, 1.0) : 1.0;
	// the noise only where an edge needs it: on the light / shade band or in a
	// cast shadow's penumbra (most pixels are fully lit or fully shaded)
	if (look_grain > 0.0 && ((lit > 0.0 && lit < 1.0) || (sa > 0.0 && sa < 1.0))) {
		float g = look_grain_at(frag, size, inv_proj, inv_view, model);
		lit = look_grained(lit, g);
		sa = look_grained(sa, g);
	}
	if (shadowed) {
		a = mix(floor_at, 1.0, sa);
	}
	lit *= mix(1.0, a, shadow_depth);
	return (1.0 - lit) * look_shade_k * mix(1.0, look_bg_k, look_bg);
}
#define look_shade(n, l, a, s, d) look_shade_at(n, l, a, s, d, LIGHT_IS_DIRECTIONAL ? SPECULAR_AMOUNT : 1.0, FRAGCOORD, VIEWPORT_SIZE, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX, MODEL_MATRIX)

vec3 look_oklab(vec3 c) {     // linear sRGB -> OKLab
	vec3 lms = mat3(vec3(0.4122214708, 0.2119034982, 0.0883024619),
	                vec3(0.5363325363, 0.6806995451, 0.2817188376),
	                vec3(0.0514459929, 0.1073969566, 0.6299787005)) * max(c, vec3(0.0));
	lms = pow(lms, vec3(1.0 / 3.0));
	return mat3(vec3(0.2104542553, 1.9779984951, 0.0259040371),
	            vec3(0.7936177850, -2.4285922050, 0.7827717876),
	            vec3(-0.0040720468, 0.4505937099, -0.8086757660)) * lms;
}

vec3 look_linear(vec3 lab) {  // OKLab -> linear sRGB
	vec3 lms = mat3(vec3(1.0, 1.0, 1.0),
	                vec3(0.3963377774, -0.1055613458, -0.0894841775),
	                vec3(0.2158037573, -0.0638541728, -1.2914855480)) * lab;
	lms = lms * lms * lms;
	return max(mat3(vec3(4.0767416621, -1.2684380046, -0.0041960863),
	                vec3(-3.3077115913, 2.6097574011, -0.7034186147),
	                vec3(0.2309699292, -0.3413193965, 1.7076147010)) * lms, vec3(0.0));
}

#ifdef LOOK_GRADIENT
instance uniform vec3 look_box_c = vec3(0.0);   // the mesh's box (its own frame): centre
instance uniform vec3 look_box_h = vec3(0.0);   // half size; zero: no gradient
instance uniform vec2 look_span = vec2(0.0);    // world height of a figure's top, bottom (look.gd figure()); zero: the box

// `c` deepened by how far down its object the point at world height `y` is.
vec3 look_gradient_at(vec3 c, float y, mat4 model) {
	float top, bottom;
	if (look_span.x > look_span.y) {
		top = look_span.x;
		bottom = look_span.y;
	} else {
		float h = abs(model[0].y) * look_box_h.x + abs(model[1].y) * look_box_h.y + abs(model[2].y) * look_box_h.z;
		if (h <= 1e-5) {
			return c;
		}
		float mid = (model * vec4(look_box_c, 1.0)).y;
		top = mid + h;
		bottom = mid - h;
	}
	float k = look_grad_k * pow(clamp((top - y) / max(top - bottom, 1e-4), 0.0, 1.0), look_grad.w);
	if (k <= 0.0) {
		return c;
	}
	vec3 lab = look_oklab(c);
	float turn = look_grad.z * k;
	lab.yz = mat2(vec2(cos(turn), sin(turn)), vec2(-sin(turn), cos(turn))) * lab.yz * (1.0 + look_grad.y * k);
	lab.x += look_grad.x * k;
	return look_linear(lab);
}
// In fragment(): deepens `c` (an albedo) in place.
#define LOOK_GRADIENT_APPLY(c) c = look_gradient_at(c, (INV_VIEW_MATRIX * vec4(VERTEX, 1.0)).y, MODEL_MATRIX)
#endif

#ifdef LOOK_FLUSH
instance uniform vec4 look_core = vec4(0.0);    // x core at the mesh's -Y end, y at its +Y end, z half length (0: x all over)

// Skin `c` flushed by how far out toward a hand or foot its mesh's point at height `y` (own frame) is.
vec3 look_flush_at(vec3 c, float y) {
	float core = look_core.z > 0.0 ? mix(look_core.x, look_core.y, clamp(y / look_core.z * 0.5 + 0.5, 0.0, 1.0)) : look_core.x;
	float k = look_flush_k * pow(clamp(core, 0.0, 1.0), look_flush.w);
	if (k <= 0.0) {
		return c;
	}
	vec3 lab = look_oklab(c);
	lab += vec3(look_flush.z, look_flush.x, look_flush.y) * k;
	return look_linear(lab);
}
#endif
