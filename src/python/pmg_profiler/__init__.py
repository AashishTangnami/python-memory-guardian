"""Python Memory Guardian's runtime profiler. pmg_profile.py is the entry point.

The runner owns process orchestration. Backends collect data, and the report builder consumes
detached measurements. Load each required helper before target execution, since the target can
change sys.path. Optional dependencies load only when selected.
"""
