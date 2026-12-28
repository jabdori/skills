"""Include the portable skill's own checks in repository-wide discovery."""
from pathlib import Path


def load_tests(loader, tests, pattern):
    directory = Path(__file__).resolve().parents[1] / 'skills' / 'evidence-research' / 'evals'
    suite = loader.discover(str(directory), pattern='test_research.py', top_level_dir=str(directory))
    if not suite.countTestCases():
        raise RuntimeError('No evidence-research tests discovered')
    return suite
