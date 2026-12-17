"""How the time of an operation grows with its input, measured so that a loaded host does not decide it.

Timing one small run against one large run compares two windows of different length. Under a parallel
test run the short one (a few milliseconds) ends before the scheduler takes the CPU away, while the long
one is interrupted in every round, and a linear operation then reads as a quadratic one. So the small
input is run as often as it takes to handle as many items as one large run: both windows last about as
long on a linear operation, and a busy host slows both alike.
"""

from __future__ import annotations

import sys
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["cost_growth_per_item"]

#: Off Windows the thread's CPU time, which leaves out the time the thread waited for a CPU. Windows
#: keeps the wall clock: its thread time advances in 15.6 ms ticks, longer than some of the runs.
_CLOCK = time.perf_counter if sys.platform == "win32" else time.thread_time


def _seconds(work: Callable[[], object], repeats: int) -> float:
    started = _CLOCK()
    for _ in range(repeats):
        work()
    return _CLOCK() - started


def cost_growth_per_item(
    prepare: Callable[[int], Callable[[], object]], *, small: int, large: int, rounds: int = 5
) -> float:
    """Return how many times more one item costs at *large* items than at *small* items.

    About 1 for a linear operation, about ``large / small`` for a quadratic one.

    Args:
        prepare: Builds the input for a number of items (not timed) and returns the operation to time;
            that operation must be repeatable.
        small: The small number of items.
        large: The large number of items, a multiple of *small*.
        rounds: How often both are timed, in turn; the fastest of each counts.
    """
    repeats, rest = divmod(large, small)
    if rest or repeats < 2:
        raise ValueError(f"large must be a multiple of small, got {small} and {large}")
    small_work, large_work = prepare(small), prepare(large)
    small_work()  # warm-up: the first run pays one-off costs
    timings = [(_seconds(small_work, repeats), _seconds(large_work, 1)) for _ in range(rounds)]
    return min(timing[1] for timing in timings) / min(timing[0] for timing in timings)
