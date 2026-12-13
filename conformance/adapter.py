"""Conformance adapter for the specification runner: one request on stdin, one result on stdout.

It only calls the installed package's public API (``dhrithi.conformance.main``); the runner starts
it with its own ``sys.executable``, so run the runner with an interpreter where ``dhrithi`` is
installed.
"""

from dhrithi.conformance import main

raise SystemExit(main())
