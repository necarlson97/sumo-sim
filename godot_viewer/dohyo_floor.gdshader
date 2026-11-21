// The floor round the dohyo: dohyo.gdshaderinc with the far-off fade (ALPHA), so
// transparent. dohyo.gd draws it first of all transparent things (render_priority
// -120), so every translucent effect lands over it; its solid part is in the depth
// prepass too (depth_prepass_alpha), so effects reading the depth texture see it
// (outline_through.gdshader's lines along where a body meets it).
shader_type spatial;
render_mode specular_disabled, cull_disabled, depth_draw_always, depth_prepass_alpha;
#define DOHYO_FADES
#include "res://dohyo.gdshaderinc"
