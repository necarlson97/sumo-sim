## `-- --gpu-bench=S` (replay viewer): vsync off, a second to settle, then S
## seconds of the window's measured GPU and CPU render times; prints the mean and
## median of each and quits. Run it once per setting to compare them (as
## the screen outlines against `--outlines=hull`).
extends Node

var seconds := 5.0
var _t := 0.0
var _gpu: Array[float] = []
var _cpu: Array[float] = []


func _ready() -> void:
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)


func _process(delta: float) -> void:
	_t += delta
	if _t < 1.0:
		return
	var vp := get_viewport().get_viewport_rid()
	_gpu.append(RenderingServer.viewport_get_measured_render_time_gpu(vp))
	_cpu.append(RenderingServer.viewport_get_measured_render_time_cpu(vp))
	if _t >= 1.0 + seconds:
		print("gpu-bench %s  frames %d  gpu mean %.3f ms median %.3f ms  cpu mean %.3f ms  size %s" % [
			" ".join(OS.get_cmdline_user_args()), _gpu.size(), _mean(_gpu), _median(_gpu), _mean(_cpu),
			get_viewport().get_visible_rect().size])
		get_tree().quit()


func _mean(a: Array[float]) -> float:
	var s := 0.0
	for v in a:
		s += v
	return s / maxf(a.size(), 1)


func _median(a: Array[float]) -> float:
	var b := a.duplicate()
	b.sort()
	return b[b.size() / 2] if b.size() > 0 else 0.0
