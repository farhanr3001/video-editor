import copy,os,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor,QImage
from PySide6.QtWidgets import QApplication
APP=QApplication.instance() or QApplication([])
from kinetic_cut import attached_image as A
from kinetic_cut.model import Crop,MediaItem,Project,TimelineItem,Transform
from kinetic_cut.visual_fx import default_visual_fx


class AttachedImageTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup); root=Path(self.folder.name)
        self.logo=str(root/'logo.png'); image=QImage(200,20,QImage.Format_ARGB32); image.fill(QColor('#00ff00')); image.save(self.logo)
        self.cam=str(root/'cam.png'); image=QImage(320,180,QImage.Format_RGB32); image.fill(QColor('#203060')); image.save(self.cam)
        self.project=p=Project(); p.settings.width=360; p.settings.height=640; p.settings.fps=30
        p.media=[MediaItem('cam',self.cam,'image','cam',width=320,height=180)]
        self.item=TimelineItem('webcam','cam','video_1',0,1,crop=Crop(.3,.1,.3,.6),transform=Transform(y=.22,scale=.7),is_webcam=True)
        self.item.effects=[A.new_effect(self.logo)]; p.timeline=[self.item]; p.ensure_track_model()

    def rect(self,at=0.,project=None,item=None):
        project=project or self.project; project.playhead=at
        return A.placements(project,item or project.timeline[0],at)[0][1]

    def bottom(self,at=0.):
        s=self.project.settings; shown=A.current(self.item,at,s.width,s.height)
        x,y,w,h=A.clip_rect(shown,self.project.media[0],s.width,s.height); return y+h

    def test_rectangle_is_the_viewers(self):
        from kinetic_cut.preview_compositor import SceneContext
        context=SceneContext(self.project,{},{},{},False,1); source=QImage(self.cam)
        for change in (dict(),dict(scale=1.3,anchor_x=40,anchor_y=-25),dict(scale=.8,scale_y=1.1,x=.3)):
            for retain in (False,True):
                for role in ('normal','facecam'):
                    item=copy.deepcopy(self.item); item.role=role; item.retain_image_position=retain
                    for key,value in change.items():setattr(item.transform,key,value)
                    theirs=context._layer_rect(item,source,QRectF(0,0,360,640),role=='facecam'); ours=A.clip_rect(item,self.project.media[0],360,640)
                    for a,b in zip((theirs.x(),theirs.y(),theirs.width(),theirs.height()),ours):self.assertAlmostEqual(a,b,4)

    def test_sits_on_the_bottom_line_and_keeps_its_size_through_every_zoom(self):
        self.item.effects[0]['size']=40; x,y,w,h=self.rect()
        self.assertAlmostEqual(y+h/2,self.bottom()); self.assertAlmostEqual(w,144); self.assertAlmostEqual(w/h,10)
        self.item.effects.append(default_visual_fx('Punch Zoom')); lines=set()
        for frame in range(30):
            _,y,w2,h2=self.rect(frame/30); line=self.bottom(frame/30); lines.add(round(line))
            self.assertEqual((w2,h2),(w,h)); self.assertAlmostEqual(y+h/2,min(line,640-h/2))
        self.assertGreater(len(lines),3,'the zoom really moved the line')

    def test_rests_above_the_frame_edge_when_the_line_leaves_it(self):
        for y,scale in ((.9,2.),(1.8,.7),(-1.,.7),(.5,8.)):
            self.item.transform=Transform(x=.9,y=y,scale=scale)
            left,top,w,h=self.rect()
            self.assertGreaterEqual(left,-1e-6); self.assertGreaterEqual(top,-1e-6); self.assertLessEqual(left+w,360+1e-6); self.assertLessEqual(top+h,640+1e-6)
        self.item.transform=Transform(y=.9,scale=2.); _,top,_,h=self.rect(); self.assertAlmostEqual(top+h,640)

    def test_tall_picture_fits_the_frame(self):
        tall=str(Path(self.folder.name)/'tall.png'); image=QImage(10,100,QImage.Format_RGB32); image.save(tall)
        self.item.effects=[{**A.new_effect(tall),'size':100.}]; _,top,w,h=self.rect()
        self.assertAlmostEqual(h,640); self.assertAlmostEqual(top,0); self.assertAlmostEqual(w,64)

    def test_export_view_matches_the_viewer_on_every_frame(self):
        self.item.start=.5; self.item.keyframes={'y':[dict(time=0,value=.2,interpolation='Smooth'),dict(time=.9,value=.8,interpolation='Linear')]}
        self.item.effects.append(default_visual_fx('Camera Shake')); before=self.project.to_dict()
        view=A.expanded(self.project); self.assertEqual(self.project.to_dict(),before,'the project is never changed')
        self.assertEqual(view.video_tracks[:2],['video_1','attached_video_1_1']); self.assertIs(A.expanded(view),view)
        logo=next(i for i in view.timeline if i.id!='webcam'); from kinetic_cut.keyframes import evaluated
        for frame in range(15,45):
            at=frame/30; x,y,w,h=A.clip_rect(evaluated(logo,at-logo.start),view.media_by_id(logo.media_id),360,640)
            for a,b in zip((x,y,w,h),self.rect(at)):self.assertAlmostEqual(a,b,delta=.25)

    def test_still_clip_needs_no_keyframes(self):
        logo=A.expanded(self.project).timeline[-1]; self.assertFalse(logo.keyframes)

    def test_hidden_muted_disabled_and_missing(self):
        self.item.effects[0]['enabled']=False; view=A.expanded(self.project); self.assertEqual(len(view.timeline),1); self.assertFalse(view.timeline[0].effects)
        self.item.effects[0]['enabled']=True; self.item.effects[0]['image']=self.logo+'x'
        from kinetic_cut.missing_media import export_issues
        self.assertIn('Attached image logo.pngx is missing',export_issues(self.project))
        self.item.muted=True; self.assertFalse(export_issues(self.project))

    def test_cut_copy_save_and_reopen_keep_it(self):
        path=str(Path(self.folder.name)/'p.kcut'); self.project.portable_media=True; self.project.save(path)
        self.assertNotIn(self.folder.name.replace('\\','\\\\'),Path(path).read_text(encoding='utf-8').split('"effects"')[1][:200])
        again=Project.load(path); self.assertTrue(os.path.samefile(again.timeline[0].effects[0]['image'],self.logo))
        self.project.split_selection({'webcam'},.5,False); self.assertEqual([A.attached(i) for i in self.project.timeline],[True,True])

    def green(self,image):
        import numpy as np
        image=image.convertToFormat(QImage.Format_RGBA8888)
        pixels=np.frombuffer(image.constBits(),dtype=np.uint8).reshape(image.height(),image.width(),4).astype(int)
        mask=(pixels[...,1]>150)&(pixels[...,0]<110)&(pixels[...,2]<110); ys,xs=np.where(mask)
        return xs.min(),ys.min(),xs.max()+1,ys.max()+1

    def check_frame(self,image,at,slack=2.5):
        x,y,w,h=self.rect(at)
        for a,b in zip(self.green(image),(x,y,x+w,y+h)):self.assertAlmostEqual(a,b,delta=slack)

    def moving(self):
        self.item.transform.scale=.5; self.item.effects[0]['size']=40
        self.item.keyframes={'y':[dict(time=0,value=.2,interpolation='Linear'),dict(time=.9,value=1.1,interpolation='Linear')]}

    def test_software_viewer_draws_it_there(self):
        from kinetic_cut.preview_compositor import SceneContext,render
        self.moving()
        for at in (0.,.5,.95):
            self.project.playhead=at
            self.check_frame(render(SceneContext(self.project,{},{},{},False,1),QRectF(0,0,360,640),(360,640),1)[0],at)

    def exported(self,hardware):
        from kinetic_cut.exporter import export,PRESETS
        ffmpeg=shutil.which('ffmpeg')
        if not ffmpeg:self.skipTest('FFmpeg is required for a real export')
        self.moving(); out=str(Path(self.folder.name)/'o.mp4'); notes=[]
        export(self.project,out,next(iter(PRESETS.values())),False,hardware,ffmpeg,progress=lambda value,text:notes.append(text),export_audio=False)
        subprocess.run([ffmpeg,'-v','error','-i',out,str(Path(self.folder.name)/'f%03d.png')],check=True)
        for frame in (0,10,20,28):self.check_frame(QImage(str(Path(self.folder.name)/f'f{frame+1:03d}.png')),frame/30)
        return notes

    def test_compatibility_export_puts_it_there(self):self.exported('CPU')

    def test_graphics_card_export_puts_it_there(self):
        from kinetic_cut.exporter import automatic_encoder
        if automatic_encoder(shutil.which('ffmpeg') or 'ffmpeg','h264')!='NVIDIA':self.skipTest('needs an NVIDIA encoder')
        notes=self.exported('NVIDIA'); self.assertTrue(any('Direct3D11' in n for n in notes),notes[-3:])


class AttachFromTheEditorTests(unittest.TestCase):
    setUp=AttachedImageTests.setUp

    def window(self):
        from kinetic_cut.ui import MainWindow
        window=MainWindow(); self.addCleanup(lambda:(window.close(),window.deleteLater(),APP.processEvents()))
        window.settings.pop(A.SETTING,None); window.project=self.project; self.item.effects=[]
        window.model_changed(); window.show(); APP.processEvents(); return window

    def test_first_use_asks_then_the_last_picture_is_reused(self):
        window=self.window(); other=copy.deepcopy(self.item); other.id='second'; other.start=2; self.project.timeline.append(other); window.model_changed()
        window.media_panel.power.data=dict(folders=['Master'],media=[]); dialog='kinetic_cut.attached_image_ui.QFileDialog.getOpenFileName'
        with patch('kinetic_cut.config.save_settings') as saved:
            with patch(dialog,return_value=('','')):window.apply_effect_to(A.NAME,'webcam')
            self.assertFalse(self.item.effects)
            with patch(dialog,return_value=(self.logo,'')):window.apply_effect_to(A.NAME,'webcam')
            effect=self.item.effects[0]; self.assertEqual(effect['image'],self.logo); self.assertEqual(effect['size'],100); self.assertTrue(saved.called)
            panel=window.inspector.attached_panel; self.assertFalse(panel.isHidden()); self.assertIn('logo.png',panel.image.text())
            panel.edit('size',60.); self.assertEqual(effect['size'],60)
            with patch(dialog,side_effect=AssertionError('must not ask again')):
                window.apply_effect_to(A.NAME,'second'); self.assertEqual(other.effects[0]['size'],60); self.assertEqual(other.effects[0]['image'],self.logo)
                window.apply_effect_to(A.NAME,'second'); self.assertEqual(len(other.effects),1)
            os.remove(self.logo); self.assertIsNone(A.remembered(window.settings))

    def test_linked_drop_marks_only_the_clip_it_landed_on(self):
        window=self.window(); window.settings[A.SETTING]=dict(image=self.logo); game=copy.deepcopy(self.item); game.id='game'; game.track='video_2'; game.is_webcam=False
        game.link_id=self.item.link_id='pair'; self.project.timeline.append(game); window.model_changed(); window.timeline.select_ids({'webcam','game'},'game')
        with patch('kinetic_cut.config.save_settings'):window.apply_effect_to(A.NAME,'webcam')
        self.assertTrue(A.attached(self.item)); self.assertFalse(A.attached(game))


    def test_power_bin_lists_only_available_images(self):
        from kinetic_cut.image_picker import ImageBinPicker,power_images
        window=self.window(); entry=lambda path,kind:dict(folder='Master',media=dict(id=path,path=path,kind=kind,name=Path(path).name))
        window.media_panel.power.data=dict(folders=['Master'],media=[entry(self.logo,'image'),entry(self.logo,'image'),entry(self.cam,'video'),entry(self.logo+'x','image')])
        self.assertEqual([row[2] for row in power_images(window.media_panel.power)],[self.logo])
        dialog=ImageBinPicker(window,self.logo); self.assertEqual(dialog.path,self.logo); dialog.load_next()
        dialog.filter('nothing'); self.assertFalse(dialog.confirm.isEnabled()); dialog.filter('logo'); self.assertTrue(dialog.confirm.isEnabled()); dialog.close()
        with patch('kinetic_cut.config.save_settings'),patch.object(ImageBinPicker,'exec',lambda d:(d.grid.setCurrentRow(0),1)[1]):window.apply_effect_to(A.NAME,'webcam')
        self.assertEqual(self.item.effects[0]['image'],self.logo)
        panel=window.inspector.attached_panel; self.assertEqual([a.text() for a in panel.image.menu().actions()],['Power Bin…','Local file…'])


if __name__=='__main__':unittest.main()
