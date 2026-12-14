"""Every app file and test file belongs to a feature in feature_map.json.

Adding a feature: list its files and tests. Removing one: delete its app files,
its tests, its saved-data hooks and its entry. These checks fail until both
sides agree, so a removed feature cannot leave its tests (or dead code) behind."""
import ast,json,re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


class FeatureMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.features=json.loads((ROOT/'tests/feature_map.json').read_text(encoding='utf-8'))
        cls.modules={p.stem:p for p in (ROOT/'kinetic_cut').glob('*.py')}
        cls.tests={p.stem for p in (ROOT/'tests').glob('test*.py')}
    def compare(self,key,present):
        listed={name for feature in self.features.values() for name in feature[key]}
        self.assertEqual(sorted(listed-present),[],'Listed but deleted: remove it from feature_map.json with its counterpart')
        self.assertEqual(sorted(present-listed),[],'Not linked to a feature in tests/feature_map.json')
    def test_every_app_file_belongs_to_a_feature(self):self.compare('app',set(self.modules))
    def test_every_test_belongs_to_a_feature(self):self.compare('tests',self.tests)
    def test_every_feature_has_both_code_and_tests(self):
        for name,feature in self.features.items():
            with self.subTest(name):self.assertTrue(feature['app']);self.assertTrue(feature['tests'])
    def test_no_app_file_is_reachable_only_from_tests(self):
        # Names inside strings count too: helper processes are started by name.
        words={n:set(re.findall(r'\w+',p.read_text(encoding='utf-8'))) for n,p in self.modules.items()}
        text=''.join(p.read_text(encoding='utf-8') for p in [*ROOT.glob('*.py'),*(ROOT/'scripts').glob('*.py')])
        found=set();waiting=[n for n in self.modules if n in set(re.findall(r'\w+',text))]
        while waiting:
            name=waiting.pop()
            if name in found:continue
            found.add(name);waiting+=[n for n in self.modules if n in words[name] and n not in found]
        self.assertEqual(sorted(set(self.modules)-found-{'__init__'}),[],'Dead app file: delete it and its tests')
    def test_test_classes_do_not_rerun_another_files_tests(self):
        owners={};bases=[]
        for name in self.tests:
            for node in ast.parse((ROOT/f'tests/{name}.py').read_text(encoding='utf-8')).body:
                if isinstance(node,ast.ClassDef):
                    if any(isinstance(f,ast.FunctionDef) and f.name.startswith('test') for f in node.body):owners.setdefault(node.name,set()).add(name)
                    bases+=[(name,node.name,ast.unparse(b).split('.')[-1]) for b in node.bases]
        repeated=[(f,c,b) for f,c,b in bases if b in owners and f not in owners[b]]
        self.assertEqual(repeated,[],'Share a fixture class without tests instead')


if __name__=='__main__':unittest.main()
