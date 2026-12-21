import copy,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from kinetic_cut.compound_live import expand,can_expand
from kinetic_cut.compounds import create,decompose,needs_alpha,fills_frame,prepare,choose_form
from kinetic_cut.model import Project,MediaItem,TimelineItem,Caption,Transform
from kinetic_cut.process import run


def project(path='missing.mp4'):
    full=Transform(.5,.5,1)
    p=Project(media=[MediaItem('m',path,'video','clip',20,160,90,30,True)],
        timeline=[TimelineItem('v1','m','video_1',0,2,in_point=1,transform=copy.deepcopy(full),link_id='a'),TimelineItem('a1','m','audio_1',0,2,in_point=1,link_id='a'),
                  TimelineItem('v2','m','video_2',2,3,in_point=8,transform=copy.deepcopy(full),link_id='b'),TimelineItem('a2','m','audio_1',2,3,in_point=8,link_id='b')],
        captions=[Caption('c1',.5,1,'One'),Caption('c2',2.5,3,'Two'),Caption('other',4,4.5,'Free')])
    p.settings.width=160; p.settings.height=90; p.settings.fps=30; p.ensure_track_model()
    from kinetic_cut.caption_links import link
    link(p,p.captions[:2]); return p
def made(p=None):
    p=p or project(); asset,clips=create(p,{'v1','a1','v2','a2'},set(),'C'); return p,asset,next(c for c in clips if c.track in p.video_tracks)


class LiveTests(unittest.TestCase):
    def test_linked_captions_go_into_the_compound(self):
        p,asset,clip=made(); self.assertEqual([c.id for c in p.captions],['other']); child=Project.from_dict(asset.compound); self.assertEqual([c.id for c in child.captions],['c1','c2'])
        self.assertTrue(all(c.audio_link for c in child.captions)); from kinetic_cut.caption_links import follow
        self.assertFalse(follow(child,{i.id for i in child.timeline}))
    def test_placed_trimmed_and_split_compounds_use_their_clips(self):
        p,asset,clip=made(); before=p.to_dict(); scene,live=expand(p); self.assertEqual(p.to_dict(),before); self.assertEqual(list(live),[clip.id])
        rows=[(i.start,i.duration,i.in_point) for i in scene.timeline if '~' in i.id]; self.assertEqual(rows,[(0,2,1),(2,3,8)]); self.assertTrue(scene.item_by_id(clip.id).muted); self.assertFalse(clip.muted)
        self.assertEqual({c.text for c in scene.captions},{'One','Two','Free'})
        clip.start=10; clip.in_point=1; clip.duration=2; p.touch(); rows=[(i.start,i.duration,i.in_point) for i in expand(p)[0].timeline if '~' in i.id]; self.assertEqual(rows,[(10,1,2),(11,1,8)])
        lanes=expand(p)[0].video_tracks; inner=[t for t in lanes if '~' in t]; self.assertEqual([t.split('~')[-1] for t in inner],['video_1','video_2']); self.assertEqual(lanes.index(inner[0]),lanes.index(clip.track)+1)
    def test_changes_on_the_compound_need_one_picture(self):
        p,asset,clip=made(); child=Project.from_dict(asset.compound); self.assertTrue(can_expand(p,clip,child))
        for change in (lambda i:setattr(i.transform,'rotation',20.),lambda i:setattr(i.crop,'height',.5),lambda i:setattr(i.transform,'scale',1.2),lambda i:setattr(i,'opacity',50),lambda i:i.effects.append(dict(name='Gaussian Blur',enabled=True)),lambda i:setattr(i,'fade_in',.5)):
            item=copy.deepcopy(clip); change(item); self.assertFalse(can_expand(p,item,child))
        clip.crop.height=.5; self.assertFalse(expand(p)[1]); self.assertTrue(expand(p,lambda media:True)[1])
        # Captions of the compound must stay below anything placed over them.
        clip.crop.height=1.; top=p.add_track('video'); logo=TimelineItem('logo','m',top,0,5,transform=Transform(.5,.78,.3)); p.timeline.append(logo); self.assertFalse(expand(p)[1])
        logo.transform.y=.2; self.assertTrue(expand(p)[1])  # Elsewhere on the picture the order cannot be seen.
    def test_speed_is_passed_on_and_the_compound_itself_is_not_changed(self):
        p,asset,clip=made(); inner=copy.deepcopy(asset.compound); child=asset.compound['timeline']
        next(i for i in child if i['id']=='v2')['effects']=[dict(name='Punch Zoom',category='Visual FX',enabled=True,duration=1.,start_time=.4)]
        inner=copy.deepcopy(asset.compound); p.retime_items({i.id for i in p.timeline if i.media_id==asset.id},1.25); before=p.to_dict()
        scene,live=expand(p); self.assertEqual(list(live),[clip.id]); self.assertEqual(p.to_dict(),before); self.assertEqual(asset.compound,inner)
        rows=[(round(i.start,6),round(i.duration,6),i.in_point,i.speed) for i in scene.timeline if '~' in i.id]; self.assertEqual(rows,[(0,1.6,1,1.25),(1.6,2.4,8,1.25)])
        self.assertEqual([(round(c.start,6),round(c.end,6)) for c in scene.captions if c.text in ('One','Two')],[(.4,.8),(2.,2.4)])
        from kinetic_cut.visual_fx import evaluate_visual_fx
        fast=next(i for i in scene.timeline if i.id.endswith('v2')); slow=next(i for i in Project.from_dict(inner).timeline if i.id=='v2')
        for at in (.45,.7,1.1):self.assertAlmostEqual(evaluate_visual_fx(fast,at/1.25).delta_scale,evaluate_visual_fx(slow,at).delta_scale)
        # Trimmed and fast: the part before the cut is skipped at the new speed.
        next(i for i in child if i['id']=='v2')['effects']=[]
        clip.in_point=1.; clip.duration=1.6; p.touch(); rows=[(round(i.start,6),round(i.duration,6),round(i.in_point,6)) for i in expand(p)[0].timeline if '~' in i.id]; self.assertEqual(rows,[(0,.8,2),(.8,.8,8)])
        next(i for i in child if i['id']=='v2')['effects']=[dict(name='Film Grain',enabled=True)]; self.assertFalse(expand(p)[1])
    def test_moved_resized_and_cropped_compounds_use_their_clips(self):
        p=project(); p.captions=[]; p,asset,clip=made(p); clip.transform=Transform(.3,.6,.5); rows=[i for i in expand(p)[0].timeline if '~' in i.id]
        self.assertEqual([(round(i.transform.x,6),round(i.transform.y,6),i.transform.scale) for i in rows],[(.3,.6,.5)]*2)
        clip.crop.width=.5; rows=[i for i in expand(p)[0].timeline if '~' in i.id]; self.assertEqual([(i.crop.x,i.crop.width,round(i.transform.x,6)) for i in rows],[(0,.5,.3)]*2)
        next(i for i in asset.compound['timeline'] if i['id']=='v1')['effects']=[dict(name='Gaussian Blur',enabled=True)]; self.assertFalse(expand(p)[1])
        clip.crop.width=1.; self.assertTrue(expand(p)[1]); clip.transform.scale_y=.9; self.assertFalse(expand(p)[1])
    def test_compound_inside_a_compound(self):
        p,asset,clip=made(); outer,clips=create(p,{i.id for i in p.timeline},set(),'Outer'); scene,live=expand(p); self.assertEqual(len(live),1)
        self.assertEqual(sorted((i.start,i.duration) for i in scene.timeline if i.media_id=='m'),[(0,2),(2,3)])
    def test_new_compound_goes_to_the_first_free_layers(self):
        def build(ids,*others,**states):
            p=project(); p.captions=[]; p.add_track('video'); p.add_track('audio')
            for i in p.timeline:
                if i.id[0]=='v':i.track='video_3'
                else:i.track='audio_2'
            for name,track,start in others:p.timeline.append(TimelineItem(name,'m',track,start,2))
            for track,state in states.items():p.track_states[track].update(state)
            return [c.track for c in create(p,ids,set(),'C')[1]]
        every={'v1','a1','v2','a2'}
        self.assertEqual(build(every),['video_1','audio_1'])
        self.assertEqual(build(every,('later','video_1',9)),['video_1','audio_1'])
        self.assertEqual(build(every,('under','video_1',1),('music','audio_1',1)),['video_2','audio_2'])
        self.assertEqual(build(every,('under','video_2',1)),['video_3','audio_1'])  # Not behind a clip it was in front of.
        self.assertEqual(build(every,video_1=dict(locked=True),audio_1=dict(muted=True)),['video_2','audio_2'])
    def test_transparent_copy_only_when_something_shows_behind(self):
        p,asset,clip=made(); self.assertFalse(needs_alpha(p,asset)); self.assertTrue(fills_frame(Project.from_dict(asset.compound)))
        asset.compound['timeline'][0]['transform']['scale']=.5; self.assertFalse(needs_alpha(p,asset)); self.assertFalse(fills_frame(Project.from_dict(asset.compound)))
        p.timeline.append(TimelineItem('under','m','video_1',0,5,transform=Transform(.5,.5,1))); clip.track='video_2'; p.touch(); self.assertTrue(needs_alpha(p,asset))
    def test_decompose_puts_the_visible_part_back(self):
        p,asset,clip=made(); audio=next(i for i in p.timeline if i.media_id==asset.id and i.id!=clip.id)
        for i in (clip,audio):i.start=10; i.in_point=1; i.duration=3
        items,captions=decompose(p,clip.id); rows=sorted((p.item_by_id(i).track[:5],p.item_by_id(i).start,p.item_by_id(i).duration,p.item_by_id(i).in_point) for i in items)
        self.assertEqual(rows,[('audio',10,1,2),('audio',11,2,8),('video',10,1,2),('video',11,2,8)]); self.assertFalse(any(m.compound for m in p.media))
        two=next(c for c in p.captions if c.text=='Two'); self.assertAlmostEqual(two.start,11.5); self.assertTrue(two.audio_link)
        p,asset,clip=made(); clip.opacity=50
        with self.assertRaises(ValueError):decompose(p,clip.id)


class PackedTests(unittest.TestCase):
    def test_unpack_restores_colour_and_coverage(self):
        import numpy as np
        from kinetic_cut.matte import unpack
        pixels=np.zeros((4,3,4),'u1'); pixels[:2,:,:3]=(100,50,0); pixels[2:,0,:3]=255; pixels[2:,1,:3]=128
        out=unpack(pixels); self.assertEqual(out.shape,(2,3,4)); self.assertEqual(out[0,0].tolist(),[100,50,0,255]); self.assertEqual(out[0,1].tolist(),[199,100,0,128]); self.assertEqual(out[0,2].tolist(),[0,0,0,0])
    def test_see_through_never_falls_back_to_the_processor(self):
        from kinetic_cut import compounds,exporter
        p,asset,clip=made(); asset.has_alpha=True
        with patch.object(compounds,'graphics_encoder',return_value=True):
            target=compounds.asset_path(asset); self.assertTrue(target.name.endswith('-matte.mkv'))
        from kinetic_cut.gpu_export import Unsupported
        with tempfile.TemporaryDirectory() as folder,patch('kinetic_cut.gpu_export.prepare_recipe',side_effect=Unsupported('blend mode Add')),patch('kinetic_cut.vision_effects.prepare_export',return_value={}),patch('kinetic_cut.export_process.render') as processor:
            with self.assertRaisesRegex(RuntimeError,'blend mode Add'):exporter._export_prepared(p,str(Path(folder)/'x.mp4'),exporter.PRESETS['YouTube Shorts · Quality'],True,'NVIDIA','ffmpeg',None,None,False,False,True)
            processor.assert_not_called()


class RealRenderTests(unittest.TestCase):
    def setUp(self):
        self.ffmpeg=shutil.which('ffmpeg')
        if not self.ffmpeg:self.skipTest('needs ffmpeg')
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root=Path(self.temp.name); self.source=self.root/'s.mp4'
        run([self.ffmpeg,'-v','error','-y','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=20','-f','lavfi','-i','sine=440:d=20','-shortest',str(self.source)],check=True,capture_output=True)
    def frame(self,path,at):
        import numpy as np
        return np.frombuffer(run([self.ffmpeg,'-v','error','-i',str(path),'-vf',f"select='eq(n,{round(at*30)})'",'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True,check=True).stdout,'u1').astype(int)
    def render(self,p,name):
        from kinetic_cut.exporter import export,PRESETS,automatic_encoder
        export(p,str(self.root/name),PRESETS['YouTube Shorts · Quality'],True,automatic_encoder(self.ffmpeg,'h264'),self.ffmpeg); return self.root/name
    def same(self,a,b,limit=4.):self.assertEqual(a.size,b.size); self.assertLess(abs(a-b).mean(),limit)
    def test_see_through_compound_looks_like_its_clips(self):
        from kinetic_cut import compounds
        if not compounds.graphics_encoder():self.skipTest('needs an NVIDIA card')
        def scene(nested,**change):
            p=project(str(self.source)); p.captions=[]; p.timeline=p.timeline[:2]
            p.timeline[0].transform=Transform(.4,.45,.5); p.timeline[0].track='video_2'
            p.timeline.append(TimelineItem('under','m','video_1',0,2,in_point=9,transform=Transform(.5,.5,1)))
            if nested:asset,clips=create(p,{'v1','a1'},set(),'C'); top=next(c for c in clips if c.track in p.video_tracks)
            else:asset=None; top=p.timeline[0]
            for name,value in change.items():setattr(top,name,value)
            return p,asset
        for number,change in enumerate((dict(opacity=50),dict(brightness=.2),dict(fade_in=1.))):
            plain=self.render(scene(False,**change)[0],f'a{number}.mp4'); p,asset=scene(True,**change); names=[]
            with patch.object(compounds,'render_asset',side_effect=lambda *a,_real=compounds.render_asset,**k:(names.append(_real(*a,**k)),names[-1])[1]):made_of=self.render(p,f'b{number}.mp4')
            self.assertTrue(any(n.endswith('-matte.mkv') for n in names),names)
            self.same(self.frame(plain,.5),self.frame(made_of,.5),5.)
        # Effects the native compositor refuses go through the filter graph instead.
        from kinetic_cut.exporter import build_command,PRESETS
        def graph(stage,name):
            done=run(build_command(stage,str(self.root/name),PRESETS['YouTube Shorts · Quality'],False,'NVIDIA',self.ffmpeg,None,False),capture_output=True); self.assertEqual(done.returncode,0,done.stderr[-800:])
            return self.frame(self.root/name,1.5)
        clips=graph(scene(False)[0],'g1.mp4'); p,asset=scene(True); asset.has_alpha=True; asset.path=compounds.render_asset(asset,self.ffmpeg); self.assertTrue(asset.path.endswith('-matte.mkv'))
        self.same(clips,graph(p,'g2.mp4'),5.)  # 4:2:0 colour on a tiny saturated pattern.
    def test_export_equals_the_clips_and_compound_changes_apply_to_all(self):
        from kinetic_cut import compounds
        plain=self.render(project(str(self.source)),'plain.mp4'); p,asset,clip=made(project(str(self.source)))
        with patch.object(compounds,'render_asset',wraps=compounds.render_asset) as rendered:
            whole=self.render(p,'whole.mp4'); self.assertTrue(all(c.kwargs.get('audio_only') for c in rendered.call_args_list))
        for at in (.7,2.7,4.2):self.same(self.frame(plain,at),self.frame(whole,at))
        audio=next(i for i in p.timeline if i.media_id==asset.id and i.id!=clip.id); p.captions=[]; inner=copy.deepcopy(asset.compound)
        p.retime_items({clip.id,audio.id},2.); self.assertAlmostEqual(clip.duration,2.5); fast=self.render(p,'fast.mp4'); self.same(self.frame(plain,2.0),self.frame(fast,1.0),9.)
        p.retime_items({clip.id,audio.id},1.); clip.crop.height=.5; clip.transform.y=.25; half=self.frame(self.render(p,'half.mp4'),3.5).reshape(90,160,3); self.assertLess(half[60:].mean(),20); self.assertGreater(half[5:40].mean(),40)
        self.assertEqual(asset.compound,inner)
    def test_live_changes_match_one_rendered_picture(self):
        from kinetic_cut import compound_live
        # Large enough that resampling twice instead of once hardly shows.
        large=self.root/'large.mp4'; run([self.ffmpeg,'-v','error','-y','-f','lavfi','-i','testsrc2=s=1280x720:r=30:d=12','-f','lavfi','-i','sine=440:d=12','-shortest',str(large)],check=True,capture_output=True)
        def scene(number):
            p=project(str(large)); p.captions=[]; p.media[0].width=p.settings.width=1280; p.media[0].height=p.settings.height=720
            for i in p.timeline[::2]:i.transform=Transform(.42,.55,.7)
            p.timeline[2].crop.x=.2; p.timeline[2].crop.width=.6; p,asset,clip=made(p); clip.crop.x=clip.crop.y=0.
            if number==0:p.retime_items({i.id for i in p.timeline},1.1)
            if number==1:clip.transform=Transform(.4,.6,.8)
            if number==2:clip.crop.x=.25; clip.crop.width=.5; clip.transform=Transform(.6,.5,1.2)
            if number==3:clip.crop.y=.3; clip.crop.height=.6; clip.retain_image_position=True; p.retime_items({i.id for i in p.timeline},2.)
            return p
        for number in range(4):
            self.assertTrue(expand(scene(number))[1],number); live=self.render(scene(number),f'live{number}.mp4')
            with patch.object(compound_live,'can_expand',return_value=False):whole=self.render(scene(number),f'one{number}.mp4')
            for at in (.6,1.4,2.1):self.same(self.frame(whole,at),self.frame(live,at),4.)


if __name__=='__main__':unittest.main()


class TransitionOnACompound(unittest.TestCase):
    """Owner report, 20 December 2026: a transition on a compound turned the viewer black (the whole compound was rendered first)."""
    def cut(self):
        from kinetic_cut.transitions import Transition
        p=Project(media=[MediaItem('m','missing.mp4','video','clip',20,160,90,30,True)],timeline=[TimelineItem('cam','m','video_1',0,6,transform=Transform(.3,.7,.4))])
        p.settings.width=160; p.settings.height=90; p.settings.fps=30; p.ensure_track_model()
        asset,clips=create(p,{'cam'},set(),'C'); one=clips[0]; one.duration=3; two=copy.deepcopy(one); two.id='two'; two.start=3; two.in_point=4; two.duration=2; p.timeline.append(two)
        joined=Transition('t','Cross Dissolve',track=one.track,start=2.6,duration=.8,left_item_id=one.id,right_item_id='two'); p.transitions=[joined]
        return p,asset,one,two,joined
    def test_it_plays_live_on_the_clips_inside(self):
        p,asset,one,two,joined=self.cut(); child=Project.from_dict(asset.compound); before=p.to_dict()
        self.assertTrue(can_expand(p,one,child)); self.assertTrue(can_expand(p,two,child))
        scene,live=expand(p); self.assertEqual(set(live),{one.id,'two'}); self.assertEqual(p.to_dict(),before)
        moved=[t for t in scene.transitions]; self.assertEqual(len(moved),1); t=moved[0]
        self.assertEqual((t.id,t.name,t.start,t.duration),('t','Cross Dissolve',2.6,.8))
        left,right=scene.item_by_id(t.left_item_id),scene.item_by_id(t.right_item_id)
        self.assertEqual((left.track,right.track),(t.track,t.track)); self.assertIn(t.track,scene.video_tracks); self.assertFalse(left.muted or right.muted)
        self.assertAlmostEqual(left.start+left.duration,3); self.assertAlmostEqual(right.start,3); self.assertAlmostEqual(right.in_point,4)
        from kinetic_cut import gpu_preview
        self.assertTrue(gpu_preview.transition_supported(scene,t))          # so the viewer draws it on the graphics card
        from kinetic_cut.compound_live import shown_compounds
        self.assertEqual(shown_compounds(scene),[])                         # nothing left to render
    def test_a_fade_at_the_end_of_a_compound_is_live_too(self):
        p,asset,one,two,joined=self.cut(); joined.left_item_id='two'; joined.right_item_id=''; joined.start=4.7
        scene,live=expand(p); self.assertEqual(len(live),2); t=scene.transitions[0]; self.assertTrue(t.left_item_id.startswith('two')); self.assertEqual(t.right_item_id,'')
    def test_a_compound_next_to_an_ordinary_clip_is_live_as_well(self):
        p,asset,one,two,joined=self.cut(); p.media.append(MediaItem('n','other.mp4','video','other',20,160,90,30,True))
        plain=TimelineItem('plain','n',one.track,5,2,transform=Transform(.3,.7,.4)); p.timeline.append(plain); joined.left_item_id='two'; joined.right_item_id='plain'; joined.start=4.6
        before=p.to_dict(); scene,live=expand(p); self.assertEqual(set(live),{one.id,'two'}); self.assertEqual(p.to_dict(),before); t=scene.transitions[0]
        self.assertTrue(t.left_item_id.startswith('two')); self.assertEqual(t.right_item_id,'plain')
        self.assertEqual(scene.item_by_id('plain').track,t.track); self.assertEqual(p.item_by_id('plain').track,one.track)   # moved in the scene only
        from kinetic_cut import gpu_preview
        self.assertTrue(gpu_preview.transition_supported(scene,t))
    def test_a_partner_on_another_layer_keeps_the_rendered_picture(self):
        p,asset,one,two,joined=self.cut(); top=p.add_track('video'); two.track=top
        self.assertFalse(can_expand(p,one,Project.from_dict(asset.compound)))
