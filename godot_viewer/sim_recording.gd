extends RefCounted
## A simulation run once and recorded, so playing and scrubbing only look up
## stored frames. For the visual-only simulations stepped on the replay clock
## (gyoji.gd, crowd.gd's knocked-over spectators): the owner steps its
## simulation by `dt` and push()es a snapshot of whatever its drawing needs
## after each step (frame k is the state at k * dt). run() steps it on, to a
## time and then ahead within a time budget, so by the time the playhead gets
## somewhere it is usually recorded already. Anything that changes the
## simulation's inputs (a new replay, a shove, another crowd) clear()s it and
## the owner starts again from its first state.

var dt := 1.0 / 120.0
var frames: Array = []
var done := false              # the owner said there is nothing more to record


func _init(step_dt := 1.0 / 120.0) -> void:
	dt = step_dt


func clear() -> void:
	frames.clear()
	done = false


func push(snapshot) -> void:
	frames.append(snapshot)


## The last recorded time (-dt with nothing recorded).
func end_t() -> float:
	return (frames.size() - 1) * dt


## Step the owner (`step`: steps once and pushes a frame) until time `t` is
## recorded (at most `max_steps`), then on ahead up to `until` while under
## `budget_usec` microseconds. Returns whether t is recorded.
func run(step: Callable, t: float, until: float, budget_usec: int, max_steps := 2400) -> bool:
	var n := 0
	while end_t() < t - 1e-9 and n < max_steps and not done:
		step.call()
		n += 1
	var t0 := Time.get_ticks_usec()
	while end_t() < until - 1e-9 and not done and Time.get_ticks_usec() - t0 < budget_usec:
		step.call()
	return end_t() >= t - 1e-9 or done


## The two frames around time t and how far between them: [a, b, share].
func pair(t: float) -> Array:
	if frames.is_empty():
		return [null, null, 0.0]
	var f := clampf(t / dt, 0.0, float(frames.size() - 1))
	var i0 := int(floor(f))
	var i1 := mini(i0 + 1, frames.size() - 1)
	return [frames[i0], frames[i1], f - i0]
