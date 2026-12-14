"""Social-app safe-zone guides for the program monitor.

A guide is a 9:16 picture of an app's own buttons and caption area, drawn over
the composition so the editor can keep faces, text and banners clear of them.
It is viewer chrome only: it is painted with the transform controls, never
enters the render graph and so can never appear in an export.
"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPen
from PySide6.QtWidgets import QComboBox

from .config import save_settings
from .icons import resource_path

# (settings key, menu text, asset file)
ZONES = (
    ('tiktok', 'TikTok', 'tiktok.png'),
    ('instagram_reels', 'Instagram Reels', 'instagram_reels.png'),
    ('youtube_shorts', 'YouTube Shorts', 'youtube_shorts.png'),
)
KEYS = tuple(key for key, _, _ in ZONES)
# The guides are drawn for a 9:16 frame. Other shapes get no guide.
ASPECT = 9 / 16
ASPECT_TOLERANCE = .02
# Phones taller than 16:9 fill their height with a 9:16 video and lose both
# sides. 19.5:9 (current iPhones) keeps the middle 16/19.5 of the width.
TALL_PHONE_KEEP = 16 / 19.5

_sources = {}
_scaled = {}


def normalise(value):
    return value if value in KEYS else ''


def applies(project):
    if project is None:return False
    settings = project.settings
    return settings.height > 0 and abs(settings.width / settings.height - ASPECT) <= ASPECT_TOLERANCE


def source_image(key):
    if key not in _sources:
        name = next((name for zone, _, name in ZONES if zone == key), '')
        image = QImage(str(resource_path('assets', 'safezones', name))) if name else QImage()
        if not image.isNull():image = image.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        _sources[key] = image
    return _sources[key]


def scaled_image(key, width, height):
    """One cached raster at the size it is drawn; zooming the viewer replaces it."""
    size = (key, max(1, round(width)), max(1, round(height)))
    if _scaled.get('size') != size:
        source = source_image(key)
        _scaled['size'] = size
        _scaled['image'] = QImage() if source.isNull() else source.scaled(size[1], size[2], Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return _scaled['image']


def draw(painter, key, project, frame_rect):
    """Paint the guide for `key` over the composition rectangle. Returns True if drawn."""
    key = normalise(key)
    if not key or frame_rect.isEmpty() or not applies(project):return False
    image = scaled_image(key, frame_rect.width(), frame_rect.height())
    painter.save()
    painter.setClipRect(frame_rect, Qt.IntersectClip)
    if not image.isNull():painter.drawImage(QRectF(frame_rect), image)
    # Side crop on tall phones: dim what is lost and mark the edge.
    lost = frame_rect.width() * (1 - TALL_PHONE_KEEP) / 2
    for left in (frame_rect.left(), frame_rect.right() - lost):
        painter.fillRect(QRectF(left, frame_rect.top(), lost, frame_rect.height()), QColor(0, 0, 0, 70))
    painter.setPen(QPen(QColor(255, 255, 255, 170), 1, Qt.DashLine))
    for x in (frame_rect.left() + lost, frame_rect.right() - lost):
        painter.drawLine(round(x), round(frame_rect.top()), round(x), round(frame_rect.bottom()))
    painter.restore()
    return True


class SafeZone(QComboBox):
    """Viewer-header choice of guide; remembered in settings, not in the project."""

    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.addItem('Safe zone: Off', '')
        for key, label, _ in ZONES:self.addItem('Safe zone: ' + label, key)
        self.setToolTip('Shows where the chosen app puts its buttons, caption and the side crop on tall phones,\n'
                        'so text and faces can be kept clear. A guide only: it is never exported. 9:16 projects.')
        self.setCurrentIndex(max(0, self.findData(normalise(w.settings.get('safe_zone', '')))))
        self.currentIndexChanged.connect(self.changed)
        self.apply()

    def apply(self):
        preview = getattr(self.w, 'preview', None)
        if preview is not None:
            preview.safe_zone = self.currentData() or ''
            preview.update()

    def changed(self):
        self.w.settings['safe_zone'] = self.currentData() or ''
        save_settings(self.w.settings)
        self.apply()
