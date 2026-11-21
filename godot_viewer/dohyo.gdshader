// The dohyo and the floor around it. Light gray clay with soft blotches and fine
// speckle; a band of brushed sand (janome) just outside the bales; the two white
// starting lines (shikiri-sen). This is the mound: opaque, so it's drawn and
// depth sorted like any solid (no ALPHA: writing ALPHA at all would make it
// transparent, drawn after and over translucent effects that write no depth).
// The floor, which fades out into the background, is dohyo_floor.gdshader.
// The body is dohyo.gdshaderinc.
shader_type spatial;
render_mode specular_disabled, cull_disabled, depth_draw_always;
#include "res://dohyo.gdshaderinc"
