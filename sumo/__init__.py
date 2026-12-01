# Importing sumo opts the process out of Windows power throttling (EcoQoS), which would park
# it on the E-cores at ~1/3 speed: every script and spawned worker that imports sumo runs on
# the P-cores however it was launched (sumo/full_speed.py, docs/cpu_cores.md).
from .full_speed import opt_out as _opt_out

_opt_out()
