# Importing sumo opts the process out of Windows power throttling (EcoQoS), which would park
# it on the E-cores at ~1/3 speed: every script and spawned worker that imports sumo runs on
# the P-cores however it was launched (sumo/full_speed.py, docs/cpu_cores.md).
from .full_speed import opt_out as _opt_out
import os as _os

# numpy's OpenBLAS sets aside buffers for every core as it loads: ~490 MB committed a process
# (16 threads), which nothing here uses (the env's matrices are tiny; torch has its own threads).
# Across an A/B's 26 training processes that was ~12.5 GB of commit charge, and running out of it
# crashed both leg_ik arms (MuJoCo "Could not allocate memory", 2026-12-14). Set before numpy
# loads; spawned workers inherit it. Set the variable yourself to override.
_os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

_opt_out()
