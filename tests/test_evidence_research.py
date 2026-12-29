"""Include the portable skill's own checks in repository-wide discovery."""
from pathlib import Path
import unittest


def load_tests(loader, tests, pattern):
    directory = Path(__file__).resolve().parents[1] / 'skills' / 'evidence-research' / 'evals'
    # Nested discovery can change the caller's top-level path on Python 3.9.
    suite = unittest.TestLoader().discover(str(directory), pattern='test_*.py', top_level_dir=str(directory))
    if not suite.countTestCases():
        raise RuntimeError('No evidence-research tests discovered')
    return suite
