"""Run acceptance pytest without blocking Windows WMI metadata queries.

Only platform metadata uses Python's standard Windows fallback. Test selection,
assertions, reports and the application under test remain unchanged.
"""
import runpy
import sys

if sys.platform == "win32":
    sys.modules["_wmi"] = None
    if "platform" in sys.modules:
        sys.modules["platform"]._wmi = None

if __name__ == "__main__":
    runpy.run_module("pytest", run_name="__main__")
