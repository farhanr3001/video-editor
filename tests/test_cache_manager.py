import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QImage, QColor
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from kinetic_cut.cache_manager import scan, clear, CacheManagerDialog


class CacheManagerTests(unittest.TestCase):
    def close_window(self,window):
        # Retire each owned window before another test changes the global theme.
        import time
        from PySide6.QtCore import QEvent,QEventLoop,QTimer
        window.close();deadline=time.monotonic()+10
        while (window.isVisible() or window._workers) and time.monotonic()<deadline:
            loop=QEventLoop();QTimer.singleShot(10,loop.quit);loop.exec()
        self.assertFalse(window._workers);self.assertFalse(window.isVisible())
        window.deleteLater();QApplication.sendPostedEvents(None,QEvent.DeferredDelete);QApplication.processEvents()

    def test_confirmed_cache_clear_invalidates_owned_preview_renderer(self):
        from kinetic_cut.ui import MainWindow
        from PySide6.QtWidgets import QMessageBox
        window=MainWindow();window.autosave_timer.stop()
        try:
            dialog=CacheManagerDialog(window);check=dialog.rows['compounds'][0];check.setEnabled(True);check.setChecked(True)
            gpu=Mock()
            with patch.object(window.preview,'gpu',gpu),patch('kinetic_cut.cache_manager.clear',return_value=(1,10)),patch.object(QMessageBox,'question',return_value=QMessageBox.Yes),patch.object(QMessageBox,'information'):
                dialog.clear_selected();self.assertTrue(dialog.wait_for_clear());gpu.invalidate_caches.assert_called_once_with()
            dialog.close()
        finally:self.close_window(window)

    def test_graphics_engine_is_visible_and_removable_even_when_incomplete(self):
        from kinetic_cut.ui import MainWindow
        from kinetic_cut import feature_packs
        with tempfile.TemporaryDirectory() as directory:
            data=Path(directory);root=data/'components/ai-enhance-v1';(root/'models').mkdir(parents=True)
            (root/'models/realesr-general-x4v3.pth').write_bytes(b'partial download')
            window=MainWindow();window.autosave_timer.stop()
            try:
                original=feature_packs.component_root
                with patch.object(feature_packs,'component_root',side_effect=lambda key:root if key=='graphics' else data/'missing'/key),patch('kinetic_cut.config.DATA_DIR',data):
                    dialog=CacheManagerDialog(window)
                    self.assertIn('graphics',dialog.component_rows);self.assertEqual(dialog.component_rows['graphics'][0].text(),'NVIDIA graphics engine')
                    feature_packs.remove('graphics');self.assertFalse(root.exists());dialog.refresh();self.assertTrue(dialog.component_rows['graphics'][0].isHidden());dialog.close()
            finally:self.close_window(window)
    def test_clearing_runs_off_the_interface_and_holds_the_window_open(self):
        import threading
        from kinetic_cut.ui import MainWindow
        from PySide6.QtWidgets import QMessageBox
        window=MainWindow();window.autosave_timer.stop();gate=threading.Event();where=[]
        def slow(progress=None):
            where.append(threading.current_thread() is threading.main_thread());progress(0,900);gate.wait(20);return 900,10
        try:
            dialog=CacheManagerDialog(window);self.assertTrue(dialog.wait_for_scan())
            dialog.recovery_check.setEnabled(True);dialog.recovery_check.setChecked(True);dialog.show()
            with patch('kinetic_cut.recovery_store.clear_inactive',side_effect=slow),patch.object(QMessageBox,'question',return_value=QMessageBox.Yes),patch.object(QMessageBox,'information') as told:
                dialog.clear_selected();told.assert_not_called()
                self.assertFalse(dialog.done_button.isEnabled());dialog.reject();dialog.close();self.assertTrue(dialog.isVisible())
                gate.set();self.assertTrue(dialog.wait_for_clear());told.assert_called_once()
            self.assertEqual(where,[False]);self.assertTrue(dialog.done_button.isEnabled());self.assertFalse(dialog.recovery_check.isChecked())
            dialog.close();self.assertFalse(dialog.isVisible())
        finally:gate.set();self.close_window(window)

    def test_compound_previews_go_when_replaced_or_unused(self):
        import os,time
        from kinetic_cut.cache_manager import prune_compounds,clear_on_exit,remove_retired
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);folder=root/'compounds';folder.mkdir();now=time.time()
            for name,age in (('old-solid.mkv',4),('new-solid.mkv',1),('new-audio.mkv',1),('notes.txt',9)):
                (folder/name).write_bytes(b'1234');os.utime(folder/name,(now-age*86400,)*2)
            self.assertEqual(prune_compounds(root=root),(1,4));self.assertEqual({p.name for p in folder.iterdir()},{'new-solid.mkv','new-audio.mkv','notes.txt'})
            clear_on_exit({'clear_playback_cache_on_exit':False},root,power={},compounds={'new-solid.mkv'});self.assertTrue((folder/'new-solid.mkv').is_file())
            clear_on_exit({},root,power={},compounds={'new-solid.mkv'});self.assertEqual({p.name for p in folder.iterdir()},{'new-audio.mkv','notes.txt'})
            (root/'ai-enhance/a').mkdir(parents=True);(root/'ai-enhance/a/0.png').write_bytes(b'1');remove_retired(root).join(10)
            self.assertFalse((root/'ai-enhance').exists());self.assertIsNone(remove_retired(root))

    def test_only_previews_replaced_by_a_later_edit_are_superseded(self):
        from types import SimpleNamespace
        from kinetic_cut.compound_ui import CompoundController as C
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory);state=SimpleNamespace(_seen=set(),_current={});one,two=SimpleNamespace(id='one'),SimpleNamespace(id='two')
            import os
            (folder/'a-solid.mkv').write_bytes(b'1');os.utime(folder/'a-solid.mkv',(1,1))
            C._note(state,one,folder/'a-audio.mkv',folder/'a-solid.mkv');C._note(state,two,folder/'c-solid.mkv')
            self.assertGreater((folder/'a-solid.mkv').stat().st_mtime,1000,'A preview in use must not look idle')
            self.assertEqual(C.superseded(state),set())
            C._note(state,one,folder/'b-audio.mkv',folder/'b-solid.mkv');self.assertEqual(C.superseded(state),{'a-audio.mkv','a-solid.mkv'})
            C._note(state,one,folder/'a-audio.mkv',folder/'a-solid.mkv');self.assertEqual(C.superseded(state),{'b-audio.mkv','b-solid.mkv'},'Undo makes the earlier one current again')

    def test_file_menu_placement_and_three_theme_palette(self):
        from kinetic_cut.ui import MainWindow
        window=MainWindow(); window.autosave_timer.stop()
        try:
            file_menu=window.menuBar().actions()[0].menu()
            self.assertEqual([action.text() for action in file_menu.actions()[-6:] if not action.isSeparator()],
                             ['Cache Manager…','Optional downloads…','Check for updates…','UI Themes…','Exit'])
            for theme in ('default','final_cut_obsidian','ableton_gray'):
                window.apply_theme(theme,save=False)
                dialog=CacheManagerDialog(window)
                self.assertEqual(dialog.palette().color(QPalette.Window),
                                 QApplication.instance().palette().color(QPalette.Window))
                self.assertEqual(set(dialog.rows),{'transcripts','edit-reviews','motion-renders','thumbs','proxies','waveforms','compounds','vision-renders','face-swap','projects','audio-preview','update-downloads'})
                self.assertFalse(dialog.recovery_check.isChecked())
                dialog.close();dialog.deleteLater()
                from PySide6.QtCore import QEvent
                QApplication.sendPostedEvents(None,QEvent.DeferredDelete);QApplication.processEvents()
        finally:
            self.close_window(window)
    def test_only_regenerable_allowlisted_files_are_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('thumbs/a.jpg','thumbs/notes.txt','tts/voice.mp3',
                         'recovered/project.kcut','vision-analysis/1/faces.json',
                         'motion-renders/overlay.mkv','motion-renders/scene.json',
                         'audio-preview-123.wav','ordinary.wav'):
                target = root/name
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(b'abc')
            self.assertEqual(scan(root)['thumbs'],(1,3))
            self.assertEqual(scan(root)['audio-preview'],(1,3))
            self.assertEqual(scan(root)['motion-renders'],(1,3))
            self.assertEqual(clear(['thumbs','audio-preview','motion-renders'],root),(3,9))
            for name in ('thumbs/notes.txt','tts/voice.mp3','recovered/project.kcut',
                         'vision-analysis/1/faces.json','motion-renders/scene.json','ordinary.wav'):
                self.assertTrue((root/name).is_file(), name)
            with self.assertRaises(ValueError):
                clear(['recovered'],root)

    def test_symlinks_are_not_traversed(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root=Path(directory); (root/'thumbs').mkdir()
            target=Path(outside)/'keep.jpg'; target.write_bytes(b'keep')
            try:(root/'thumbs'/'outside.jpg').symlink_to(target)
            except (OSError,NotImplementedError):self.skipTest('symlink privilege unavailable')
            self.assertEqual(clear(['thumbs'],root),(0,0))
            self.assertEqual(target.read_bytes(),b'keep')

    def test_missing_video_thumbnail_rebuilds_without_blocking_pool(self):
        from kinetic_cut.ui import MainWindow
        from kinetic_cut.model import MediaItem, Project
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'clip.mp4'; source.write_bytes(b'source')
            thumb=Path(directory)/'rebuilt.png'
            picture=QImage(32,18,QImage.Format_RGB32); picture.fill(QColor('blue')); picture.save(str(thumb))
            media=MediaItem('cache-video',str(source),'video','clip',1,32,18,thumbnail=str(Path(directory)/'missing.png'))
            window=MainWindow(); window.autosave_timer.stop(); window.show()
            try:
                with patch('kinetic_cut.media.make_thumbnail',return_value=str(thumb)) as make:
                    window.set_project(Project(media=[media]))
                    from PySide6.QtCore import QEventLoop,QTimer
                    for _ in range(100):
                        if media.thumbnail==str(thumb):break
                        loop=QEventLoop();QTimer.singleShot(10,loop.quit);loop.exec()
                    self.assertEqual(media.thumbnail,str(thumb))
                    self.assertEqual(make.call_count,1)
                    self.assertEqual(make.call_args.args,(str(source),'video',window.settings.get('ffmpeg','ffmpeg')))
                    self.assertEqual(make.call_args.kwargs['timeout'],20)
                    self.assertTrue(callable(make.call_args.kwargs['cancel_check']))
            finally:
                self.close_window(window)
