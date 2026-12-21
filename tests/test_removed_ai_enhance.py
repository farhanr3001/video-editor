"""AI Enhance was removed; its graphics engine stays for Vocal Only and captions."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from kinetic_cut import feature_packs,graphics_engine
from kinetic_cut.model import MediaItem,Project,TimelineItem


class RemovedEffectTests(unittest.TestCase):
    def test_effect_is_not_offered_anywhere(self):
        from kinetic_cut.component_ui import CATALOG as DOWNLOADS
        from kinetic_cut.effects import CATALOG
        self.assertNotIn('AI Enhance',[name for names in CATALOG.values() for name in names])
        self.assertNotIn('AI Enhance',[name for _,name,*_ in DOWNLOADS])

    def test_old_project_opens_without_the_effect_and_keeps_the_others(self):
        project=Project(media=[MediaItem('m','a.mp4','video','a',5)],timeline=[TimelineItem('i','m','video_1',0,5)])
        raw=project.to_dict();raw['timeline'][0]['effects']=[dict(name='AI Enhance',enabled=True),dict(name='Gaussian Blur',enabled=True)]
        self.assertEqual([effect['name'] for effect in Project.from_dict(raw).timeline[0].effects],['Gaussian Blur'])

    def test_engine_already_downloaded_for_ai_enhance_is_reused(self):
        with tempfile.TemporaryDirectory() as directory,patch('kinetic_cut.config.DATA_DIR',Path(directory)):
            root=feature_packs.component_root('graphics');self.assertEqual(root,graphics_engine.component_root());root.mkdir(parents=True)
            (root/'python.exe').write_bytes(b'');self.assertFalse(feature_packs.installed('graphics'))
            (root/'ready.json').write_text(json.dumps(dict(version=1,model_sha256='old',acceleration='CUDA')))
            self.assertTrue(feature_packs.installed('graphics'))
            from kinetic_cut.vocal_component import graphics_runtime
            self.assertEqual(graphics_runtime(),root)
            (root/'ready.json').write_text(json.dumps(dict(version=1,acceleration='DirectML')));self.assertIsNone(graphics_runtime())


if __name__=='__main__':unittest.main()
