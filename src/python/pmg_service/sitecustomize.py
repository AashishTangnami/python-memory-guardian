"""Startup hook for service profiling (pmg_profiler/service.py). Put this folder on PYTHONPATH and set
PMG_PROFILE=1, PMG_PROFILE_OUT and PMG_PROFILE_ENTRY; every Python process that starts with that
environment then profiles calls of the entry function. Without PMG_PROFILE=1 it does nothing.

Python imports the first `sitecustomize` module on sys.path at start-up, so this one would hide one that
the image already has: after setting up, it imports that one too.

A process manager that sets its own PYTHONPATH for its workers drops this folder. Then copy (or mount) this
file into the interpreter's site-packages instead, which is always on sys.path, and set
PMG_PROFILE_HELPERS to the folder that holds pmg_profiler (src/python).
"""
import os
import sys


def _chain():
    """Import the sitecustomize that this one hides, if there is one."""
    here = os.path.dirname(os.path.abspath(__file__))
    saved = sys.path[:]
    own = sys.modules.pop("sitecustomize", None)
    try:
        sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != here]
        import importlib
        importlib.import_module("sitecustomize")
    except ImportError:
        pass
    finally:
        sys.path[:] = saved
        if own is not None:
            sys.modules["sitecustomize"] = own


def _start():
    if os.environ.get("PMG_PROFILE") != "1":
        return
    # The folder that holds pmg_profiler: src/python, beside this file's folder, unless this file was
    # copied elsewhere (site-packages) and PMG_PROFILE_HELPERS says where the profiler is.
    helpers = (os.environ.get("PMG_PROFILE_HELPERS", "").strip()
               or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if not os.path.isfile(os.path.join(helpers, "pmg_profiler", "service.py")):
        sys.stderr.write(f"[pmg] service profiling is not on: no pmg_profiler in {helpers}; set PMG_PROFILE_HELPERS\n")
        return
    if helpers not in sys.path:
        sys.path.append(helpers)
    try:
        from pmg_profiler import service
        config = service.config_from_env()
        if config is not None:
            service.install(config)
    except Exception as error:          # never stop a service over its profiler
        sys.stderr.write(f"[pmg] service profiling is not on: {error}\n")


_start()
_chain()
