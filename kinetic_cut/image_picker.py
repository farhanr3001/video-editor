"""Pick one picture from the Power Bins; nothing but images is listed."""
import os
from pathlib import Path
from PySide6.QtCore import QSize,Qt,QTimer
from PySide6.QtGui import QIcon,QImageReader,QPixmap
from PySide6.QtWidgets import QDialog,QDialogButtonBox,QLabel,QLineEdit,QListWidget,QListWidgetItem,QVBoxLayout
from .icons import lucide_icon


def power_images(power):
    """[(name, folder, path)] of every available picture, each file once."""
    found={}
    for entry in power.data.get('media',[]):
        media=entry.get('media',{}); path=media.get('path','')
        if media.get('kind')!='image' or not path or not Path(path).is_file():continue
        found.setdefault(os.path.normcase(os.path.abspath(path)),(media.get('name') or Path(path).name,entry.get('folder','Master'),path))
    return sorted(found.values(),key=lambda row:row[0].casefold())


class ImageBinPicker(QDialog):
    BROWSE=2
    def __init__(self,owner,current='',parent=None):
        super().__init__(parent or owner)
        self.setWindowTitle('Choose image from Power Bin'); self.resize(560,420); self.setMinimumSize(360,280); self.path=''
        root=QVBoxLayout(self)
        self.search=QLineEdit(self); self.search.setPlaceholderText('Search Power Bin images'); self.search.setClearButtonEnabled(True); root.addWidget(self.search)
        self.grid=QListWidget(self); self.grid.setViewMode(QListWidget.IconMode); self.grid.setResizeMode(QListWidget.Adjust); self.grid.setMovement(QListWidget.Static)
        self.grid.setIconSize(QSize(112,72)); self.grid.setGridSize(QSize(132,112)); self.grid.setWordWrap(True); self.grid.setTextElideMode(Qt.ElideMiddle); self.grid.setUniformItemSizes(True)
        self.grid.setAccessibleName('Power Bin images'); root.addWidget(self.grid,1)
        self.note=QLabel(self); self.note.setWordWrap(True); root.addWidget(self.note)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Cancel,self); self.confirm=self.buttons.addButton('Use image',QDialogButtonBox.AcceptRole)
        self.browse=self.buttons.addButton('Browse computer…',QDialogButtonBox.ActionRole); root.addWidget(self.buttons)
        self.pending=[]; self.thumbnails=QTimer(self); self.thumbnails.setInterval(0); self.thumbnails.timeout.connect(self.load_next)
        for name,folder,path in power_images(owner.media_panel.power):
            row=QListWidgetItem(lucide_icon('image-plus'),name,self.grid); row.setData(Qt.UserRole,path); row.setToolTip(f'{folder}\n{path}'); self.pending.append(row)
            if current and os.path.normcase(os.path.abspath(current))==os.path.normcase(os.path.abspath(path)):self.grid.setCurrentItem(row)
        self.note.setText('' if self.pending else 'There are no images in your Power Bins yet.'); self.note.setVisible(not self.pending)
        self.search.textChanged.connect(self.filter); self.grid.currentItemChanged.connect(self.selected); self.grid.itemDoubleClicked.connect(lambda _:self.accept())
        self.buttons.rejected.connect(self.reject); self.buttons.accepted.connect(self.accept); self.browse.clicked.connect(lambda:self.done(self.BROWSE))
        self.selected()
        if self.pending:self.thumbnails.start()

    def load_next(self):
        """One small decode per event-loop turn, so a large bin opens at once."""
        if not self.pending:self.thumbnails.stop(); return
        row=self.pending.pop(0); reader=QImageReader(row.data(Qt.UserRole)); reader.setAutoTransform(True); size=reader.size()
        if size.isValid():reader.setScaledSize(size.scaled(self.grid.iconSize(),Qt.KeepAspectRatio).expandedTo(QSize(1,1)))
        image=reader.read()
        if not image.isNull():row.setIcon(QIcon(QPixmap.fromImage(image)))

    def filter(self,text):
        for n in range(self.grid.count()):
            row=self.grid.item(n); row.setHidden(text.casefold() not in row.text().casefold())
        self.selected()

    def selected(self,*_):
        row=self.grid.currentItem(); self.path=row.data(Qt.UserRole) if row and not row.isHidden() else ''
        self.confirm.setEnabled(bool(self.path))

    def accept(self):
        if self.path and Path(self.path).is_file():super().accept()
        elif self.path:self.note.setText('That image is no longer available. Choose another one.'); self.note.show(); self.confirm.setEnabled(False)

    def done(self,result):
        self.thumbnails.stop(); super().done(result)
