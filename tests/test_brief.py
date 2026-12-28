import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / 'skills/independent-production/scripts/brief.py'
spec = importlib.util.spec_from_file_location('brief', SCRIPT)
brief = importlib.util.module_from_spec(spec)
spec.loader.exec_module(brief)


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / 'source.txt').write_bytes(b'original\ntext\n')
        (self.root / 'image.bin').write_bytes(bytes(range(256)))
        self.data = {'kind': 'website', 'mode': 'new', 'task': 'First line\n두 번째 줄',
                     'criteria': ['One', 'Two'], 'constraints': ['Keep it'],
                     'sources': ['source.txt', 'image.bin'],
                     'candidates': {'a': 'outcome-first', 'b': 'sources-first'}}
        self.source = self.root / 'brief.json'
        self.run = self.root / 'run'

    def write(self, data=None):
        self.source.write_text(json.dumps(self.data if data is None else data), encoding='utf-8')

    def create(self):
        self.write()
        brief.prepare(self.source, self.run)

    def test_content_and_order(self):
        self.create()
        for candidate in ('a', 'b'):
            for name in ('source.txt', 'image.bin'):
                self.assertEqual((self.root / name).read_bytes(), (self.run / candidate / 'inputs' / name).read_bytes())
            prompt = (self.run / candidate / 'PROMPT.md').read_text()
            self.assertIn(self.data['task'], prompt)
            for item in self.data['criteria'] + self.data['constraints']:
                self.assertIn(item, prompt)
        a = (self.run / 'a/PROMPT.md').read_text()
        b = (self.run / 'b/PROMPT.md').read_text()
        self.assertLess(a.index('# Assignment'), a.index('# Materials'))
        self.assertLess(b.index('# Materials'), b.index('# Assignment'))
        brief.verify(self.run)

    def test_logo_revision(self):
        self.data.update(kind='logo', mode='revise', baseline=['image.bin'], sources=['source.txt'])
        self.create()
        prompt = (self.run / 'a/PROMPT.md').read_text()
        self.assertIn('inputs/image.bin', prompt)
        self.assertIn('Preserve only the specified baseline', prompt)
        self.assertIn('editable vectors', prompt)
        self.assertNotIn('## References', prompt)
        brief.verify(self.run)

    def test_nested_sources_references_and_working_files(self):
        nested = self.root / 'project' / 'assets'
        nested.mkdir(parents=True)
        (nested / 'source.txt').write_bytes(b'nested')
        self.data['sources'] = ['project/assets/source.txt']
        self.data['references'] = ['image.bin']
        self.create()
        prompt = (self.run / 'a/PROMPT.md').read_text()
        self.assertIn('inputs/project/assets/source.txt', prompt)
        self.assertIn('Inspect all supplied references', prompt)
        self.assertIn('actual viewport sizes', prompt)
        self.assertIn('what remains unverified', prompt)
        self.assertIn('Leave private inputs out', prompt)
        (self.run / 'a/result').mkdir()
        (self.run / 'a/result/output').write_text('result')
        (self.run / 'a/work.txt').write_text('work')
        brief.verify(self.run)

    def test_installed_skill_and_source_repository(self):
        project = self.root / 'project'
        install = project / '.agents/skills/example/scripts'
        install.mkdir(parents=True)
        installed_script = install / 'brief.py'
        installed_script.touch()
        self.write()
        with mock.patch.object(brief, '__file__', str(installed_script)):
            brief.prepare(self.source, project / 'run')
            with self.assertRaises(brief.Invalid):
                brief.prepare(self.source, install.parent / 'run')
        source = self.root / 'repo'
        (source / '.git').mkdir(parents=True)
        (source / 'tests').mkdir()
        (source / 'tests/test_brief.py').touch()
        source_scripts = source / 'skills/independent-production/scripts'
        source_scripts.mkdir(parents=True)
        with mock.patch.object(brief, '__file__', str(source_scripts / 'brief.py')):
            with self.assertRaises(brief.Invalid):
                brief.prepare(self.source, source / 'run')

    def test_aliases_and_symlinks(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        self.write()
        brief.prepare(alias / 'brief.json', alias / 'run')
        brief.verify(alias / 'run')
        link = self.root / 'link'
        link.symlink_to(self.root / 'source.txt')
        self.data['sources'] = ['link']
        self.write()
        with self.assertRaises(brief.Invalid):
            brief.prepare(self.source, self.root / 'other')
        destination = self.root / 'destination'
        destination.symlink_to(self.root / 'missing')
        with self.assertRaises(brief.Invalid):
            brief.prepare(self.source, destination)

    def test_root_entries_and_read_error(self):
        self.create()
        (self.run / 'extra').mkdir()
        with self.assertRaises(brief.Invalid):
            brief.verify(self.run)
        (self.run / 'extra').rmdir()
        with mock.patch.object(brief.os, 'walk', side_effect=PermissionError('unreadable')):
            with self.assertRaises(PermissionError):
                brief.verify(self.run)

    def test_tampering(self):
        for name, value in [('a/inputs/source.txt', b'changed'), ('a/PROMPT.md', b'changed'),
                            ('b/inputs/extra', b'extra')]:
            with self.subTest(name=name):
                self.create()
                (self.run / name).write_bytes(value)
                with self.assertRaises(brief.Invalid):
                    brief.verify(self.run)
                import shutil
                shutil.rmtree(self.run)

    def test_missing_and_link(self):
        self.create()
        item = self.run / 'a/inputs/source.txt'
        item.unlink()
        with self.assertRaises(brief.Invalid):
            brief.verify(self.run)
        item.symlink_to(self.root / 'source.txt')
        with self.assertRaises(brief.Invalid):
            brief.verify(self.run)

    def test_invalid_briefs_and_no_output(self):
        variants = []
        for path in ('../source.txt', '/source.txt', '.hidden', 'C:/source.txt', 'x/../source.txt',
                     'brief.json', 'CON.txt', 'folder/LPT1.bin'):
            data = copy.deepcopy(self.data)
            data['sources'] = [path]
            variants.append(data)
        for field, value in [('candidates', {'../x': 'outcome-first'}), ('baseline', ['source.txt']),
                             ('mode', 'revise'), ('extra', True), ('sources', ['source.txt', 'source.txt']),
                             ('sources', ['Source.txt', 'source.TXT']),
                             ('sources', ['Folder', 'folder/file']), ('candidates', {'con': 'outcome-first'})]:
            data = copy.deepcopy(self.data)
            data[field] = value
            variants.append(data)
        for data in variants:
            with self.subTest(data=data):
                self.write(data)
                with self.assertRaises((brief.Invalid, OSError)):
                    brief.prepare(self.source, self.run)
                self.assertFalse(self.run.exists())

    def test_duplicate_json_and_overwrite(self):
        self.source.write_text('{"kind":"logo","kind":"website"}')
        with self.assertRaises(brief.Invalid):
            brief.prepare(self.source, self.run)
        self.create()
        with self.assertRaises(brief.Invalid):
            brief.prepare(self.source, self.run)


if __name__ == '__main__':
    unittest.main()
