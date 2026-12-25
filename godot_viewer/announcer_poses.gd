extends RefCounted
## The announcer's poses: point targets for the announcer's body (the gyoji's
## point-mass active ragdoll, gyoji.gd), which springs toward them. Script cues
## name them: `[pose: point_down]`.
##
## Frame: the announcer's own, as the gyoji's: +X the announcer's left, +Y up,
## +Z forward, metres, ground at y = 0. "left" / "right" in a pose's name are
## the announcer's own (point_left points to their left, which is screen right
## when they face the camera).
##
## Each pose: "tags" (what it is: "normal" / "exotic", "point", "dir:left",
## "emotion:joy", ...; "idle" ones are what the announcer changes between on
## each script line, announcer.gd), "p" (the points that differ from "stand"; any point
## not listed is stand's), and optionally "upper_only": true (only the torso
## lean and arms: the hips and legs are stand's, so a walking body can keep
## walking) and "look": a direction (announcer's frame) the head faces.
## "stand" lists every point: upright and relaxed, on the gyoji's bone lengths.
##
## Points (gyoji.gd): HIP_L/R, SH_L/R, CHEST, HEAD, ELB_L/R, HAND_L/R,
## KNEE_L/R, ANKLE_L/R, TOE_L/R. The torso (hips, shoulders, chest, head) is
## rigid, so a pose moves it whole; every link keeps its rest length to within
## 2% (announcer_pose_check.gd checks; announcer_rig.gd has the links).
##
## Edit them in the pose library's announcer tab (pose_library.tscn, "Announcer"),
## whose Save rewrites the POSES block below.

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
	"hello": {"tags": ["normal", "greet", "wave"], "upper_only": true, "look": Vector3(0.00, 0.05, 1.00),
		"p": {
			"ELB_R": Vector3(-0.525, 1.404, 0.076), "HAND_R": Vector3(-0.400, 1.680, 0.100),
		}},
	"hello_wave": {"tags": ["normal", "greet", "wave"], "upper_only": true, "look": Vector3(0.00, 0.05, 1.00),
		"p": {
			"ELB_R": Vector3(-0.536, 1.306, 0.060), "HAND_R": Vector3(-0.600, 1.600, 0.100),
		}},
	"hands_on_hips": {"tags": ["normal", "idle", "confident"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.411, 1.054, -0.068), "HAND_L": Vector3(0.190, 0.930, 0.030), "ELB_R": Vector3(-0.432, 1.077, -0.079),
			"HAND_R": Vector3(-0.190, 0.930, 0.030),
		}},
	"arms_crossed": {"tags": ["normal", "idle", "confident", "wait"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.105, 1.033, 0.217), "HAND_L": Vector3(-0.140, 1.140, 0.170), "ELB_R": Vector3(-0.157, 1.051, 0.247),
			"HAND_R": Vector3(0.140, 1.110, 0.220),
		}},
	"hand_on_chin": {"tags": ["normal", "idle", "thinking"], "upper_only": true, "look": Vector3(0.00, -0.05, 1.00),
		"p": {
			"SH_L": Vector3(0.170, 1.326, 0.043), "SH_R": Vector3(-0.170, 1.326, 0.043), "CHEST": Vector3(0.000, 1.164, 0.103),
			"HEAD": Vector3(0.000, 1.539, 0.095), "ELB_L": Vector3(0.149, 0.983, 0.183), "HAND_L": Vector3(-0.100, 1.090, 0.190),
			"ELB_R": Vector3(-0.069, 1.219, 0.384), "HAND_R": Vector3(-0.030, 1.450, 0.190),
		}},
	"thinking": {"tags": ["normal", "idle", "thinking"], "upper_only": true, "look": Vector3(0.34, 0.34, 0.88),
		"p": {
			"ELB_L": Vector3(0.411, 1.054, -0.068), "HAND_L": Vector3(0.190, 0.930, 0.030), "ELB_R": Vector3(-0.443, 1.528, 0.151),
			"HAND_R": Vector3(-0.155, 1.600, 0.090),
		}},
	"present_left": {"tags": ["normal", "idle", "present", "dir:left"], "upper_only": true, "look": Vector3(0.60, -0.10, 0.80),
		"p": {
			"ELB_L": Vector3(0.379, 1.072, 0.169), "HAND_L": Vector3(0.500, 1.150, 0.400),
		}},
	"present_right": {"tags": ["normal", "idle", "present", "dir:right"], "upper_only": true, "look": Vector3(-0.60, -0.10, 0.80),
		"p": {
			"ELB_R": Vector3(-0.371, 1.051, 0.144), "HAND_R": Vector3(-0.500, 1.150, 0.400),
		}},
	"hands_clasped": {"tags": ["normal", "idle", "wait", "polite"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.245, 0.966, 0.033), "HAND_L": Vector3(0.030, 1.020, 0.190), "ELB_R": Vector3(-0.271, 0.971, 0.012),
			"HAND_R": Vector3(-0.030, 1.020, 0.190),
		}},
	"hands_behind": {"tags": ["normal", "idle", "wait", "formal"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.299, 1.021, -0.164), "HAND_L": Vector3(0.030, 0.980, -0.160), "ELB_R": Vector3(-0.329, 1.033, -0.161),
			"HAND_R": Vector3(-0.030, 0.980, -0.160),
		}},
	"shrug": {"tags": ["normal", "idle", "unsure"], "upper_only": true, "look": Vector3(0.15, 0.05, 0.99),
		"p": {
			"SH_L": Vector3(0.170, 1.326, -0.034), "SH_R": Vector3(-0.170, 1.326, -0.034), "CHEST": Vector3(0.000, 1.176, 0.051),
			"HEAD": Vector3(0.000, 1.545, -0.016), "ELB_L": Vector3(0.290, 0.976, -0.014), "HAND_L": Vector3(0.380, 1.080, 0.220),
			"ELB_R": Vector3(-0.277, 0.971, -0.044), "HAND_R": Vector3(-0.380, 1.080, 0.220),
		}},
	"thumbs_up": {"tags": ["normal", "approve"], "upper_only": true,
		"p": {
			"ELB_R": Vector3(-0.264, 1.058, 0.237), "HAND_R": Vector3(-0.200, 1.340, 0.330),
		}},
	"hands_on_desk": {"tags": ["normal", "desk"], "upper_only": true, "look": Vector3(0.00, -0.10, 1.00),
		"p": {
			"ELB_L": Vector3(0.320, 1.023, 0.149), "HAND_L": Vector3(0.200, 1.100, 0.380), "ELB_R": Vector3(-0.333, 1.016, 0.120),
			"HAND_R": Vector3(-0.200, 1.100, 0.380),
		}},
	"lean_desk": {"tags": ["normal", "desk"], "look": Vector3(0.00, 0.24, 0.97),
		"p": {
			"HIP_L": Vector3(0.100, 0.830, -0.060), "HIP_R": Vector3(-0.100, 0.830, -0.060), "SH_L": Vector3(0.170, 1.268, 0.154),
			"SH_R": Vector3(-0.170, 1.268, 0.154), "CHEST": Vector3(0.000, 1.096, 0.152), "HEAD": Vector3(0.000, 1.448, 0.279),
			"ELB_L": Vector3(0.461, 1.142, 0.347), "HAND_L": Vector3(0.240, 1.100, 0.500), "ELB_R": Vector3(-0.480, 1.151, 0.321),
			"HAND_R": Vector3(-0.240, 1.100, 0.500), "KNEE_L": Vector3(0.122, 0.452, 0.047), "TOE_L": Vector3(0.145, 0.042, 0.126),
			"KNEE_R": Vector3(-0.122, 0.452, 0.047), "TOE_R": Vector3(-0.145, 0.042, 0.126),
		}},
	"listen": {"tags": ["normal", "idle", "listen"], "upper_only": true, "look": Vector3(-0.24, 0.00, 0.97),
		"p": {
			"ELB_R": Vector3(-0.476, 1.537, 0.013), "HAND_R": Vector3(-0.175, 1.570, 0.030),
		}},
	"explain": {"tags": ["normal", "idle", "talk"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.269, 1.002, 0.148), "HAND_L": Vector3(0.160, 1.160, 0.340), "ELB_R": Vector3(-0.280, 0.993, 0.117),
			"HAND_R": Vector3(-0.160, 1.160, 0.340),
		}},
	"open_arms": {"tags": ["normal", "idle", "welcome", "greet"], "upper_only": true, "look": Vector3(0.00, 0.10, 1.00),
		"p": {
			"SH_L": Vector3(0.170, 1.327, -0.026), "SH_R": Vector3(-0.170, 1.327, -0.026), "CHEST": Vector3(0.000, 1.175, 0.057),
			"HEAD": Vector3(0.000, 1.545, -0.003), "ELB_L": Vector3(0.503, 1.165, 0.004), "HAND_L": Vector3(0.580, 1.250, 0.250),
			"ELB_R": Vector3(-0.498, 1.153, -0.026), "HAND_R": Vector3(-0.580, 1.250, 0.250),
		}},
	"bow": {"tags": ["normal", "greet", "formal"], "look": Vector3(0.00, -0.60, 0.80),
		"p": {
			"HIP_L": Vector3(0.100, 0.820, -0.070), "HIP_R": Vector3(-0.100, 0.820, -0.070), "SH_L": Vector3(0.170, 1.194, 0.243),
			"SH_R": Vector3(-0.170, 1.194, 0.243), "CHEST": Vector3(0.000, 1.026, 0.200), "HEAD": Vector3(0.000, 1.338, 0.408),
			"ELB_L": Vector3(0.312, 0.871, 0.126), "HAND_L": Vector3(0.130, 0.670, 0.110), "ELB_R": Vector3(-0.342, 0.887, 0.124),
			"HAND_R": Vector3(-0.130, 0.670, 0.110), "KNEE_L": Vector3(0.123, 0.449, 0.059), "TOE_L": Vector3(0.145, 0.037, 0.125),
			"KNEE_R": Vector3(-0.123, 0.449, 0.059), "TOE_R": Vector3(-0.145, 0.037, 0.125),
		}},
	"attention": {"tags": ["normal", "idle", "formal"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.320, 0.993, -0.057), "HAND_L": Vector3(0.240, 0.740, 0.000), "ELB_R": Vector3(-0.352, 1.012, -0.074),
			"HAND_R": Vector3(-0.240, 0.740, 0.000),
		}},
	"hand_on_heart": {"tags": ["normal", "sincere"], "upper_only": true,
		"p": {
			"ELB_R": Vector3(-0.123, 1.010, 0.187), "HAND_R": Vector3(0.060, 1.250, 0.150),
		}},
	"check_watch": {"tags": ["normal", "time"], "upper_only": true, "look": Vector3(0.10, -0.60, 0.80),
		"p": {
			"SH_L": Vector3(0.170, 1.325, 0.051), "SH_R": Vector3(-0.170, 1.325, 0.051), "CHEST": Vector3(0.000, 1.162, 0.109),
			"HEAD": Vector3(0.000, 1.537, 0.107), "ELB_L": Vector3(0.195, 0.966, 0.141), "HAND_L": Vector3(0.060, 1.130, 0.310),
			"ELB_R": Vector3(-0.166, 0.974, 0.173), "HAND_R": Vector3(0.000, 1.200, 0.290),
		}},
	"raise_hand": {"tags": ["normal", "question"], "upper_only": true, "look": Vector3(0.00, 0.10, 1.00),
		"p": {
			"ELB_R": Vector3(-0.320, 1.667, 0.016), "HAND_R": Vector3(-0.220, 1.950, 0.060),
		}},
	"weight_shift": {"tags": ["normal", "idle", "relaxed", "wait"],
		"p": {
			"HIP_L": Vector3(0.150, 0.837, 0.000), "HIP_R": Vector3(-0.050, 0.823, 0.000), "SH_L": Vector3(0.186, 1.328, 0.000),
			"SH_R": Vector3(-0.154, 1.305, 0.000), "CHEST": Vector3(0.027, 1.161, 0.074), "HEAD": Vector3(0.001, 1.533, 0.033),
			"ELB_L": Vector3(0.286, 1.008, -0.159), "HAND_L": Vector3(0.240, 0.840, 0.050), "ELB_R": Vector3(-0.306, 1.021, -0.185),
			"HAND_R": Vector3(-0.240, 0.840, 0.050), "KNEE_L": Vector3(0.146, 0.449, 0.060), "TOE_L": Vector3(0.144, 0.035, 0.125),
			"KNEE_R": Vector3(-0.129, 0.469, 0.152), "ANKLE_R": Vector3(-0.170, 0.080, 0.050), "TOE_R": Vector3(-0.184, 0.061, 0.225),
		}},
	"point_left": {"tags": ["exotic", "point", "dir:left"], "upper_only": true, "look": Vector3(0.99, 0.00, 0.15),
		"p": {
			"ELB_L": Vector3(0.528, 1.244, 0.054), "HAND_L": Vector3(0.783, 1.328, 0.092),
		}},
	"point_left_high": {"tags": ["exotic", "point", "dir:left", "high"], "upper_only": true, "look": Vector3(0.78, 0.62, 0.12),
		"p": {
			"ELB_L": Vector3(0.502, 1.486, 0.050), "HAND_L": Vector3(0.651, 1.712, 0.072),
		}},
	"point_left_low": {"tags": ["exotic", "point", "dir:left", "low"], "upper_only": true, "look": Vector3(0.80, -0.56, 0.20),
		"p": {
			"ELB_L": Vector3(0.415, 1.055, 0.061), "HAND_L": Vector3(0.668, 0.979, 0.124),
		}},
	"point_right": {"tags": ["exotic", "point", "dir:right"], "upper_only": true, "look": Vector3(-0.99, 0.00, 0.15),
		"p": {
			"ELB_R": Vector3(-0.513, 1.195, 0.051), "HAND_R": Vector3(-0.783, 1.328, 0.092),
		}},
	"point_right_high": {"tags": ["exotic", "point", "dir:right", "high"], "upper_only": true, "look": Vector3(-0.78, 0.62, 0.12),
		"p": {
			"ELB_R": Vector3(-0.520, 1.439, 0.053), "HAND_R": Vector3(-0.651, 1.712, 0.072),
		}},
	"point_right_low": {"tags": ["exotic", "point", "dir:right", "low"], "upper_only": true, "look": Vector3(-0.80, -0.56, 0.20),
		"p": {
			"ELB_R": Vector3(-0.376, 1.023, 0.052), "HAND_R": Vector3(-0.668, 0.979, 0.124),
		}},
	"point_forward": {"tags": ["exotic", "point", "dir:forward"], "upper_only": true, "look": Vector3(-0.12, 0.00, 0.99),
		"p": {
			"ELB_R": Vector3(-0.211, 1.195, 0.344), "HAND_R": Vector3(-0.244, 1.328, 0.616),
		}},
	"point_forward_high": {"tags": ["exotic", "point", "dir:forward", "high"], "upper_only": true, "look": Vector3(-0.10, 0.60, 0.80),
		"p": {
			"ELB_R": Vector3(-0.213, 1.429, 0.355), "HAND_R": Vector3(-0.229, 1.698, 0.494),
		}},
	"point_forward_low": {"tags": ["exotic", "point", "dir:forward", "low"], "upper_only": true, "look": Vector3(-0.10, -0.51, 0.85),
		"p": {
			"ELB_R": Vector3(-0.197, 1.036, 0.228), "HAND_R": Vector3(-0.233, 1.010, 0.529),
		}},
	"point_up": {"tags": ["exotic", "point", "dir:up"], "upper_only": true, "look": Vector3(-0.15, 0.98, 0.10),
		"p": {
			"ELB_R": Vector3(-0.330, 1.645, 0.106), "HAND_R": Vector3(-0.262, 1.938, 0.061),
		}},
	"point_down": {"tags": ["exotic", "point", "dir:down"], "upper_only": true, "look": Vector3(-0.10, -0.80, 0.60),
		"p": {
			"SH_L": Vector3(0.170, 1.323, 0.068), "SH_R": Vector3(-0.170, 1.323, 0.068), "CHEST": Vector3(0.000, 1.158, 0.120),
			"HEAD": Vector3(0.000, 1.533, 0.131), "ELB_L": Vector3(0.286, 1.028, -0.126), "HAND_L": Vector3(0.250, 0.823, 0.048),
			"ELB_R": Vector3(-0.187, 0.967, 0.171), "HAND_R": Vector3(-0.232, 0.829, 0.438),
		}},
	"point_down_feet": {"tags": ["exotic", "point", "dir:down", "low"], "upper_only": true, "look": Vector3(0.00, -0.96, 0.29),
		"p": {
			"SH_L": Vector3(0.170, 1.304, 0.151), "SH_R": Vector3(-0.170, 1.304, 0.151), "CHEST": Vector3(0.000, 1.133, 0.173),
			"HEAD": Vector3(0.000, 1.500, 0.249), "ELB_L": Vector3(0.286, 1.047, -0.091), "HAND_L": Vector3(0.250, 0.815, 0.044),
			"ELB_R": Vector3(-0.165, 0.934, 0.119), "HAND_R": Vector3(-0.198, 0.738, 0.349),
		}},
	"point_behind": {"tags": ["exotic", "point", "dir:behind"], "look": Vector3(-0.97, 0.00, 0.24),
		"p": {
			"HIP_L": Vector3(0.088, 0.840, 0.047), "HIP_R": Vector3(-0.088, 0.840, -0.047), "SH_L": Vector3(0.150, 1.328, 0.080),
			"SH_R": Vector3(-0.150, 1.328, -0.080), "CHEST": Vector3(-0.035, 1.172, 0.066), "HEAD": Vector3(-0.016, 1.544, 0.030),
			"ELB_L": Vector3(0.324, 1.009, 0.001), "HAND_L": Vector3(0.197, 0.830, 0.162), "ELB_R": Vector3(-0.292, 1.195, -0.396),
			"HAND_R": Vector3(-0.405, 1.328, -0.645), "KNEE_L": Vector3(0.114, 0.448, 0.062), "TOE_L": Vector3(0.145, 0.036, 0.125),
			"KNEE_R": Vector3(-0.114, 0.456, 0.031), "TOE_R": Vector3(-0.144, 0.050, 0.126),
		}},
	"point_behind_high": {"tags": ["exotic", "point", "dir:behind", "high"], "look": Vector3(-0.89, 0.39, 0.22),
		"p": {
			"HIP_L": Vector3(0.088, 0.840, 0.047), "HIP_R": Vector3(-0.088, 0.840, -0.047), "SH_L": Vector3(0.150, 1.328, 0.080),
			"SH_R": Vector3(-0.150, 1.328, -0.080), "CHEST": Vector3(-0.035, 1.172, 0.066), "HEAD": Vector3(-0.016, 1.544, 0.030),
			"ELB_L": Vector3(0.324, 1.009, 0.001), "HAND_L": Vector3(0.197, 0.830, 0.162), "ELB_R": Vector3(-0.299, 1.403, -0.411),
			"HAND_R": Vector3(-0.365, 1.661, -0.556), "KNEE_L": Vector3(0.114, 0.448, 0.062), "TOE_L": Vector3(0.145, 0.036, 0.125),
			"KNEE_R": Vector3(-0.114, 0.456, 0.031), "TOE_R": Vector3(-0.144, 0.050, 0.126),
		}},
	"point_behind_low": {"tags": ["exotic", "point", "dir:behind", "low"], "look": Vector3(-0.91, -0.34, 0.23),
		"p": {
			"HIP_L": Vector3(0.088, 0.840, 0.047), "HIP_R": Vector3(-0.088, 0.840, -0.047), "SH_L": Vector3(0.150, 1.328, 0.080),
			"SH_R": Vector3(-0.150, 1.328, -0.080), "CHEST": Vector3(-0.035, 1.172, 0.066), "HEAD": Vector3(-0.016, 1.544, 0.030),
			"ELB_L": Vector3(0.324, 1.009, 0.001), "HAND_L": Vector3(0.197, 0.830, 0.162), "ELB_R": Vector3(-0.249, 1.045, -0.299),
			"HAND_R": Vector3(-0.373, 1.030, -0.576), "KNEE_L": Vector3(0.114, 0.448, 0.062), "TOE_L": Vector3(0.145, 0.036, 0.125),
			"KNEE_R": Vector3(-0.114, 0.456, 0.031), "TOE_R": Vector3(-0.144, 0.050, 0.126),
		}},
	"joy_arms_up": {"tags": ["exotic", "emotion:joy"], "upper_only": true, "look": Vector3(0.00, 0.33, 0.94),
		"p": {
			"SH_L": Vector3(0.170, 1.326, -0.043), "SH_R": Vector3(-0.170, 1.326, -0.043), "CHEST": Vector3(0.000, 1.177, 0.045),
			"HEAD": Vector3(0.000, 1.545, -0.028), "ELB_L": Vector3(0.318, 1.653, 0.049), "HAND_L": Vector3(0.418, 1.896, 0.119),
			"ELB_R": Vector3(-0.395, 1.614, 0.021), "HAND_R": Vector3(-0.420, 1.900, 0.120),
		}},
	"joy_fist_pump": {"tags": ["exotic", "emotion:joy", "win"], "look": Vector3(0.00, -0.10, 1.00),
		"p": {
			"HIP_L": Vector3(0.100, 0.780, 0.000), "HIP_R": Vector3(-0.100, 0.780, 0.000), "SH_L": Vector3(0.170, 1.260, 0.085),
			"SH_R": Vector3(-0.170, 1.260, 0.085), "CHEST": Vector3(0.000, 1.094, 0.131), "HEAD": Vector3(0.000, 1.468, 0.155),
			"ELB_L": Vector3(0.357, 0.969, -0.049), "HAND_L": Vector3(0.220, 1.020, 0.180), "ELB_R": Vector3(-0.226, 0.956, 0.289),
			"HAND_R": Vector3(-0.120, 1.240, 0.300), "KNEE_L": Vector3(0.147, 0.438, 0.187), "ANKLE_L": Vector3(0.170, 0.080, 0.000),
			"TOE_L": Vector3(0.188, 0.022, 0.166), "KNEE_R": Vector3(-0.147, 0.438, 0.187), "ANKLE_R": Vector3(-0.170, 0.080, 0.000),
			"TOE_R": Vector3(-0.188, 0.022, 0.166),
		}},
	"clap": {"tags": ["exotic", "emotion:joy", "applause"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.232, 1.080, 0.269), "HAND_L": Vector3(0.050, 1.260, 0.360), "ELB_R": Vector3(-0.254, 1.065, 0.248),
			"HAND_R": Vector3(-0.050, 1.260, 0.360),
		}},
	"surprise_hands_up": {"tags": ["exotic", "emotion:surprise"], "look": Vector3(0.00, 0.15, 0.99),
		"p": {
			"HIP_L": Vector3(0.100, 0.840, -0.030), "HIP_R": Vector3(-0.100, 0.840, -0.030), "SH_L": Vector3(0.170, 1.320, -0.115),
			"SH_R": Vector3(-0.170, 1.320, -0.115), "CHEST": Vector3(0.000, 1.180, -0.015), "HEAD": Vector3(0.000, 1.540, -0.119),
			"ELB_L": Vector3(0.431, 1.312, 0.149), "HAND_L": Vector3(0.320, 1.550, 0.220), "ELB_R": Vector3(-0.441, 1.284, 0.137),
			"HAND_R": Vector3(-0.320, 1.550, 0.220), "KNEE_L": Vector3(0.120, 0.454, 0.041), "TOE_L": Vector3(0.144, 0.045, 0.126),
			"KNEE_R": Vector3(-0.120, 0.454, 0.041), "TOE_R": Vector3(-0.144, 0.045, 0.126),
		}},
	"surprise_cheeks": {"tags": ["exotic", "emotion:surprise"], "upper_only": true,
		"p": {
			"ELB_L": Vector3(0.194, 1.440, 0.353), "HAND_L": Vector3(0.135, 1.520, 0.100), "ELB_R": Vector3(-0.209, 1.390, 0.364),
			"HAND_R": Vector3(-0.135, 1.520, 0.100),
		}},
	"surprise_gasp": {"tags": ["exotic", "emotion:surprise", "emotion:fear"], "upper_only": true,
		"p": {
			"SH_L": Vector3(0.170, 1.326, -0.034), "SH_R": Vector3(-0.170, 1.326, -0.034), "CHEST": Vector3(0.000, 1.176, 0.051),
			"HEAD": Vector3(0.000, 1.545, -0.016), "ELB_L": Vector3(0.109, 1.269, 0.328), "HAND_L": Vector3(0.035, 1.470, 0.160),
			"ELB_R": Vector3(-0.154, 1.175, 0.305), "HAND_R": Vector3(-0.035, 1.430, 0.190),
		}},
	"anger_fists": {"tags": ["exotic", "emotion:anger"], "look": Vector3(0.00, -0.15, 0.99),
		"p": {
			"HIP_L": Vector3(0.100, 0.800, 0.000), "HIP_R": Vector3(-0.100, 0.800, 0.000), "SH_L": Vector3(0.170, 1.280, 0.085),
			"SH_R": Vector3(-0.170, 1.280, 0.085), "CHEST": Vector3(0.000, 1.114, 0.131), "HEAD": Vector3(0.000, 1.488, 0.155),
			"ELB_L": Vector3(0.422, 1.122, -0.137), "HAND_L": Vector3(0.300, 0.980, 0.060), "ELB_R": Vector3(-0.425, 1.155, -0.154),
			"HAND_R": Vector3(-0.300, 0.980, 0.060), "KNEE_L": Vector3(0.165, 0.448, 0.162), "ANKLE_L": Vector3(0.210, 0.080, 0.000),
			"TOE_L": Vector3(0.228, 0.034, 0.170), "KNEE_R": Vector3(-0.165, 0.448, 0.162), "ANKLE_R": Vector3(-0.210, 0.080, 0.000),
			"TOE_R": Vector3(-0.228, 0.034, 0.170),
		}},
	"anger_shake_fist": {"tags": ["exotic", "emotion:anger"], "upper_only": true, "look": Vector3(0.00, 0.05, 1.00),
		"p": {
			"SH_L": Vector3(0.170, 1.323, 0.068), "SH_R": Vector3(-0.170, 1.323, 0.068), "CHEST": Vector3(0.000, 1.158, 0.120),
			"HEAD": Vector3(0.000, 1.533, 0.131), "ELB_L": Vector3(0.407, 1.124, -0.137), "HAND_L": Vector3(0.260, 0.980, 0.040),
			"ELB_R": Vector3(-0.408, 1.421, 0.335), "HAND_R": Vector3(-0.180, 1.620, 0.360),
		}},
	"anger_stomp": {"tags": ["exotic", "emotion:anger"], "look": Vector3(0.00, -0.33, 0.94),
		"p": {
			"HIP_L": Vector3(0.140, 0.840, 0.000), "HIP_R": Vector3(-0.060, 0.840, 0.000), "SH_L": Vector3(0.210, 1.323, 0.068),
			"SH_R": Vector3(-0.130, 1.323, 0.068), "CHEST": Vector3(0.040, 1.158, 0.120), "HEAD": Vector3(0.040, 1.533, 0.131),
			"ELB_L": Vector3(0.402, 1.088, -0.146), "HAND_L": Vector3(0.280, 0.960, 0.060), "ELB_R": Vector3(-0.380, 1.156, -0.150),
			"HAND_R": Vector3(-0.280, 0.960, 0.060), "KNEE_L": Vector3(0.153, 0.466, 0.120), "ANKLE_L": Vector3(0.150, 0.080, 0.000),
			"TOE_L": Vector3(0.165, 0.051, 0.174), "KNEE_R": Vector3(-0.138, 0.700, 0.359), "ANKLE_R": Vector3(-0.140, 0.360, 0.140),
			"TOE_R": Vector3(-0.150, 0.286, 0.300),
		}},
	"sad_slump": {"tags": ["exotic", "emotion:sadness"], "look": Vector3(0.00, -0.71, 0.71),
		"p": {
			"HIP_L": Vector3(0.100, 0.810, 0.000), "HIP_R": Vector3(-0.100, 0.810, 0.000), "SH_L": Vector3(0.170, 1.274, 0.151),
			"SH_R": Vector3(-0.170, 1.274, 0.151), "CHEST": Vector3(0.000, 1.103, 0.173), "HEAD": Vector3(0.000, 1.470, 0.249),
			"ELB_L": Vector3(0.265, 0.929, 0.050), "HAND_L": Vector3(0.140, 0.740, 0.200), "ELB_R": Vector3(-0.284, 0.943, 0.027),
			"HAND_R": Vector3(-0.140, 0.740, 0.200), "KNEE_L": Vector3(0.124, 0.432, 0.107), "TOE_L": Vector3(0.145, 0.015, 0.121),
			"KNEE_R": Vector3(-0.124, 0.432, 0.107), "TOE_R": Vector3(-0.145, 0.015, 0.121),
		}},
	"sad_face_in_hands": {"tags": ["exotic", "emotion:sadness"], "look": Vector3(0.00, -0.80, 0.60),
		"p": {
			"HIP_L": Vector3(0.100, 0.800, -0.030), "HIP_R": Vector3(-0.100, 0.800, -0.030), "SH_L": Vector3(0.170, 1.242, 0.176),
			"SH_R": Vector3(-0.170, 1.242, 0.176), "CHEST": Vector3(0.000, 1.069, 0.178), "HEAD": Vector3(0.000, 1.424, 0.298),
			"ELB_L": Vector3(0.114, 1.166, 0.535), "HAND_L": Vector3(0.055, 1.404, 0.418), "ELB_R": Vector3(-0.128, 1.131, 0.528),
			"HAND_R": Vector3(-0.055, 1.404, 0.418), "KNEE_L": Vector3(0.125, 0.432, 0.107), "TOE_L": Vector3(0.145, 0.015, 0.120),
			"KNEE_R": Vector3(-0.125, 0.432, 0.107), "TOE_R": Vector3(-0.145, 0.015, 0.120),
		}},
	"sad_scuff": {"tags": ["exotic", "emotion:sadness", "shy"], "look": Vector3(-0.10, -0.80, 0.60),
		"p": {
			"SH_L": Vector3(0.170, 1.320, 0.085), "SH_R": Vector3(-0.170, 1.320, 0.085), "CHEST": Vector3(0.000, 1.154, 0.131),
			"HEAD": Vector3(0.000, 1.528, 0.155), "ELB_L": Vector3(0.291, 1.055, -0.145), "HAND_L": Vector3(0.030, 0.980, -0.160),
			"ELB_R": Vector3(-0.320, 1.066, -0.141), "HAND_R": Vector3(-0.030, 0.980, -0.160), "KNEE_L": Vector3(0.120, 0.451, 0.052),
			"KNEE_R": Vector3(-0.116, 0.504, 0.204), "ANKLE_R": Vector3(-0.120, 0.100, 0.200), "TOE_R": Vector3(-0.108, 0.123, 0.375),
		}},
	"fear_cower": {"tags": ["exotic", "emotion:fear"], "look": Vector3(0.00, -0.29, 0.96),
		"p": {
			"HIP_L": Vector3(0.100, 0.640, -0.040), "HIP_R": Vector3(-0.100, 0.640, -0.040), "SH_L": Vector3(0.170, 1.111, 0.086),
			"SH_R": Vector3(-0.170, 1.111, 0.086), "CHEST": Vector3(0.000, 0.941, 0.118), "HEAD": Vector3(0.000, 1.312, 0.175),
			"ELB_L": Vector3(0.244, 1.125, 0.450), "HAND_L": Vector3(0.070, 1.292, 0.325), "ELB_R": Vector3(-0.262, 1.153, 0.443),
			"HAND_R": Vector3(-0.050, 1.352, 0.355), "KNEE_L": Vector3(0.152, 0.386, 0.255), "ANKLE_L": Vector3(0.170, 0.100, -0.030),
			"TOE_L": Vector3(0.193, -0.004, 0.111), "KNEE_R": Vector3(-0.152, 0.386, 0.255), "ANKLE_R": Vector3(-0.170, 0.100, -0.030),
			"TOE_R": Vector3(-0.193, -0.004, 0.111),
		}},
	"fear_back_away": {"tags": ["exotic", "emotion:fear"], "look": Vector3(0.00, 0.00, 1.00),
		"p": {
			"HIP_L": Vector3(0.100, 0.820, -0.080), "HIP_R": Vector3(-0.100, 0.820, -0.080), "SH_L": Vector3(0.170, 1.297, -0.181),
			"SH_R": Vector3(-0.170, 1.297, -0.181), "CHEST": Vector3(0.000, 1.160, -0.076), "HEAD": Vector3(0.000, 1.516, -0.194),
			"ELB_L": Vector3(0.240, 1.204, 0.171), "HAND_L": Vector3(0.150, 1.320, 0.400), "ELB_R": Vector3(-0.262, 1.176, 0.157),
			"HAND_R": Vector3(-0.150, 1.320, 0.400), "KNEE_L": Vector3(0.122, 0.451, 0.053), "KNEE_R": Vector3(-0.124, 0.430, -0.038),
			"ANKLE_R": Vector3(-0.130, 0.080, -0.240), "TOE_R": Vector3(-0.146, 0.014, -0.077),
		}},
	"fear_tremble": {"tags": ["exotic", "emotion:fear"], "look": Vector3(0.20, 0.00, 0.98),
		"p": {
			"HIP_L": Vector3(0.100, 0.770, 0.000), "HIP_R": Vector3(-0.100, 0.770, 0.000), "SH_L": Vector3(0.170, 1.255, 0.051),
			"SH_R": Vector3(-0.170, 1.255, 0.051), "CHEST": Vector3(0.000, 1.092, 0.109), "HEAD": Vector3(0.000, 1.467, 0.107),
			"ELB_L": Vector3(0.013, 1.200, 0.383), "HAND_L": Vector3(0.030, 1.400, 0.200), "ELB_R": Vector3(-0.043, 1.097, 0.362),
			"HAND_R": Vector3(-0.030, 1.360, 0.210), "KNEE_L": Vector3(0.049, 0.431, 0.193), "ANKLE_L": Vector3(0.100, 0.080, 0.000),
			"TOE_L": Vector3(0.121, 0.021, 0.165), "KNEE_R": Vector3(-0.049, 0.431, 0.193), "ANKLE_R": Vector3(-0.100, 0.080, 0.000),
			"TOE_R": Vector3(-0.121, 0.021, 0.165),
		}},
	"disgust_turn_away": {"tags": ["exotic", "emotion:disgust"], "look": Vector3(0.83, 0.11, 0.55),
		"p": {
			"HIP_L": Vector3(0.090, 0.831, -0.042), "HIP_R": Vector3(-0.090, 0.849, 0.042), "SH_L": Vector3(0.170, 1.308, -0.136),
			"SH_R": Vector3(-0.137, 1.338, 0.008), "CHEST": Vector3(0.043, 1.176, 0.023), "HEAD": Vector3(0.039, 1.541, -0.063),
			"ELB_L": Vector3(0.189, 1.028, 0.107), "HAND_L": Vector3(0.000, 1.200, 0.200), "ELB_R": Vector3(-0.439, 1.155, 0.121),
			"HAND_R": Vector3(-0.420, 1.400, 0.300), "KNEE_L": Vector3(0.116, 0.451, 0.053), "KNEE_R": Vector3(-0.112, 0.457, 0.026),
			"TOE_R": Vector3(-0.144, 0.052, 0.126),
		}},
	"disgust_hold_nose": {"tags": ["exotic", "emotion:disgust"], "upper_only": true, "look": Vector3(0.24, 0.10, 0.97),
		"p": {
			"SH_L": Vector3(0.170, 1.326, -0.043), "SH_R": Vector3(-0.170, 1.326, -0.043), "CHEST": Vector3(0.000, 1.177, 0.045),
			"HEAD": Vector3(0.000, 1.545, -0.028), "ELB_L": Vector3(0.388, 1.136, 0.191), "HAND_L": Vector3(0.280, 1.350, 0.320),
			"ELB_R": Vector3(-0.135, 1.291, 0.325), "HAND_R": Vector3(-0.010, 1.520, 0.170),
		}},
	"excite_jump": {"tags": ["exotic", "emotion:excitement", "emotion:joy"], "look": Vector3(0.00, 0.29, 0.96),
		"p": {
			"HIP_L": Vector3(0.070, 0.840, 0.000), "HIP_R": Vector3(-0.130, 0.840, 0.000), "SH_L": Vector3(0.140, 1.327, -0.026),
			"SH_R": Vector3(-0.200, 1.327, -0.026), "CHEST": Vector3(-0.030, 1.175, 0.057), "HEAD": Vector3(-0.030, 1.545, -0.003),
			"ELB_L": Vector3(0.193, 1.686, 0.051), "HAND_L": Vector3(0.150, 1.950, 0.100), "ELB_R": Vector3(-0.281, 1.680, 0.056),
			"HAND_R": Vector3(-0.150, 1.950, 0.100), "KNEE_L": Vector3(0.145, 0.622, 0.318), "ANKLE_L": Vector3(0.130, 0.320, 0.050),
			"TOE_L": Vector3(0.140, 0.222, 0.197), "KNEE_R": Vector3(-0.135, 0.451, 0.054), "TOE_R": Vector3(-0.145, 0.039, 0.125),
		}},
	"excite_fists": {"tags": ["exotic", "emotion:excitement"], "look": Vector3(0.00, 0.00, 1.00),
		"p": {
			"HIP_L": Vector3(0.100, 0.780, 0.000), "HIP_R": Vector3(-0.100, 0.780, 0.000), "SH_L": Vector3(0.170, 1.263, 0.068),
			"SH_R": Vector3(-0.170, 1.263, 0.068), "CHEST": Vector3(0.000, 1.098, 0.120), "HEAD": Vector3(0.000, 1.473, 0.131),
			"ELB_L": Vector3(0.172, 0.940, 0.251), "HAND_L": Vector3(0.120, 1.200, 0.310), "ELB_R": Vector3(-0.185, 0.921, 0.211),
			"HAND_R": Vector3(-0.120, 1.200, 0.310), "KNEE_L": Vector3(0.147, 0.438, 0.187), "ANKLE_L": Vector3(0.170, 0.080, 0.000),
			"TOE_L": Vector3(0.188, 0.022, 0.166), "KNEE_R": Vector3(-0.147, 0.438, 0.187), "ANKLE_R": Vector3(-0.170, 0.080, 0.000),
			"TOE_R": Vector3(-0.188, 0.022, 0.166),
		}},
	"excite_star": {"tags": ["exotic", "emotion:excitement", "emotion:joy"], "look": Vector3(0.00, 0.20, 0.98),
		"p": {
			"HIP_L": Vector3(0.100, 0.790, 0.000), "HIP_R": Vector3(-0.100, 0.790, 0.000), "SH_L": Vector3(0.170, 1.278, 0.000),
			"SH_R": Vector3(-0.170, 1.278, 0.000), "CHEST": Vector3(0.000, 1.122, 0.074), "HEAD": Vector3(0.000, 1.494, 0.033),
			"ELB_L": Vector3(0.470, 1.486, -0.067), "HAND_L": Vector3(0.620, 1.680, 0.050), "ELB_R": Vector3(-0.472, 1.465, -0.106),
			"HAND_R": Vector3(-0.620, 1.680, 0.050), "KNEE_L": Vector3(0.227, 0.449, 0.148), "ANKLE_L": Vector3(0.340, 0.090, 0.000),
			"TOE_L": Vector3(0.360, 0.053, 0.172), "KNEE_R": Vector3(-0.227, 0.449, 0.148), "ANKLE_R": Vector3(-0.340, 0.090, 0.000),
			"TOE_R": Vector3(-0.360, 0.053, 0.172),
		}},
	"facepalm": {"tags": ["exotic", "emotion:embarrassment"], "upper_only": true, "look": Vector3(0.00, -0.37, 0.93),
		"p": {
			"SH_L": Vector3(0.170, 1.320, 0.085), "SH_R": Vector3(-0.170, 1.320, 0.085), "CHEST": Vector3(0.000, 1.154, 0.131),
			"HEAD": Vector3(0.000, 1.528, 0.155), "ELB_L": Vector3(0.286, 1.033, -0.119), "HAND_L": Vector3(0.250, 0.821, 0.048),
			"ELB_R": Vector3(-0.119, 1.276, 0.450), "HAND_R": Vector3(-0.020, 1.518, 0.295),
		}},
	"mic_self": {"tags": ["normal", "mic"], "upper_only": true,
		"p": {
			"ELB_R": Vector3(-0.209, 1.044, 0.235), "HAND_R": Vector3(-0.050, 1.300, 0.200),
		}},
	"mic_out": {"tags": ["normal", "mic", "dir:left"], "upper_only": true,
		"p": {
			"ELB_R": Vector3(-0.089, 1.225, 0.347), "HAND_R": Vector3(0.080, 1.360, 0.560),
		}},
	"gyoji_declare": {"tags": ["gyoji", "banzuke"], "look": Vector3(0.01, 0.15, 0.99),
		"p": {
			"ELB_R": Vector3(-0.520, 1.439, 0.053), "HAND_R": Vector3(-0.651, 1.712, 0.072), "KNEE_L": Vector3(0.086, 0.450, 0.047),
			"TOE_L": Vector3(0.145, 0.044, 0.126), "KNEE_R": Vector3(-0.159, 0.453, 0.030), "ANKLE_R": Vector3(-0.205, 0.060, -0.055),
			"TOE_R": Vector3(-0.219, 0.049, 0.121),
		}},
	"gyoji_hakkeyoi": {"tags": ["gyoji", "banzuke"], "look": Vector3(-0.65, -0.00, 0.76),
		"p": {
			"HIP_L": Vector3(0.103, 0.596, 0.011), "HIP_R": Vector3(-0.097, 0.596, 0.011), "SH_L": Vector3(0.173, 1.084, 0.011),
			"SH_R": Vector3(-0.167, 1.084, 0.011), "CHEST": Vector3(0.003, 0.928, 0.085), "HEAD": Vector3(0.003, 1.300, 0.044),
			"ELB_L": Vector3(0.362, 0.811, 0.177), "HAND_L": Vector3(0.110, 0.778, 0.272), "ELB_R": Vector3(-0.398, 0.794, -0.009),
			"HAND_R": Vector3(-0.661, 0.893, 0.108), "KNEE_L": Vector3(0.290, 0.340, 0.243), "ANKLE_L": Vector3(0.197, 0.057, -0.030),
			"TOE_L": Vector3(0.360, 0.001, 0.008), "KNEE_R": Vector3(-0.338, 0.368, 0.222), "ANKLE_R": Vector3(-0.199, 0.072, -0.015),
			"TOE_R": Vector3(-0.366, 0.014, 0.001),
		}},
	"gyoji_ready": {"tags": ["gyoji", "banzuke"],
		"p": {
			"HIP_L": Vector3(0.103, 0.682, -0.145), "HIP_R": Vector3(-0.097, 0.682, -0.145), "SH_L": Vector3(0.173, 1.170, -0.145),
			"SH_R": Vector3(-0.167, 1.170, -0.145), "CHEST": Vector3(0.003, 1.014, -0.071), "HEAD": Vector3(0.003, 1.386, -0.112),
			"ELB_L": Vector3(0.336, 0.837, -0.156), "HAND_L": Vector3(0.243, 0.582, -0.145), "ELB_R": Vector3(-0.383, 0.882, -0.054),
			"HAND_R": Vector3(-0.167, 0.842, 0.155), "KNEE_L": Vector3(0.184, 0.416, 0.133), "TOE_L": Vector3(0.145, 0.000, 0.116),
			"KNEE_R": Vector3(-0.193, 0.417, 0.129), "TOE_R": Vector3(-0.148, 0.001, 0.116),
		}},
	"gyoji_bow": {"tags": ["gyoji", "banzuke"], "look": Vector3(0.01, -0.40, 0.91),
		"p": {
			"HIP_L": Vector3(0.100, 0.820, -0.070), "HIP_R": Vector3(-0.100, 0.820, -0.070), "SH_L": Vector3(0.170, 1.194, 0.243),
			"SH_R": Vector3(-0.170, 1.194, 0.243), "CHEST": Vector3(0.000, 1.026, 0.200), "HEAD": Vector3(0.000, 1.338, 0.408),
			"ELB_L": Vector3(0.312, 0.871, 0.126), "HAND_L": Vector3(0.130, 0.670, 0.110), "ELB_R": Vector3(-0.344, 0.888, 0.124),
			"HAND_R": Vector3(-0.130, 0.673, 0.110), "KNEE_L": Vector3(0.159, 0.450, 0.050), "TOE_L": Vector3(0.145, 0.039, 0.125),
			"KNEE_R": Vector3(-0.141, 0.450, 0.056), "TOE_R": Vector3(-0.145, 0.038, 0.125),
		}},
}


static func names() -> Array:
	return POSES.keys()
