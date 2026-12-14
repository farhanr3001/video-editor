import unittest
from kinetic_cut.caption_names import fix_text,fix_words,settle_tiny_words,trim_silent_stretch


class CaptionNameTests(unittest.TestCase):
    def test_every_heard_spelling(self):
        for heard in ('kai senat','Kai Senat','kaisenet','Kaisenet','Kai Sonat','kai cinat','Kaisen','Ky Senate','Kai-Senat','kysenat','Kai Cenat','kai sennett','Kai Zenat','Kai sanat'):
            self.assertEqual(fix_text(f'that {heard} stream'),'that Kai Cenat stream',heard)
        self.assertEqual(fix_text("KAI SENAT! Kaisenet's chat, Kai Senat."),"KAI CENAT! Kai Cenat's chat, Kai Cenat.")
    def test_other_words_stay(self):
        for text in ('Jujutsu Kaisen is good','the Senate voted','Kai sent it','Kyle said so','Kai, send that clip','kind of sent','Kai is here','a kite set it','skyscene at night','okay son at least'):self.assertEqual(fix_text(text),text)
    def test_times_are_kept_and_a_joined_word_is_shared(self):
        words=fix_words([dict(text='a',start=0,end=1),dict(text='Kaisenet,',start=1,end=2,confidence=.9),dict(text='kai',start=3,end=3.2),dict(text='senat.',start=3.2,end=3.7)])
        self.assertEqual([(w['text'],round(w['start'],2),round(w['end'],2)) for w in words],[('a',0,1),('Kai',1,1.4),('Cenat,',1.4,2),('Kai',3,3.2),('Cenat.',3.2,3.7)])
        self.assertEqual(words[2]['confidence'],.9)
    def test_tiny_words_use_only_free_time(self):
        words=settle_tiny_words([dict(text='my',start=0,end=.02),dict(text='god',start=.05,end=.07),dict(text='x',start=1,end=1.5)])
        self.assertEqual([round(w['end'],2) for w in words],[.05,.17,1.5])

    def test_a_stretched_word_gives_back_only_clear_silence(self):
        import numpy as np
        rng=np.random.default_rng(1); audio=rng.normal(0,.0005,16000*8)
        for a,b in ((1.,1.6),(4.,4.4),(5.4,6.)):audio[int(a*16000):int(b*16000)]+=rng.normal(0,.1,int(b*16000)-int(a*16000))
        tail,lead,both,short=[dict(text='x',start=a,end=b) for a,b in ((1.,3.5),(2.,4.4),(4.,6.),(1.,2.1))]
        for w in (tail,lead,both,short):trim_silent_stretch([w],audio)
        self.assertAlmostEqual(tail['end'],1.68,delta=.03); self.assertEqual(tail['start'],1.)
        self.assertAlmostEqual(lead['start'],3.96,delta=.03); self.assertEqual(lead['end'],4.4)
        self.assertEqual([(w['start'],w['end']) for w in (both,short)],[(4.,6.),(1.,2.1)]); self.assertEqual(trim_silent_stretch([dict(text='x',start=0,end=3)],None)[0]['end'],3)
    def test_saved_transcripts_get_the_names_too(self):
        import json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from kinetic_cut import transcripts
        from kinetic_cut.model import MediaItem
        with tempfile.TemporaryDirectory() as folder,patch.object(transcripts.config,'CACHE_DIR',Path(folder)):
            source=Path(folder)/'a.wav'; source.write_bytes(b'x'); media=MediaItem('m',str(source),'audio','a',5,has_audio=True)
            stamp=transcripts.identity(media,{}); path=transcripts.cache_path(stamp); path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(source=stamp,timing='word',segments=[dict(start=0,end=2,text='a Kaisenet stream',words=[dict(text='a',start=0,end=.5),dict(text='Kaisenet',start=.5,end=1.5),dict(text='stream',start=1.5,end=2)])])),encoding='utf-8'); before=path.read_bytes()
            row=transcripts.load(media,{})['segments'][0]; self.assertEqual((row['text'],[w['text'] for w in row['words']]),('a Kai Cenat stream',['a','Kai','Cenat','stream'])); self.assertEqual(path.read_bytes(),before)


if __name__=='__main__':unittest.main()
