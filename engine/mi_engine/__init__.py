"""Matekos Illusztrátor: the Python engine of the desktop app. The app runs `python -m mi_engine.bridge`.

The figure engine itself (solver, checks, renderer, the model pipeline, prompts, examples, fonts) lives
in core/ as plain modules that import each other by name, exactly as on the command line; importing
this package puts core/ on the module path.
"""
import os
import sys

CORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "core")
if CORE not in sys.path:
    sys.path.insert(0, CORE)
