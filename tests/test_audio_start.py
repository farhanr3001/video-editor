import time,unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication
from kinetic_cut.model import Project,MediaItem,TimelineItem


class AudioStartTests(unittest.TestCase):
    """Sound after an edit, a seek or Play: one clean start, never a chain of jumps."""
    def setUp(self):
        from kinetic_cut.ui import MainWindow
        QApplication.instance() or QApplication([]); self.w=w=MainWindow(); w.autosave_timer.stop(); self.t=w.transport
        self.addCleanup(lambda:(setattr(self.t,'decoders',{}),w.close(),w.deleteLater(),QApplication.processEvents()))
        for target in (patch.object(w,'start_worker'),patch('kinetic_cut.missing_media.unavailable',return_value=False)):target.start(); self.addCleanup(target.stop)
        p=Project(media=[MediaItem('m','take.wav','audio','take',60,has_audio=True)],timeline=[TimelineItem('a','m','audio_1',0,20,in_point=5)]); p.ensure_track_model()
        w.set_project(p); self.now=100.; clock=patch('kinetic_cut.transport.time.monotonic',side_effect=lambda:self.now); clock.start(); self.addCleanup(clock.stop)
        self.players=[]
        def create(key,media,video,path):
            if not path and self.t._reuse_audio_decoder(key,media):return
            player=Mock(); player.position.return_value=5000; player._transport_key=key; player._source_path=media.path
            player.mediaStatus.return_value=QMediaPlayer.LoadedMedia; player.playbackState.return_value=QMediaPlayer.PausedState
            values={}; output=Mock(); output.setProperty.side_effect=values.__setitem__; output.property.side_effect=values.get
            self.players.append(player); self.t.decoders[key]=(player,output,None)
        make=patch.object(self.t,'create_decoder',side_effect=create); make.start(); self.addCleanup(make.stop)
        for key in list(self.t.decoders):self.t.retire_decoder(key)
        self.t._trim_idle_audio(); self.t.sync(True); self.player=self.players[-1]; self.key=next(iter(self.t.decoders))

    def test_clock_waits_for_the_sound_and_never_forever(self):
        self.t.play(); self.t.timer.stop(); self.now+=.4; self.t.tick(); self.assertEqual(self.t.position,0)
        self.t._meter_last[self.key]=self.now; self.t.tick(); self.assertAlmostEqual(self.t.position,0,3)
        self.now+=.2; self.t.tick(); self.assertAlmostEqual(self.t.position,.2,3)
        self.t.pause(); self.t._meter_last.clear(); self.t.play(); self.t.timer.stop(); at=self.t.position
        self.now+=1.05; self.t.tick(); self.now+=.1; self.t.tick(); self.assertAlmostEqual(self.t.position,at+.1,3)

    def test_late_position_reports_do_not_restart_the_sound(self):
        self.t.play(); self.t.timer.stop(); self.t._meter_last[self.key]=self.now; self.t.tick(); self.player.setPosition.reset_mock()
        for _ in range(25):  # One second in which the player still reports its starting point.
            self.now+=.04; self.t._meter_last[self.key]=self.now; self.t.tick()
        self.player.setPosition.assert_not_called()

    def test_lasting_drift_is_still_corrected_but_not_in_a_loop(self):
        self.t.play(); self.t.timer.stop(); self.t._meter_last[self.key]=self.now; self.t.tick(); self.player.setPosition.reset_mock()
        for _ in range(100):
            self.now+=.04; self.player.position.return_value=round(5000+(self.t.position-.6)*1000); self.t.tick()
        self.assertIn(self.player.setPosition.call_count,(1,2)); self.assertGreater(self.player.setPosition.call_args.args[0],5000+1000)

    def test_an_edit_jumps_inside_the_open_file(self):
        for name in ('invokeMethod',):
            stop=patch('kinetic_cut.transport.QMetaObject.'+name); stop.start(); self.addCleanup(stop.stop)
        self.w.project.timeline[0].in_point=12; self.w.project.touch(); self.t.sync(); self.t.sync()
        self.w.project.timeline[0].in_point=20; self.w.project.touch(); self.t.sync()
        self.assertEqual(len(self.players),2,'opened once more, then reused'); self.assertIn(self.players[0]._transport_key,self.t.decoders)
        self.w.project.timeline=[]; self.w.project.touch(); self.t.sync(); self.t.sync(); self.assertEqual(self.t._idle_audio,[],'an unused file is closed')


if __name__=='__main__':unittest.main()
