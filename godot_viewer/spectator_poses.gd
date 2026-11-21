extends RefCounted
## The spectators' poses (spectator.gd, crowd.gd): point targets on the
## announcer's rig (announcer_rig.gd: the gyoji's points and bone lengths), so
## the pose library's "Spectators" tab (announcer_editor.gd) edits them as it
## does the announcer's, and Save rewrites the POSES block below.
##
## Frame: the spectator's own: +X their left, +Y up, +Z forward (toward the
## ring), metres, y = 0 the top of their cushion.
##
## Three seats ("seat:kneel" seiza, "seat:cross" agura, "seat:side" yokozuwari,
## legs folded to the right), each with four arm variants ("arms:neutral" hands
## in the lap / on the knees, "arms:pray" hands together before the chest,
## "arms:point" the right arm toward the ring, "arms:overhead" both hands up).
## The arm variants are also where spectator_clips.gd's clips go (and come
## back from); re-run spectator_bake.tscn with --rebake after changing one.
## "stand" is the rig's base (the announcer's stand), unused by
## the crowd for now. Every pose lists every point it moves off stand; links
## keep their rest lengths to within 2% (the editor won't save otherwise).

const POSES := {
	"stand": {"tags": ["base"],
		"p": {
			"HIP_L": Vector3(0.100, 0.840, 0.000), "HIP_R": Vector3(-0.100, 0.840, 0.000), "SH_L": Vector3(0.170, 1.328, 0.000),
			"SH_R": Vector3(-0.170, 1.328, 0.000), "CHEST": Vector3(0.000, 1.172, 0.074), "HEAD": Vector3(0.000, 1.544, 0.033),
			"ELB_L": Vector3(0.286, 1.009, -0.151), "HAND_L": Vector3(0.250, 0.830, 0.050), "ELB_R": Vector3(-0.292, 1.026, -0.178),
			"HAND_R": Vector3(-0.250, 0.830, 0.050), "KNEE_L": Vector3(0.119, 0.451, 0.052), "ANKLE_L": Vector3(0.130, 0.060, -0.050),
			"TOE_L": Vector3(0.145, 0.040, 0.125), "KNEE_R": Vector3(-0.119, 0.451, 0.052), "ANKLE_R": Vector3(-0.130, 0.060, -0.050),
			"TOE_R": Vector3(-0.145, 0.040, 0.125),
		}},
	"kneel": {"tags": ["seat:kneel", "arms:neutral"],
		"p": {
			"HIP_L": Vector3(0.100, 0.270, -0.020), "HIP_R": Vector3(-0.100, 0.270, -0.020), "SH_L": Vector3(0.170, 0.755, 0.031),
			"SH_R": Vector3(-0.170, 0.755, 0.031), "CHEST": Vector3(0.000, 0.592, 0.088), "HEAD": Vector3(0.000, 0.967, 0.086),
			"ELB_L": Vector3(0.217, 0.387, 0.038), "HAND_L": Vector3(0.130, 0.300, 0.280), "ELB_R": Vector3(-0.228, 0.390, 0.007),
			"HAND_R": Vector3(-0.130, 0.300, 0.280), "KNEE_L": Vector3(0.111, 0.080, 0.324), "ANKLE_L": Vector3(0.100, 0.070, -0.080),
			"TOE_L": Vector3(0.133, -0.102, -0.052), "KNEE_R": Vector3(-0.111, 0.080, 0.324), "ANKLE_R": Vector3(-0.100, 0.070, -0.080),
			"TOE_R": Vector3(-0.133, -0.102, -0.052),
		}},
	"kneel_pray": {"tags": ["seat:kneel", "arms:pray"],
		"p": {
			"HIP_L": Vector3(0.100, 0.270, -0.020), "HIP_R": Vector3(-0.100, 0.270, -0.020), "SH_L": Vector3(0.170, 0.755, 0.031),
			"SH_R": Vector3(-0.170, 0.755, 0.031), "CHEST": Vector3(0.000, 0.592, 0.088), "HEAD": Vector3(0.000, 0.967, 0.086),
			"ELB_L": Vector3(0.178, 0.408, 0.161), "HAND_L": Vector3(0.025, 0.611, 0.257), "ELB_R": Vector3(-0.205, 0.400, 0.133),
			"HAND_R": Vector3(-0.025, 0.611, 0.257), "KNEE_L": Vector3(0.111, 0.080, 0.324), "ANKLE_L": Vector3(0.100, 0.070, -0.080),
			"TOE_L": Vector3(0.133, -0.102, -0.052), "KNEE_R": Vector3(-0.111, 0.080, 0.324), "ANKLE_R": Vector3(-0.100, 0.070, -0.080),
			"TOE_R": Vector3(-0.133, -0.102, -0.052),
		}},
	"kneel_point": {"tags": ["seat:kneel", "arms:point"], "look": Vector3(0.00, 0.24, 0.97),
		"p": {
			"HIP_L": Vector3(0.100, 0.270, -0.020), "HIP_R": Vector3(-0.100, 0.270, -0.020), "SH_L": Vector3(0.170, 0.755, 0.031),
			"SH_R": Vector3(-0.170, 0.755, 0.031), "CHEST": Vector3(0.000, 0.592, 0.088), "HEAD": Vector3(0.000, 0.967, 0.086),
			"ELB_L": Vector3(0.217, 0.387, 0.038), "HAND_L": Vector3(0.130, 0.300, 0.280), "ELB_R": Vector3(-0.192, 0.524, 0.321),
			"HAND_R": Vector3(-0.180, 0.625, 0.608), "KNEE_L": Vector3(0.111, 0.080, 0.324), "ANKLE_L": Vector3(0.100, 0.070, -0.080),
			"TOE_L": Vector3(0.133, -0.102, -0.052), "KNEE_R": Vector3(-0.111, 0.080, 0.324), "ANKLE_R": Vector3(-0.100, 0.070, -0.080),
			"TOE_R": Vector3(-0.133, -0.102, -0.052),
		}},
	"kneel_overhead": {"tags": ["seat:kneel", "arms:overhead"], "look": Vector3(0.00, 0.24, 0.97),
		"p": {
			"HIP_L": Vector3(0.100, 0.270, -0.020), "HIP_R": Vector3(-0.100, 0.270, -0.020), "SH_L": Vector3(0.170, 0.755, 0.031),
			"SH_R": Vector3(-0.170, 0.755, 0.031), "CHEST": Vector3(0.000, 0.592, 0.088), "HEAD": Vector3(0.000, 0.967, 0.086),
			"ELB_L": Vector3(0.398, 1.048, 0.025), "HAND_L": Vector3(0.231, 1.260, 0.055), "ELB_R": Vector3(-0.418, 1.031, 0.016),
			"HAND_R": Vector3(-0.240, 1.275, 0.051), "KNEE_L": Vector3(0.111, 0.080, 0.324), "ANKLE_L": Vector3(0.100, 0.070, -0.080),
			"TOE_L": Vector3(0.133, -0.102, -0.052), "KNEE_R": Vector3(-0.111, 0.080, 0.324), "ANKLE_R": Vector3(-0.100, 0.070, -0.080),
			"TOE_R": Vector3(-0.133, -0.102, -0.052),
		}},
	"cross": {"tags": ["seat:cross", "arms:neutral"],
		"p": {
			"HIP_L": Vector3(0.100, 0.130, 0.000), "HIP_R": Vector3(-0.100, 0.130, 0.000), "SH_L": Vector3(0.170, 0.611, 0.085),
			"SH_R": Vector3(-0.170, 0.611, 0.085), "CHEST": Vector3(0.000, 0.444, 0.131), "HEAD": Vector3(0.000, 0.818, 0.155),
			"ELB_L": Vector3(0.293, 0.283, -0.039), "HAND_L": Vector3(0.300, 0.200, 0.220), "ELB_R": Vector3(-0.299, 0.298, -0.067),
			"HAND_R": Vector3(-0.300, 0.200, 0.220), "KNEE_L": Vector3(0.303, 0.076, 0.332), "ANKLE_L": Vector3(-0.100, 0.070, 0.300),
			"TOE_L": Vector3(-0.088, 0.028, 0.471), "KNEE_R": Vector3(-0.268, 0.079, 0.352), "ANKLE_R": Vector3(0.120, 0.090, 0.240),
			"TOE_R": Vector3(0.144, 0.048, 0.410),
		}},
	"cross_pray": {"tags": ["seat:cross", "arms:pray"],
		"p": {
			"HIP_L": Vector3(0.100, 0.130, 0.000), "HIP_R": Vector3(-0.100, 0.130, 0.000), "SH_L": Vector3(0.170, 0.611, 0.085),
			"SH_R": Vector3(-0.170, 0.611, 0.085), "CHEST": Vector3(0.000, 0.444, 0.131), "HEAD": Vector3(0.000, 0.818, 0.155),
			"ELB_L": Vector3(0.178, 0.255, 0.190), "HAND_L": Vector3(0.025, 0.451, 0.300), "ELB_R": Vector3(-0.205, 0.249, 0.162),
			"HAND_R": Vector3(-0.025, 0.451, 0.300), "KNEE_L": Vector3(0.303, 0.076, 0.332), "ANKLE_L": Vector3(-0.100, 0.070, 0.300),
			"TOE_L": Vector3(-0.088, 0.028, 0.471), "KNEE_R": Vector3(-0.268, 0.079, 0.352), "ANKLE_R": Vector3(0.120, 0.090, 0.240),
			"TOE_R": Vector3(0.144, 0.048, 0.410),
		}},
	"cross_point": {"tags": ["seat:cross", "arms:point"], "look": Vector3(0.00, 0.24, 0.97),
		"p": {
			"HIP_L": Vector3(0.100, 0.130, 0.000), "HIP_R": Vector3(-0.100, 0.130, 0.000), "SH_L": Vector3(0.170, 0.611, 0.085),
			"SH_R": Vector3(-0.170, 0.611, 0.085), "CHEST": Vector3(0.000, 0.444, 0.131), "HEAD": Vector3(0.000, 0.818, 0.155),
			"ELB_L": Vector3(0.293, 0.283, -0.039), "HAND_L": Vector3(0.300, 0.200, 0.220), "ELB_R": Vector3(-0.192, 0.380, 0.375),
			"HAND_R": Vector3(-0.180, 0.481, 0.661), "KNEE_L": Vector3(0.303, 0.076, 0.332), "ANKLE_L": Vector3(-0.100, 0.070, 0.300),
			"TOE_L": Vector3(-0.088, 0.028, 0.471), "KNEE_R": Vector3(-0.268, 0.079, 0.352), "ANKLE_R": Vector3(0.120, 0.090, 0.240),
			"TOE_R": Vector3(0.144, 0.048, 0.410),
		}},
	"cross_overhead": {"tags": ["seat:cross", "arms:overhead"], "look": Vector3(0.00, 0.24, 0.97),
		"p": {
			"HIP_L": Vector3(0.100, 0.130, 0.000), "HIP_R": Vector3(-0.100, 0.130, 0.000), "SH_L": Vector3(0.170, 0.611, 0.085),
			"SH_R": Vector3(-0.170, 0.611, 0.085), "CHEST": Vector3(0.000, 0.444, 0.131), "HEAD": Vector3(0.000, 0.818, 0.155),
			"ELB_L": Vector3(0.408, 0.895, 0.077), "HAND_L": Vector3(0.290, 1.131, 0.145), "ELB_R": Vector3(-0.454, 0.848, 0.055),
			"HAND_R": Vector3(-0.244, 1.035, 0.169), "KNEE_L": Vector3(0.303, 0.076, 0.332), "ANKLE_L": Vector3(-0.100, 0.070, 0.300),
			"TOE_L": Vector3(-0.088, 0.028, 0.471), "KNEE_R": Vector3(-0.268, 0.079, 0.352), "ANKLE_R": Vector3(0.120, 0.090, 0.240),
			"TOE_R": Vector3(0.144, 0.048, 0.410),
		}},
	"side": {"tags": ["seat:side", "arms:neutral"],
		"p": {
			"HIP_L": Vector3(0.129, 0.140, 0.000), "HIP_R": Vector3(-0.069, 0.160, 0.000), "SH_L": Vector3(0.250, 0.616, 0.034),
			"SH_R": Vector3(-0.088, 0.652, 0.034), "CHEST": Vector3(0.064, 0.474, 0.097), "HEAD": Vector3(0.103, 0.846, 0.082),
			"ELB_L": Vector3(0.236, 0.246, 0.026), "HAND_L": Vector3(0.100, 0.220, 0.260), "ELB_R": Vector3(-0.184, 0.296, -0.008),
			"HAND_R": Vector3(-0.080, 0.200, 0.260), "KNEE_L": Vector3(0.103, 0.058, 0.383), "ANKLE_L": Vector3(-0.220, 0.060, 0.140),
			"TOE_L": Vector3(-0.301, 0.006, 0.288), "KNEE_R": Vector3(-0.243, 0.024, 0.325), "ANKLE_R": Vector3(-0.360, 0.060, -0.060),
			"TOE_R": Vector3(-0.516, 0.015, 0.009),
		}},
	"side_pray": {"tags": ["seat:side", "arms:pray"],
		"p": {
			"HIP_L": Vector3(0.129, 0.140, 0.000), "HIP_R": Vector3(-0.069, 0.160, 0.000), "SH_L": Vector3(0.250, 0.616, 0.034),
			"SH_R": Vector3(-0.088, 0.652, 0.034), "CHEST": Vector3(0.064, 0.474, 0.097), "HEAD": Vector3(0.103, 0.846, 0.082),
			"ELB_L": Vector3(0.222, 0.275, 0.176), "HAND_L": Vector3(0.091, 0.496, 0.265), "ELB_R": Vector3(-0.160, 0.306, 0.148),
			"HAND_R": Vector3(0.042, 0.501, 0.265), "KNEE_L": Vector3(0.103, 0.058, 0.383), "ANKLE_L": Vector3(-0.220, 0.060, 0.140),
			"TOE_L": Vector3(-0.301, 0.006, 0.288), "KNEE_R": Vector3(-0.243, 0.024, 0.325), "ANKLE_R": Vector3(-0.360, 0.060, -0.060),
			"TOE_R": Vector3(-0.516, 0.015, 0.009),
		}},
	"side_point": {"tags": ["seat:side", "arms:point"], "look": Vector3(0.00, 0.24, 0.97),
		"p": {
			"HIP_L": Vector3(0.129, 0.140, 0.000), "HIP_R": Vector3(-0.069, 0.160, 0.000), "SH_L": Vector3(0.250, 0.616, 0.034),
			"SH_R": Vector3(-0.088, 0.652, 0.034), "CHEST": Vector3(0.064, 0.474, 0.097), "HEAD": Vector3(0.103, 0.846, 0.082),
			"ELB_L": Vector3(0.236, 0.246, 0.026), "HAND_L": Vector3(0.100, 0.220, 0.260), "ELB_R": Vector3(-0.110, 0.421, 0.324),
			"HAND_R": Vector3(-0.098, 0.522, 0.611), "KNEE_L": Vector3(0.103, 0.058, 0.383), "ANKLE_L": Vector3(-0.220, 0.060, 0.140),
			"TOE_L": Vector3(-0.301, 0.006, 0.288), "KNEE_R": Vector3(-0.243, 0.024, 0.325), "ANKLE_R": Vector3(-0.360, 0.060, -0.060),
			"TOE_R": Vector3(-0.516, 0.015, 0.009),
		}},
	"side_overhead": {"tags": ["seat:side", "arms:overhead"], "look": Vector3(0.00, 0.24, 0.97),
		"p": {
			"HIP_L": Vector3(0.129, 0.140, 0.000), "HIP_R": Vector3(-0.069, 0.160, 0.000), "SH_L": Vector3(0.250, 0.616, 0.034),
			"SH_R": Vector3(-0.088, 0.652, 0.034), "CHEST": Vector3(0.064, 0.474, 0.097), "HEAD": Vector3(0.103, 0.846, 0.082),
			"ELB_L": Vector3(0.515, 0.874, 0.007), "HAND_L": Vector3(0.357, 1.076, 0.097), "ELB_R": Vector3(-0.394, 0.857, -0.012),
			"HAND_R": Vector3(-0.268, 1.112, 0.094), "KNEE_L": Vector3(0.103, 0.058, 0.383), "ANKLE_L": Vector3(-0.220, 0.060, 0.140),
			"TOE_L": Vector3(-0.301, 0.006, 0.288), "KNEE_R": Vector3(-0.243, 0.024, 0.325), "ANKLE_R": Vector3(-0.360, 0.060, -0.060),
			"TOE_R": Vector3(-0.516, 0.015, 0.009),
		}},
}


static func names() -> Array:
	return POSES.keys()


## The seats' poses by "seat:..." tag: {"kneel": {"neutral": name, ...}, ...}.
static func by_seat() -> Dictionary:
	var out := {}
	for n in POSES:
		var seat := ""
		var arms := ""
		for t in POSES[n].get("tags", []):
			if str(t).begins_with("seat:"):
				seat = str(t).substr(5)
			elif str(t).begins_with("arms:"):
				arms = str(t).substr(5)
		if seat != "" and arms != "":
			if not out.has(seat):
				out[seat] = {}
			out[seat][arms] = n
	return out
