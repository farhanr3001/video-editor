"""The Inspector's Colours tab: sliders that show what they do, and one-click looks on the clip's own picture."""
import os
from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QCheckBox, QGridLayout, QLabel, QPushButton, QSizePolicy, QStyle, QStyleOptionSlider, QVBoxLayout, QWidget

from .colour_grade import PRESETS, TONE, WHEELS, apply_image, clean
from .controls import InspectorSection, SafeSlider
from .icons import lucide_icon
from .theme_widgets import ui_color

# Label, what one step of the slider adds to the saved value (None: kept in colour_grade as it is), the resting value, track colours.
CONTROLS = {
    'brightness': ('Brightness', .5 / 100, 0., ('#050506', '#7b7e85', '#ffffff')),
    'contrast': ('Contrast', 1 / 100, 1., ('#85888f', '#6b6e75', '#000000', '#ffffff')),
    'temperature': ('Warmth', None, 0., ('#3f8cff', '#9aa0ab', '#ff9d2e')),
    'tint': ('Tint', None, 0., ('#43c463', '#9aa0ab', '#e152d3')),
    'saturation': ('Saturation', 1 / 100, 1., ('#85888f', '#8d7f86', '#ff4d5e', '#ffc93c', '#3ddc84', '#3d8cff')),
    'sharpen': ('Sharpen', 2 / 100, 0., None),
}
PLAIN = dict(grayscale=False, brightness=0., contrast=1., saturation=1., sharpen=0.)
GROUPS = {'picture': ('brightness', 'contrast', 'sharpen'), 'colour': ('temperature', 'tint', 'saturation', 'grayscale')}


def _look(name, grade=None, **basic): return name, {**PLAIN, **basic}, clean(grade or {})


_GRADES = dict(PRESETS)
LOOKS = (
    _look('Original'),
    _look('HD Pop', brightness=.04, contrast=1.16, saturation=1.12, sharpen=.35),
    _look('Cinematic', brightness=-.03, contrast=1.12, saturation=.82, sharpen=.18),
    *(_look(name.replace('Warm Vintage', 'Vintage'), _GRADES[name]) for name in ('Warm Film', 'Teal & Amber', 'Cool Night', 'Soft Matte', 'Warm Vintage')),
    _look('Black & White', grayscale=True, contrast=1.08, sharpen=.2),
)


# ---- Values: what the sliders show, and what the clip keeps ----
def shown(item, key):
    """-100..100 (Sharpen 0..100); 0 is the untouched picture."""
    _, step, rest, _ = CONTROLS[key]
    if step is None: return float((item.colour_grade or {}).get(key, 0.))
    return (getattr(item, key) - rest) / step


def put(item, key, value):
    _, step, rest, _ = CONTROLS[key]
    if step is None: item.colour_grade = clean({**(item.colour_grade or {}), key: value})
    else: setattr(item, key, round(rest + value * step, 5))


def reset(item, group):
    for key in GROUPS[group]:
        if key == 'grayscale': item.grayscale = False
        else: put(item, key, 0.)


def wear(item, look):
    """A look is the whole colour of the clip, so choosing one never stacks on the last."""
    _, basic, grade = look
    for key, value in basic.items(): setattr(item, key, value)
    item.colour_grade = clean(grade)


def worn(item):
    grade = clean(item.colour_grade or {})
    for look in LOOKS:
        if grade == look[2] and all(abs(float(getattr(item, key)) - float(value)) < 1e-4 for key, value in look[1].items()): return look[0]
    return ''


def advanced_in_use(item):
    """Settings that only Advanced Colours shows."""
    hidden = {name for name, *_ in WHEELS} | {name for name, *_ in TONE} - {'temperature', 'tint'}
    return bool(hidden & set(clean(item.colour_grade or {})))


# ---- Widgets ----
class ColourSlider(SafeSlider):
    """A slider whose track is painted with what each end does to the picture."""
    def __init__(self, colours, parent=None):
        super().__init__(Qt.Horizontal, parent); self.colours = colours; self.setMinimumHeight(20)

    def paintEvent(self, event):
        option = QStyleOptionSlider(); self.initStyleOption(option)
        handle = self.style().subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderHandle, self)
        middle = self.height() / 2; half = handle.width() / 2
        track = QRectF(half, middle - 3, self.width() - handle.width(), 6)
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled(): p.setOpacity(.35)
        gradient = QLinearGradient(track.topLeft(), track.topRight())
        for n, colour in enumerate(self.colours): gradient.setColorAt(n / (len(self.colours) - 1), QColor(colour))
        p.setPen(QPen(QColor(128, 128, 128, 110), 1)); p.setBrush(gradient); p.drawRoundedRect(track, 3, 3)
        p.setPen(QPen(ui_color('text_sub'), 1)); p.drawLine(round(track.center().x()), round(middle + 5), round(track.center().x()), round(middle + 8))
        live = self.isSliderDown() or self.underMouse()
        p.setPen(QPen(QColor(0, 0, 0, 150), 1)); p.setBrush(ui_color('accent') if live else QColor('#f4f5f7'))
        p.drawEllipse(QRectF(handle.center().x() + .5 - 6, middle - 6, 12, 12))


class LookTile(QAbstractButton):
    """The clip's own picture wearing a look."""
    def __init__(self, name, parent=None):
        super().__init__(parent); self.setText(name.replace('&', '&&')); self.name = name; self.picture = QPixmap()
        self.setCheckable(True); self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(name + ' look'); self.setToolTip('Remove all colour changes' if name == 'Original' else f'Give the clip the {name} look')
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); self.setMinimumWidth(64); self.setFixedHeight(76)

    def sizeHint(self): return QSize(96, 76)

    def nextCheckState(self): pass          # The clip decides which look is on, not the click.

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if not self.isEnabled(): p.setOpacity(.4)
        frame = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -19)
        path = QPainterPath(); path.addRoundedRect(frame, 5, 5); p.fillPath(path, ui_color('bg_input'))
        if not self.picture.isNull():
            size = self.picture.size(); scale = max(frame.width() / size.width(), frame.height() / size.height())
            w, h = frame.width() / scale, frame.height() / scale
            p.save(); p.setClipPath(path); p.drawPixmap(frame, self.picture, QRectF((size.width() - w) / 2, (size.height() - h) / 2, w, h)); p.restore()
        on = self.isChecked(); near = self.underMouse() or self.hasFocus()
        p.setPen(QPen(ui_color('accent') if on or near else ui_color('border_subtle'), 2 if on else 1)); p.setBrush(Qt.NoBrush); p.drawPath(path)
        font = self.font(); font.setPixelSize(11); font.setBold(on); p.setFont(font); p.setPen(ui_color('text_main' if on else 'text_sub'))
        label = QRectF(0, self.height() - 17, self.width(), 16)
        p.drawText(label, Qt.AlignCenter, p.fontMetrics().elidedText(self.name, Qt.ElideRight, self.width()))

    def enterEvent(self, event): self.update(); super().enterEvent(event)

    def leaveEvent(self, event): self.update(); super().leaveEvent(event)


def sample():
    """Shown when a clip has no thumbnail yet."""
    image = QImage(160, 90, QImage.Format_RGB32); p = QPainter(image)
    sky = QLinearGradient(0, 0, 0, 90)
    for at, colour in ((0, '#3f7fc4'), (.55, '#e8b48a'), (.56, '#4d7a45'), (1, '#1d2b1c')): sky.setColorAt(at, QColor(colour))
    p.fillRect(image.rect(), sky); p.end(); return image


class ColourPanel(QWidget):
    """Picture, Colour, Looks, and the way into Advanced Colours."""
    edited = Signal(str, float); black_white = Signal(bool); look = Signal(object); cleared = Signal(str); advanced = Signal()

    def __init__(self, panel, row):
        """`panel` is the Inspector, `row` its slider row class."""
        super().__init__(panel); self.panel = panel; self.rows = {}; self._drawn = None; self._source = None
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0); self.sections = {}
        for group, title in (('picture', 'Picture'), ('colour', 'Colour')):
            form = panel.section(root, title, lambda _=False, g=group: self.cleared.emit(g)); self.sections[group] = form.holder
            for key in GROUPS[group]:
                if key == 'grayscale': continue
                label, _, _, colours = CONTROLS[key]
                value = row(0 if key == 'sharpen' else -100, 100, 0, 1, slider=(lambda parent, c=colours: ColourSlider(c, parent)) if colours else True)
                value.spin.setFixedWidth(62); name = QLabel(label); name.setMinimumWidth(64); name.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                form.addRow(name, value); self.rows[key] = value
                value.edited.connect(lambda number, delta, k=key: self.edited.emit(k, number))
            if group == 'colour':
                self.grayscale = QCheckBox('Black && White'); self.grayscale.toggled.connect(self.black_white); form.addRow('', self.grayscale)
        body = QWidget(); self.grid = QGridLayout(body); self.grid.setContentsMargins(12, 8, 12, 10); self.grid.setSpacing(8); self.tiles = []
        for n, value in enumerate(LOOKS):
            tile = LookTile(value[0]); tile.clicked.connect(lambda _=False, v=value: self.look.emit(v)); self.tiles.append(tile)
            self.grid.addWidget(tile, n // 3, n % 3)
        for column in range(3): self.grid.setColumnStretch(column, 1)
        looks = InspectorSection('Looks', body); looks.reset_button.hide(); root.addWidget(looks); self.sections['looks'] = looks
        foot = QWidget(); box = QVBoxLayout(foot); box.setContentsMargins(12, 10, 12, 14); box.setSpacing(5)
        self.advanced_button = QPushButton('Advanced Colours…'); self.advanced_button.setIcon(lucide_icon('palette', '@tab_icon', 16)); self.advanced_button.setMinimumHeight(32)
        self.advanced_button.setToolTip('Colour wheels, exposure and your own saved looks, with a large picture of the clip.')
        self.advanced_button.clicked.connect(lambda: self.advanced.emit()); box.addWidget(self.advanced_button)
        self.note = QLabel('This clip also has settings made in Advanced Colours.'); self.note.setObjectName('emptyHint'); self.note.setWordWrap(True); self.note.hide(); box.addWidget(self.note)
        root.addWidget(foot); root.addStretch()

    def refresh(self, item, items, media):
        for key, value in self.rows.items(): value.set_values([shown(i, key) for i in items or [item]])
        self.grayscale.setChecked(item.grayscale); on = worn(item)
        for tile in self.tiles: tile.setChecked(tile.name == on); tile.update()
        self.note.setVisible(advanced_in_use(item) and not on)
        self._source = (media.thumbnail if media else '', repr(item.crop))
        self._crop = item.crop.clamped()
        if self.isVisible(): self.draw()

    def showEvent(self, event): super().showEvent(event); self.draw()

    def draw(self):
        """One small still per clip; dragging a slider never comes through here again."""
        if self._source is None or self._source == self._drawn: return
        path, _ = self._source; image = QImage(path) if path and os.path.isfile(path) else QImage()
        ready = not image.isNull()
        if ready:
            c = self._crop; w, h = image.width(), image.height()
            image = image.copy(round(c.x * w), round(c.y * h), max(1, round(c.width * w)), max(1, round(c.height * h)))
        else: image = sample()
        image = image.scaled(192, 108, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        from .visuals import grade_image
        for tile, (_, basic, grade) in zip(self.tiles, LOOKS):
            tile.picture = QPixmap.fromImage(apply_image(grade_image(image, **basic), grade)); tile.update()
        self._drawn = self._source if ready else None
