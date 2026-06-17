"""Analytics: turn stored snapshots into productivity reports.

* :mod:`lifescope.analytics.ranges`  — resolve CLI date selectors to a date span
* :mod:`lifescope.analytics.queries` — aggregate the DB into a plain report dict
* :mod:`lifescope.analytics.report`  — render / export that report dict
"""

from lifescope.analytics.ranges import RangeSpec, resolve_range

__all__ = ["RangeSpec", "resolve_range"]
