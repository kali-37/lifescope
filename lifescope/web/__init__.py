"""Local web dashboard for LifeScope.

A dependency-free dashboard served from the standard library: :mod:`lifescope.web.api`
turns the analytics read-path into JSON, :mod:`lifescope.web.server` serves that
JSON plus a static, framework-free TypeScript/HTML/CSS frontend over a
localhost-bound :class:`http.server.ThreadingHTTPServer`.
"""

from __future__ import annotations
