import copy
import unittest
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
import numpy as np
from kinetic_cut.audio_continuity import spans, cached_spans, interval_key, export_items
from kinetic_cut.model import Project, TimelineItem
from kinetic_cut.model import MediaItem


class AudioContinuityTests(unittest.TestCase):
    def setUp(self):
        self.p = Project(timeline=[TimelineItem('a', 'm', 'audio_1', 2, 3, in_point=8)])

    def test_untouched_splits_keep_the_original_interval_and_model(self):
        key = interval_key(self.p.timeline[0])
        self.p.split('a', 3.1)
        self.p.split(self.p.timeline[-1].id, 4.4)
        before = self.p.to_dict()
        result = spans(self.p)
        self.assertEqual(len({id(x) for x in result.values()}), 1)
        self.assertEqual(interval_key(result['a']), key)
        self.assertEqual(self.p.to_dict(), before)
        self.assertEqual(len(list(export_items(self.p))), 1)

    def test_only_source_and_timeline_continuity_can_join(self):
        a = self.p.timeline[0]
        right = TimelineItem('b', 'm', 'audio_1', 5, 2, in_point=11)
        self.p.timeline.append(right)
        self.p.audio_tracks.append('audio_2')
        self.assertEqual(len({id(x) for x in spans(self.p).values()}), 1)
        for field, value in [('start', 5.0001), ('in_point', 11.0001), ('media_id', 'other'),
                             ('track', 'audio_2'), ('gain_db', -6), ('speed', 2), ('pan', .5),
                             ('pitch_cents', 3), ('ear_left', 0), ('muted', True), ('role', 'music'),
                             ('fade_in', .1), ('effects', [{'name': 'Radio Voice'}])]:
            with self.subTest(field=field):
                original = copy.deepcopy(getattr(right, field))
                try:
                    setattr(right, field, value)
                    self.assertEqual(len({id(x) for x in spans(self.p).values()}), 2)
                finally:
                    setattr(right, field, original)
        a.fade_out = .1
        self.assertEqual(len({id(x) for x in spans(self.p).values()}), 2)

    def test_outer_fades_remain_on_the_outer_edges(self):
        self.p.timeline[0].fade_in = .2
        self.p.timeline.append(TimelineItem('b', 'm', 'audio_1', 5, 2, in_point=11, fade_out=.4))
        result = spans(self.p)
        self.assertIs(result['a'], result['b'])
        self.assertEqual((result['a'].duration, result['a'].fade_in, result['a'].fade_out), (5, .2, .4))

    def test_edit_invalidates_cache_without_rescanning_during_playback(self):
        first, cache = cached_spans(self.p)
        self.assertIs(cached_spans(self.p, cache)[0], first)
        self.p.timeline[0].in_point += .1
        self.assertIsNot(cached_spans(self.p, cache)[0], first)
        other = copy.deepcopy(self.p)
        self.assertIsNot(cached_spans(other, cache)[0], first)

    def test_overlapping_clips_and_muted_sections_are_not_swallowed(self):
        self.p.timeline.extend([TimelineItem('b','m','audio_1',3,2,in_point=9),
                                TimelineItem('c','m','audio_1',5,2,in_point=11,muted=True)])
        self.assertEqual(len(list(export_items(self.p))),3)

    def test_video_lanes_are_excluded(self):
        self.p.timeline.append(TimelineItem('v','m','video_1',2,3,in_point=8))
        self.assertNotIn('v',spans(self.p))

    def test_processed_preview_duration_is_identical_after_fractional_split(self):
        for fps in (30,60):
            for duration in (59/fps,3):
                with self.subTest(fps=fps,duration=duration):
                    p=Project(timeline=[TimelineItem('a','m','audio_1',0,duration,speed=1.345,pitch_semitones=2)])
                    original=repr(spans(p)['a'].duration)
                    p.split('a',duration*.37)
                    self.assertEqual(repr(spans(p)['a'].duration),original)


class AudioBoundaryExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'signal.wav'
        self.pcm=np.repeat((8000*np.sin(np.arange(96000)*2*np.pi*997/48000)).astype('<i2')[:,None],2,axis=1)
        with wave.open(str(self.path),'wb') as stream:
            stream.setnchannels(2);stream.setsampwidth(2);stream.setframerate(48000);stream.writeframes(self.pcm.tobytes())
        self.p=Project(media=[MediaItem('m',str(self.path),'audio','Signal',2,has_audio=True)],
                       timeline=[TimelineItem('a','m','audio_1',0,1.8)])
        self.ffmpeg=shutil.which('ffmpeg')
        if self.ffmpeg is None:self.skipTest('FFmpeg is required for real export sample comparisons')

    def rendered(self,codec='pcm_s16le'):
        from kinetic_cut.rendergraph import append_audio
        args=[self.ffmpeg,'-v','error','-nostdin'];filters=[]
        label=append_audio(self.p,args,filters,0,self.p.duration)
        output=Path(self.temp.name)/('result.wav' if codec=='pcm_s16le' else 'result.m4a')
        subprocess.run(args+['-filter_complex',';'.join(filters),'-map',f'[{label}]','-c:a',codec,'-y',str(output)],check=True,capture_output=True,timeout=20)
        return subprocess.run([self.ffmpeg,'-v','error','-i',str(output),'-f','s16le','-acodec','pcm_s16le','pipe:1'],check=True,capture_output=True,timeout=20).stdout

    def test_many_fractional_splits_export_bit_identically_to_unsplit(self):
        for codec in ('pcm_s16le','aac'):
            with self.subTest(codec=codec):
                self.p.timeline=[TimelineItem('a','m','audio_1',0,1.8)]
                reference=self.rendered(codec)
                for stamp in (.17329,.42812,.90071,1.13509,1.63123):
                    item=next(i for i in self.p.timeline if i.start<stamp<i.start+i.duration)
                    self.p.split(item.id,stamp)
                self.assertEqual(self.rendered(codec),reference)

    def test_different_files_join_on_an_exact_sample_without_added_silence(self):
        # Not a millisecond boundary: the old adelay rounded this by 17 samples.
        cut=31217
        second=Path(self.temp.name)/'second.wav';second.write_bytes(self.path.read_bytes())
        self.p.media.append(MediaItem('n',str(second),'audio','Second',2,has_audio=True))
        self.p.timeline=[TimelineItem('a','m','audio_1',0,cut/48000),
                         TimelineItem('b','n','audio_1',cut/48000,1.8-cut/48000,in_point=cut/48000)]
        actual=np.frombuffer(self.rendered(),dtype='<i2').reshape(-1,2)
        np.testing.assert_array_equal(actual,self.pcm[:len(actual)])
