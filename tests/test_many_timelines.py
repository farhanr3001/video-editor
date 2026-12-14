import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from kinetic_cut import project_timelines,recovery_store
from kinetic_cut.close_guard import document_key
from kinetic_cut.model import Project,MediaItem,TimelineItem,Caption


def project(root,count=30):
    media=[MediaItem('m',str(Path(root)/'clip.mp4'),'video','Clip',100)]
    p=Project(name='Many',media=media,timeline=[TimelineItem('v','m','video_1',0,5)]); p.ensure_track_model()
    for n in range(count):
        one=Project(active_timeline_id=f't{n}',timeline_name=f'Cut {n}',timeline_number=n+2,timeline=[TimelineItem(f'v{n}','m','video_1',n,5,effects=[dict(name='Attach Image',image=str(Path(root)/'art.png'))])],captions=[Caption(f'c{n}',0,1,f'Words {n}')])
        one.ensure_track_model(); p.other_timelines.append(project_timelines.capture(one))
    return p


class ManyTimelinesTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name); self.addCleanup(self.temp.cleanup)
    def test_saved_files_hold_every_timeline_and_reopen_the_same(self):
        for portable in (False,True):
            p=project(self.root); p.portable_media=portable; path=self.root/f'{portable}.kcut'; p.save(path); raw=json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual([r['name'] for r in raw['other_timelines']],[f'Cut {n}' for n in range(30)])
            self.assertEqual(raw['other_timelines'][4]['data']['timeline'][0]['effects'][0]['image'],'art.png' if portable else str(self.root/'art.png'))
            again=Project.load(path); self.assertEqual(again.other_timelines[7]['data']['captions'],p.other_timelines[7]['data']['captions'])
            self.assertEqual(Path(again.other_timelines[4]['data']['timeline'][0]['effects'][0]['image']),(self.root/'art.png').resolve() if portable else self.root/'art.png')
            self.assertEqual(p.other_timelines[4]['data']['timeline'][0]['effects'][0]['image'],str(self.root/'art.png'))
    def test_saving_again_only_writes_what_changed(self):
        p=project(self.root); path=self.root/'a.kcut'; p.save(path); real=json.dumps; made=[]
        with patch.object(project_timelines.json,'dumps',side_effect=lambda value,**k:(made.append(value),real(value,**k))[1]):
            p.timeline[0].gain_db=-3; copy.deepcopy(p).save(path); self.assertEqual(len(made),1)
            p.switch_timeline('t3'); p.save(path); self.assertEqual(len(made),3)
        self.assertEqual(len(json.loads(path.read_text())['other_timelines']),30)
    def test_copies_share_parked_timelines_but_exports_of_them_do_not(self):
        p=project(self.root,3); other=copy.deepcopy(p); self.assertIs(other.other_timelines[0],p.other_timelines[0])
        payload=p.to_dict(); payload['other_timelines'][0]['data']['timeline'][0]['start']=99; payload['other_timelines'][0]['name']='x'
        self.assertEqual((p.other_timelines[0]['name'],p.other_timelines[0]['data']['timeline'][0]['start']),('Cut 0',0)); self.assertIs(type(payload['other_timelines'][0]),dict)
        other.switch_timeline('t1'); other.timeline[0].start=50; self.assertEqual(next(r for r in p.other_timelines if r['id']=='t1')['data']['timeline'][0]['start'],1)
    def test_unsaved_changes_are_noticed_in_any_timeline(self):
        p=project(self.root,5); before=document_key(p); self.assertEqual(before,document_key(copy.deepcopy(p)))
        p.other_timelines[3]['data']['playhead']=9; self.assertEqual(before,document_key(p))
        p.switch_timeline('t2'); p.timeline[0].gain_db=-5; p.switch_timeline('timeline_1'); self.assertNotEqual(before,document_key(p))
    def test_recovery_keeps_every_timeline_without_rereading_its_own_file(self):
        with patch.object(recovery_store,'root',return_value=self.root/'recovery'):
            p=project(self.root); token=recovery_store.session(); path=recovery_store.save(p,token); self.assertEqual(len(json.loads(path.read_text())['other_timelines']),30)
            stamp=path.stat().st_mtime_ns; self.assertEqual(recovery_store.save(copy.deepcopy(p),token),path); self.assertEqual(path.stat().st_mtime_ns,stamp)
            p.switch_timeline('t9'); p.timeline[0].gain_db=-4; p.switch_timeline('timeline_1'); real=json.loads
            with patch.object(recovery_store.json,'loads',side_effect=lambda t,*a,**k:real(t,*a,**k) if len(t)<400 else self.fail('read back the recovery file')):recovery_store.save(p,token)
            row=next(r for r in json.loads(path.read_text())['other_timelines'] if r['id']=='t9'); self.assertEqual(row['data']['timeline'][0]['gain_db'],-4)
            self.assertEqual(Project.load(path).other_timelines[0]['name'],'Cut 0')


if __name__=='__main__':unittest.main()
