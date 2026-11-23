extends Node
## `-- --sky-watch=S[,DIR]`: a diagnostic for the sky flicker. The replay
## viewer pauses and this watches the top 40% of the screen (the sky) for S
## seconds, comparing each frame with the last at low resolution. A jump
## (mean change over JUMP) prints a line and saves both frames,
## DIR/sky_jump_NNNN_a.png (before) and _b.png (after); every ~5 s it prints
## the largest change seen, so a quiet run says so. Then it quits.

const JUMP := 0.01
const W := 96
const H := 22

var seconds := 60.0
var out_dir := "user://"
var _prev: Image
var _prev_full: Image
var _frame := 0
var _start := 0
var _peak := 0.0
var _last_report := 0
var _jumps := 0


func _ready() -> void:
	_start = Time.get_ticks_msec()
	_last_report = _start


func _process(_delta: float) -> void:
	_frame += 1
	if _frame < 30:          # (let shaders compile and things settle)
		return
	var full := get_viewport().get_texture().get_image()
	var top := full.get_region(Rect2i(0, 0, full.get_width(), int(full.get_height() * 0.4)))
	var small := top.duplicate() as Image
	small.resize(W, H, Image.INTERPOLATE_BILINEAR)
	if _prev:
		var d := 0.0
		for y in H:
			for x in W:
				var a := small.get_pixel(x, y)
				var b := _prev.get_pixel(x, y)
				d += absf(a.r - b.r) + absf(a.g - b.g) + absf(a.b - b.b)
		d /= float(W * H * 3)
		_peak = maxf(_peak, d)
		if d > JUMP:
			_jumps += 1
			var stem := out_dir.path_join("sky_jump_%04d" % _frame)
			_prev_full.save_png(stem + "_a.png")
			full.save_png(stem + "_b.png")
			print("SKYJUMP frame %d at %.1f s: mean change %.4f -> %s_[ab].png" % [_frame, (Time.get_ticks_msec() - _start) / 1000.0, d, stem])
	_prev = small
	_prev_full = full
	var now := Time.get_ticks_msec()
	if now - _last_report > 5000:
		print("sky-watch %.0f s: frame %d, largest change %.4f, jumps %d" % [(now - _start) / 1000.0, _frame, _peak, _jumps])
		_peak = 0.0
		_last_report = now
	if now - _start > seconds * 1000.0:
		print("sky-watch done: %d jumps in %d frames" % [_jumps, _frame])
		get_tree().quit()
