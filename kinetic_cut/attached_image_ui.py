"""Adding Attach Image to a clip, and its inspector controls."""
from pathlib import Path
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QFileDialog,QFormLayout,QMenu,QPushButton,QWidget
from .attached_image import CONTROLS,FILTER,NAME,attached,image_size,new_effect,remember,remembered,values
from .icons import lucide_icon


def _save(window):
    from .config import save_settings
    try:save_settings(window.settings)
    except OSError:window.statusBar().showMessage('Could not save the last attached image.',4000)


def choose_from_bin(window,current=''):
    from .image_picker import ImageBinPicker
    dialog=ImageBinPicker(window,current); result=dialog.exec(); path=dialog.path; dialog.deleteLater()
    if result==ImageBinPicker.BROWSE:return choose(window,current)
    return path if result else ''


def choose_first(window):
    """First use: the Power Bin if it holds pictures, else the computer."""
    from .image_picker import power_images
    return choose_from_bin(window) if power_images(window.media_panel.power) else choose(window)


def choose(window,start=''):
    path,_=QFileDialog.getOpenFileName(window,'Choose image to attach',start,FILTER)
    if path and not image_size(path):
        window.statusBar().showMessage('That image could not be opened.',4000); return ''
    return path


def target(window,item_id=''):
    """The clip to attach to; for a linked selection, the clicked clip or the webcam."""
    from .effects import compatible
    project=window.project; timeline=window.timeline
    if item_id:candidates=[project.item_by_id(item_id)]
    else:
        chosen=[project.item_by_id(i) for i in timeline.selected_ids]
        candidates=[project.item_by_id(timeline.selected_id),*sorted((i for i in chosen if i),key=lambda i:not i.is_webcam)]
    return next((i for i in candidates if i and compatible(NAME,i,project)),None)


def apply(window,item_id=''):
    if getattr(window,'current_page',0)!=0 or getattr(window.timeline,'read_only',False):return
    item=target(window,item_id)
    if not item:
        window.statusBar().showMessage('Select an unlocked video or image clip to attach an image to.',4000); return
    if attached(item):
        show(window,item); window.statusBar().showMessage('This clip already has an attached image. Change it in the inspector.',4000); return
    effect=remembered(window.settings)
    if effect is None:
        project=window.project; path=choose_first(window)
        # The dialog runs its own event loop; the clip may be gone by now.
        if not path or window.project is not project or project.item_by_id(item.id) is not item:return
        effect=new_effect(path)
    window.flush_text_edit(); item.effects.append(effect); remember(window.settings,effect); _save(window)
    window.model_changed(); show(window,item)
    from .effects_library import used
    used(window,NAME)
    window.statusBar().showMessage('Attached '+Path(effect['image']).name+' · follows the clip',3000)


def show(window,item):
    inspector=window.inspector; inspector.select(item.id)
    index=next(n for n,effect in enumerate(item.effects) if effect.get('name')==NAME)
    inspector.effect_picker.setCurrentIndex(index); inspector.tabs.setCurrentIndex(2)


class AttachedImageControls(QWidget):
    def __init__(self,inspector):
        from .properties import ValueRow
        super().__init__(inspector); self.inspector=inspector; self.rows={}
        self.form=QFormLayout(self); self.form.setContentsMargins(0,0,0,0)
        self.image=QPushButton(lucide_icon('image-plus'),''); self.image.setAccessibleName('Choose attached image')
        menu=QMenu(self.image); menu.addAction('Power Bin…',lambda:self.pick(choose_from_bin)); menu.addAction('Local file…',lambda:self.pick(choose))
        self.image.setMenu(menu); self.form.addRow('Image',self.image)
        for key,label,low,high,default,step in CONTROLS:
            row=ValueRow(low,high,default,step); row.edited.connect(lambda value,delta,k=key:self.edit(k,value))
            self.form.addRow(label,row); self.rows[key]=row
        self.reset=QPushButton('Reset to bottom line'); self.reset.clicked.connect(self.reset_position); self.form.addRow(self.reset)
        self.saving=QTimer(self); self.saving.setSingleShot(True); self.saving.setInterval(800); self.saving.timeout.connect(lambda:_save(inspector.window))
        self.hide()

    def refresh(self,effect):
        mine=bool(effect and effect.get('name')==NAME); self.setVisible(mine)
        if not mine:return
        self.setEnabled(effect.get('enabled',True)); path=effect.get('image',''); found=bool(image_size(path))
        name=Path(path).name if path else 'Choose…'
        self.image.setText(self.image.fontMetrics().elidedText(name if found or not path else 'Missing: '+name,Qt.ElideMiddle,170))
        self.image.setToolTip(path or 'Choose the image to attach')
        settings=values(effect); previous=self.inspector.updating; self.inspector.updating=True
        try:
            for key,row in self.rows.items():row.set_values([settings[key]])
        finally:self.inspector.updating=previous

    def _remember(self):
        effect=self.inspector.effect()
        if effect:remember(self.inspector.window.settings,effect); self.saving.start()

    def edit(self,key,value):
        if self.inspector.updating:return
        self.inspector.edit_effect(key,value); self._remember()

    def pick(self,source):
        owner=self.inspector; effect=owner.effect()
        if not effect or effect.get('name')!=NAME or getattr(owner.window,'current_page',0)!=0:return
        path=source(owner.window,effect.get('image',''))
        if not path or owner.effect() is not effect:return
        owner.edit_effect('image',path); self._remember(); self.refresh(effect)

    def reset_position(self):
        owner=self.inspector; effect=owner.effect()
        if not effect or effect.get('name')!=NAME or getattr(owner.window,'current_page',0)!=0:return
        owner.window.flush_text_edit()
        defaults=new_effect(effect.get('image',''))
        for _,attached_effect in owner.effect_targets():
            for key,*_ in CONTROLS:attached_effect[key]=defaults[key]
        self._remember(); owner.window.model_changed(); owner.refresh_effect()
