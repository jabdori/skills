"""Keep the previous study tools testable outside the installed skill."""
from pathlib import Path
import unittest


def load_tests(loader, tests, pattern):
    directory = Path(__file__).resolve().parents[1] / 'archive' / 'research-v3' / 'evals'
    # Nested discovery can change the caller's top-level path on Python 3.9.
    suite = unittest.TestLoader().discover(str(directory), pattern='test_*.py', top_level_dir=str(directory))
    if not suite.countTestCases():
        raise RuntimeError('No archived research tool tests discovered')
    return suite
