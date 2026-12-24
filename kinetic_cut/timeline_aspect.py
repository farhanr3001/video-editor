"""Portrait or landscape per timeline: the choice under the viewer, for new timelines, and the names shown in lists.

Every timeline has its own frame size (Project.settings); clips keep their positions when it changes."""
import copy
from math import gcd
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionComboBox, QStylePainter, QVBoxLayout

from .controls import SafeComboBox
from .icons import lucide_icon

# name, ratio, frame size, icon
SHAPES = (('Portrait', '9:16', (1080, 1920), 'rectangle-vertical'), ('Landscape', '16:9', (1920, 1080), 'rectangle-horizontal'))


def ratio(width, height):
    """'16:9' for 1920 x 1080; '2.37:1' where the exact numbers would mean nothing to anyone."""
    width, height = max(1, int(width)), max(1, int(height)); common = gcd(width, height); a, b = width // common, height // common
    return f'{a}:{b}' if max(a, b) <= 32 else f'{width / height:.2f}:1'


def shape_icon(width, height): return 'square' if width == height else SHAPES[width > height][3]


def describe(width, height):
    """'Portrait 9:16', 'Landscape 16:9', or just the ratio of an unusual frame."""
    shape = ratio(width, height); return next((f'{name} {value}' for name, value, _, _ in SHAPES if value == shape), shape)


class ShapeCombo(SafeComboBox):
    """Portrait and Landscape. A timeline with another size (set in Project Settings) also shows its own."""

    def __init__(self, size):
        super().__init__(); self.setIconSize(QSize(16, 16)); self.show_size(size)

    def show_size(self, size):
        size = tuple(size); self.blockSignals(True); self.clear()
        for name, value, frame, icon in SHAPES:
            same = ratio(*size) == value; self.addItem(lucide_icon(icon), f'{name} {value}', size if same else frame)          # a 720 x 1280 timeline is Portrait and keeps its size
            self.setItemData(self.count() - 1, '{} × {}'.format(*(size if same else frame)), Qt.ToolTipRole)
        if not any(tuple(self.itemData(i)) == size for i in range(self.count())): self.addItem(lucide_icon(shape_icon(*size)), '{} × {}'.format(*size), size)
        self.setCurrentIndex(next(i for i in range(self.count()) if tuple(self.itemData(i)) == size)); self.blockSignals(False)

    def size_chosen(self): return tuple(self.currentData())


class AspectCombo(ShapeCombo):
    """Under the viewer, right of the playback buttons: the open timeline's shape."""

    def __init__(self, window):
        self.window_ = window; settings = window.project.settings; super().__init__((settings.width, settings.height))
        self.setObjectName('timelineAspect'); self.setAccessibleName('Timeline aspect ratio'); self.setSizeAdjustPolicy(self.SizeAdjustPolicy.AdjustToContents); self.setMinimumWidth(self.room('16:9'))
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed); self.activated.connect(self.choose); self.sync()

    def room(self, text): return self.fontMetrics().horizontalAdvance(text) + 94          # icon, arrow and the theme's padding
    def minimumSizeHint(self): return QSize(self.room('16:9'), super().minimumSizeHint().height())
    def sizeHint(self): return QSize(max(self.room(self.itemText(i)) for i in range(self.count())), super().sizeHint().height())

    def paintEvent(self, _):
        """In a narrow viewer only the ratio is shown, never a cut-off name."""
        painter = QStylePainter(self); option = QStyleOptionComboBox(); self.initStyleOption(option)
        if self.width() < self.room(option.currentText): option.currentText = option.currentText.split()[-1] if ':' in option.currentText else ratio(*self.size_chosen())
        painter.drawComplexControl(QStyle.CC_ComboBox, option); painter.drawControl(QStyle.CE_ComboBoxLabel, option)

    def sync(self):
        """Follow the open timeline: another timeline, undo, a project that opens, or an edit from outside."""
        w = self.window_; settings = w.project.settings; size = (settings.width, settings.height); inside = bool(getattr(getattr(w, 'compounds', None), 'stack', []))
        if self.size_chosen() != size or self.count() > len(SHAPES): self.show_size(size)
        self.setEnabled(not inside and getattr(w, 'current_page', 0) == 0)
        self.setToolTip('Return from the compound clip to change the timeline shape.' if inside else f'Shape of this timeline: {describe(*size)}, {size[0]} × {size[1]}.\nOnly this timeline changes, and clips keep their positions.')

    def choose(self, _):
        size = self.size_chosen(); self.window_.set_timeline_size(*size); self.sync()


class RatioDelegate(QStyledItemDelegate):
    """The timeline list with each timeline's ratio at the right; the name itself stays plain."""
    ROLE = Qt.UserRole + 7

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index); option.decorationSize = QSize(16, 16); text = index.data(self.ROLE); room = option.rect.width() - 70
        if text and room > 40: option.text = option.fontMetrics.elidedText(option.text, Qt.ElideRight, room - option.fontMetrics.horizontalAdvance(text))

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index); text = index.data(self.ROLE)
        if index.data(Qt.AccessibleDescriptionRole) == 'separator': return QSize(size.width(), 7)
        return QSize(size.width() + option.fontMetrics.horizontalAdvance(text) + 40, size.height()) if text else size

    def paint(self, painter, option, index):
        if index.data(Qt.AccessibleDescriptionRole) == 'separator':
            from .theme_widgets import palette
            from PySide6.QtGui import QColor
            painter.fillRect(option.rect.adjusted(6, option.rect.height() // 2, -6, option.rect.height() // 2 + 1 - option.rect.height()), QColor(palette()['border'])); return
        super().paint(painter, option, index); text = index.data(self.ROLE)
        if not text: return
        from .theme_widgets import palette
        from PySide6.QtGui import QColor
        painter.save(); painter.setPen(option.palette.highlightedText().color() if option.state & QStyle.State_Selected else QColor(palette()['text_sub']))
        painter.setFont(option.font); painter.drawText(option.rect.adjusted(0, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter, text); painter.restore()


class NewTimelineDialog(QDialog):
    def __init__(self, parent, name, size):
        super().__init__(parent); self.setWindowTitle('Create new timeline'); self.setMinimumWidth(340); root = QVBoxLayout(self); form = QFormLayout(); root.addLayout(form)
        self.name = QLineEdit(name); self.name.setMaxLength(120); self.name.selectAll(); form.addRow('Name', self.name); self.shape = ShapeCombo(size); self.shape.setAccessibleName('Aspect ratio'); form.addRow('Aspect ratio', self.shape)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel); buttons.button(QDialogButtonBox.Ok).setText('Create'); buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); root.addWidget(buttons)

    @classmethod
    def ask(cls, parent, name, size):
        """(name, (width, height)) or None when cancelled."""
        dialog = cls(parent, name, size); accepted = dialog.exec() == QDialog.Accepted; answer = (dialog.name.text(), dialog.shape.size_chosen()); dialog.deleteLater(); return answer if accepted else None


def apply_size(window, width, height):
    """Give the open timeline another frame size as one undo step. Clips, frame rate and every other setting stay."""
    settings = window.project.settings
    if (settings.width, settings.height) == (width, height): return False
    window.flush_text_edit(); window.transport.pause(); settings = copy.deepcopy(settings); settings.width, settings.height = width, height; window.project.settings = settings
    window.refresh_project_settings(); window.model_changed(); window.timeline_sessions.sync(); window.statusBar().showMessage(f'{window.project.timeline_name} · {describe(width, height)} · {width} × {height}', 5000); return True
