"""Inspector section for the Roaming Watermark."""
from PySide6.QtWidgets import QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from . import watermark as W
from .config import save_settings
from .controls import InspectorSection
from .editing import edit_only
from .icons import lucide_icon
from .theme_widgets import set_ui_style


def clock(seconds):
    return f'{int(seconds) // 60}:{int(seconds) % 60:02d}'


class WatermarkControls:
    """Owns the section's widgets; ``section`` is what the inspector shows."""
    def __init__(self, inspector, value_row, color_button):
        from .caption_fonts import CaptionFontCombo
        self.inspector = inspector
        self.window = inspector.window
        body = QWidget()
        form = QFormLayout(body)
        form.setContentsMargins(0, 4, 0, 4)
        self.text = QLineEdit()
        self.text.setPlaceholderText('@yourname')
        self.text.setToolTip('The name shown on the video. Your last text and look are used next time.')
        self.text.textEdited.connect(lambda v: self.edit('text', v))
        form.addRow('Text', self.text)
        self.size = value_row(10, 160, 36, 1, True)
        self.size.spin.setSuffix(' px')
        self.size.edited.connect(lambda v, _: self.edit('font_size', v))
        form.addRow('Size', self.size)
        self.opacity = value_row(0, 100, W.OPACITY, 1, True)
        self.opacity.spin.setSuffix(' %')
        self.opacity.edited.connect(lambda v, _: self.edit('opacity', v))
        form.addRow('Opacity', self.opacity)
        self.color = color_button('color', '#ffffff')
        self.color.clicked.connect(self.remember)      # Runs after the colour dialog closes.
        form.addRow('Color', self.color)
        self.font_box = CaptionFontCombo()
        self.font_box.currentTextChanged.connect(lambda v: self.edit('font', v))
        form.addRow('Font', self.font_box)
        self.shadow = QCheckBox('Soft shadow')
        self.shadow.setToolTip('Keeps light text readable over bright pictures.')
        self.shadow.toggled.connect(lambda v: self.edit('shadow_enabled', v))
        form.addRow('', self.shadow)
        self.every = value_row(W.SHORTEST_STAY, 120, W.EVERY, 1, True)
        self.every.spin.setDecimals(0)
        self.every.spin.setSuffix(' s')
        self.every.setToolTip('How often it jumps to a new place. A jump lands on one of your cuts when a cut is close.')
        self.every.edited.connect(lambda v, _: self.edit('every', float(round(v))))
        form.addRow('Move every', self.every)

        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        self.previous = QPushButton()
        self.previous.setIcon(lucide_icon('chevron-left'))
        self.next = QPushButton()
        self.next.setIcon(lucide_icon('chevron-right'))
        for button, step, words in ((self.previous, -1, 'Go to the previous place'), (self.next, 1, 'Go to the next place')):
            button.setFixedWidth(30)
            button.setToolTip(words)
            button.setAccessibleName(words)
            button.clicked.connect(lambda _=False, s=step: self.go(s))
        self.where = QLabel()
        self.where.setMinimumWidth(0)
        line.addWidget(self.previous)
        line.addWidget(self.where, 1)
        line.addWidget(self.next)
        form.addRow('Show', row)
        self.shuffle_button = QPushButton('Shuffle places')
        self.shuffle_button.setToolTip('Pick new places and new moments. Places you moved by hand are replaced.')
        self.shuffle_button.clicked.connect(self.shuffle)
        form.addRow(self.shuffle_button)
        self.cover_button = QPushButton('Cover the whole video')
        self.cover_button.setToolTip('Stretch it over the full video again after the video got longer or shorter.')
        self.cover_button.clicked.connect(self.cover)
        form.addRow(self.cover_button)
        self.note = QLabel('Drag it in the viewer to move the place shown.')
        self.note.setWordWrap(True)
        set_ui_style(self.note, 'color:@text_sub; font-size:11px;')
        form.addRow(self.note)
        self.section = InspectorSection('Watermark', body)

    @property
    def item(self):
        item = self.window.project.item_by_id(self.inspector.item_id)
        return item if W.is_watermark(item) else None

    def edit(self, key, value):
        if self.inspector.updating or self.item is None:
            return
        self.inspector.edit_graphic_prop(key, value)
        self.remember()

    def remember(self, *_):
        if self.item is not None and W.remember(self.window.settings, self.item):
            save_settings(self.window.settings)

    def shuffle(self):
        item = self.item
        if item is not None:
            self.inspector.edit_graphic_prop('seed', W._seed(item) + 1)

    @edit_only
    def cover(self):
        item, window = self.item, self.window
        if item is None or window.project.track_states.get(item.track, {}).get('locked'):
            return
        project = window.project
        before = (item.start, item.duration, item.in_point, item.track)
        if not W.cover(project, item):
            return
        clash = any(i is not item and i.track == item.track and i.start < item.duration for i in project.timeline)
        if clash:
            item.track = W.free_track(project, 0., item.duration) or project.add_track('video')
        if before != (item.start, item.duration, item.in_point, item.track):
            self.inspector.changed.emit()

    def go(self, step):
        item = self.item
        if item is None:
            return
        shown = W.visible_spots(item)
        if shown:
            index = self._index(item, shown)
            self.window.seek(shown[(index + step) % len(shown)][0])
            self.follow_playhead()

    def follow_playhead(self):
        """Show the place now on screen; nothing is edited."""
        item = self.item
        if item is not None and not self.section.isHidden():
            self.show_place(item)
            self.inspector.refresh_graphic_position(item)

    def _index(self, item, shown):
        at = self.window.project.playhead + 1e-4
        return max([n for n, (begin, _) in enumerate(shown) if begin <= at], default=0)

    def refresh(self, item):
        data = item.graphic_data
        if self.text.text() != str(data.get('text', '')):
            self.text.setText(str(data.get('text', '')))
        self.size.set_values([float(data.get('font_size', 36))])
        self.opacity.set_values([item.opacity])
        self.inspector.update_btn_color(self.color, data.get('color', '#ffffff'))
        for box, change in ((self.font_box, lambda: self.font_box.setCurrentText(data.get('font', 'Segoe UI'))),
                            (self.shadow, lambda: self.shadow.setChecked(bool(data.get('shadow_enabled', True))))):
            box.blockSignals(True)
            change()
            box.blockSignals(False)
        self.every.set_values([W._every(item)])
        self.show_place(item)

    def show_place(self, item):
        shown = W.visible_spots(item)
        self.where.setText(f'{self._index(item, shown) + 1} of {len(shown)} · {clock(shown[self._index(item, shown)][0])}' if shown else '')
        self.previous.setEnabled(len(shown) > 1)
        self.next.setEnabled(len(shown) > 1)
