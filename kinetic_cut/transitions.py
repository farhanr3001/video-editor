"""Video Transitions engine for Kinetic Cut.

Provides transition catalog, data models, default properties, easing curves,
and compositing logic for real-time PreviewCanvas rendering and export.
"""
from dataclasses import dataclass, field, asdict
from .runtime_index import IndexedRecord
import math
from typing import Any
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QBrush, QTransform

# Categorized transition definitions
TRANSITION_SUBSECTIONS: dict[str, list[str]] = {
    "Dissolve": [
        "Cross Dissolve",
        "Dip to Color / White Flash",
        "Dip to Black",
        "Blur Dissolve",
        "Additive Dissolve",
        "Smooth Dissolve",
    ],
    "Wipe & Split": [
        "Wipe Left",
        "Wipe Right",
        "Wipe Up",
        "Wipe Down",
        "Split Wipe",
        "Clock Wipe",
    ],
    "Motion & Push": [
        "Push Left (Swipe)",
        "Push Right (Swipe)",
        "Push Up (Swipe)",
        "Push Down (Swipe)",
        "Slide In",
        "Slide Out",
        "Zoom In (Whoosh)",
        "Whip Pan Transition",
    ],
    "Glitch & Stylized": [
        "Digital Glitch",
        "RGB Split Glitch",
        "Film Roll",
        "Lens Flare Flash",
        "Pixelate",
    ],
}

from . import animated_transitions as animated
TRANSITION_SUBSECTIONS.update(animated.CATEGORIES)
TRANSITION_SUBSECTIONS.update(animated.EXTRA_CATEGORIES)

# Flat list of all transition names
TRANSITION_NAMES: list[str] = [name for names in TRANSITION_SUBSECTIONS.values() for name in names]
TRANSITION_SET: set[str] = set(TRANSITION_NAMES)

# Reverse lookup for category
SUBSECTION_BY_TRANSITION: dict[str, str] = {
    name: sub for sub, names in TRANSITION_SUBSECTIONS.items() for name in names
}

# Transition icon mapping to dedicated professional vector assets
TRANSITION_ICONS: dict[str, str] = {
    "Cross Dissolve": "trans-cross-dissolve",
    "Dip to Color / White Flash": "trans-white-flash",
    "Dip to Black": "trans-dip-black",
    "Blur Dissolve": "trans-blur-dissolve",
    "Additive Dissolve": "trans-additive-dissolve",
    "Smooth Dissolve": "trans-smooth-dissolve",
    "Wipe Left": "trans-wipe-left",
    "Wipe Right": "trans-wipe-right",
    "Wipe Up": "trans-wipe-up",
    "Wipe Down": "trans-wipe-down",
    "Split Wipe": "trans-split-wipe",
    "Clock Wipe": "trans-clock-wipe",
    "Push Left (Swipe)": "trans-push-left",
    "Push Right (Swipe)": "trans-push-right",
    "Push Up (Swipe)": "trans-push-up",
    "Push Down (Swipe)": "trans-push-down",
    "Slide In": "trans-slide-in",
    "Slide Out": "trans-slide-out",
    "Zoom In (Whoosh)": "trans-zoom-whoosh",
    "Whip Pan Transition": "trans-whip-pan",
    "Digital Glitch": "trans-digital-glitch",
    "RGB Split Glitch": "trans-rgb-glitch",
    "Film Roll": "trans-film-roll",
    "Lens Flare Flash": "trans-lens-flare",
    "Pixelate": "trans-pixelate",
}

# Transition descriptions
TRANSITION_DESCRIPTIONS: dict[str, str] = {
    "Cross Dissolve": "Smooth standard cross-fade blending between two clips.",
    "Dip to Color / White Flash": "High-impact brightness flash fading from outgoing clip into white/color, then into incoming clip.",
    "Dip to Black": "Fades outgoing clip cleanly to black before fading up incoming clip.",
    "Blur Dissolve": "Cross dissolve with peak Gaussian blur at the edit cut point.",
    "Additive Dissolve": "Both clips at full strength in the middle: the picture blooms bright, then settles on the new clip.",
    "Smooth Dissolve": "Cinematic S-curve dissolve with balanced midtone roll-off.",
    "Wipe Left": "Linear wipe moving from right to left across the screen.",
    "Wipe Right": "Linear wipe moving from left to right across the screen.",
    "Wipe Up": "Linear wipe moving from bottom to top.",
    "Wipe Down": "Linear wipe moving from top to bottom.",
    "Split Wipe": "Curtain wipe opening or closing from the screen center.",
    "Clock Wipe": "Radial clock sweep revealing the incoming video.",
    "Push Left (Swipe)": "Popular dynamic swipe pushing the outgoing clip left as the new clip enters.",
    "Push Right (Swipe)": "Dynamic swipe pushing the outgoing clip right.",
    "Push Up (Swipe)": "Dynamic vertical swipe pushing the outgoing clip up.",
    "Push Down (Swipe)": "Dynamic vertical swipe pushing the outgoing clip down.",
    "Slide In": "Incoming clip slides smoothly in over the outgoing clip.",
    "Slide Out": "Outgoing clip slides away revealing the stationary incoming clip underneath.",
    "Zoom In (Whoosh)": "Zooms into the old clip with a zoom blur and lands on the new one as it settles.",
    "Whip Pan Transition": "Fast camera whip: the old clip streaks away and the new one streaks in, with directional motion blur.",
    "Digital Glitch": "Cyberpunk digital glitch with horizontal block slicing and digital artifacts.",
    "RGB Split Glitch": "Chromatic aberration glitch shifting red, green, and blue color planes.",
    "Film Roll": "Vertical film frame-line roll transition with vintage slip.",
    "Lens Flare Flash": "Cinematic horizontal lens flare flash bursting across the cut point.",
    "Pixelate": "Pixelated mosaic transition dissolving into the next scene.",
}

TRANSITION_DESCRIPTIONS.update(animated.DESCRIPTIONS)
TRANSITION_ICONS.update({name:('puzzle' if 'Puzzle' in name else 'sparkles' if name in animated.CATEGORIES['Pieces & Particles'] else 'waves' if name in animated.CATEGORIES['Distortion & Flow'] else 'shapes') for name in animated.NAMES})
TRANSITION_ICONS.update({name:('layers' if name in animated.EXTRA_CATEGORIES['Motion & Camera'] else 'shapes') for name in animated.EXTRA_NAMES})

# FFmpeg xfade transition filter mapping
XFADE_MAP: dict[str, str] = {
    "Cross Dissolve": "fade",
    "Dip to Color / White Flash": "fadewhite",
    "Dip to Black": "fadeblack",
    "Blur Dissolve": "dissolve",
    "Additive Dissolve": "dissolve",
    "Smooth Dissolve": "smoothleft",
    "Wipe Left": "wipeleft",
    "Wipe Right": "wiperight",
    "Wipe Up": "wipeup",
    "Wipe Down": "wipedown",
    "Split Wipe": "horzopen",
    "Clock Wipe": "radial",
    "Push Left (Swipe)": "slideleft",
    "Push Right (Swipe)": "slideright",
    "Push Up (Swipe)": "slideup",
    "Push Down (Swipe)": "slidedown",
    "Slide In": "slideleft",
    "Slide Out": "slideright",
    "Zoom In (Whoosh)": "zoomin",
    "Whip Pan Transition": "hrslice",
    "Digital Glitch": "pixelize",
    "RGB Split Glitch": "pixelize",
    "Film Roll": "vertopen",
    "Lens Flare Flash": "fadewhite",
    "Pixelate": "pixelize",
}


@dataclass
class Transition(IndexedRecord):
    id: str
    name: str
    category: str = "Dissolve"
    track: str = "video_1"
    start: float = 0.0
    duration: float = 0.80
    left_item_id: str = ""
    right_item_id: str = ""
    alignment: str = "center"  # "center", "start", "end"
    properties: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.category:
            self.category = SUBSECTION_BY_TRANSITION.get(self.name, "Dissolve")
        if not self.properties:
            self.properties = default_transition_properties(self.name)
        # Ensure minimum safe duration (50ms)
        self.duration = max(0.05, min(10.0, float(self.duration)))

    @property
    def end(self) -> float:
        return self.start + self.duration

    def contains_time(self, t: float) -> bool:
        return self.start <= t < self.end

    def progress(self, t: float) -> float:
        if self.duration <= 0.0:
            return 1.0
        return max(0.0, min(1.0, (t - self.start) / self.duration))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transition":
        d = dict(data)
        return cls(
            id=d.get("id", ""),
            name=d.get("name", "Cross Dissolve"),
            category=d.get("category", ""),
            track=d.get("track", "video_1"),
            start=float(d.get("start", 0.0)),
            duration=float(d.get("duration", 0.80)),
            left_item_id=d.get("left_item_id", ""),
            right_item_id=d.get("right_item_id", ""),
            alignment=d.get("alignment", "center"),
            properties=d.get("properties", {}),
        )


def default_transition_properties(name: str) -> dict[str, Any]:
    """Return default parameters for the specified transition name."""
    if name in animated.ALL_NAMES:return animated.defaults(name)
    props: dict[str, Any] = {
        "easing": "Ease In-Out",
    }
    if name == "Dip to Color / White Flash":
        props.update({
            "color": "#ffffff",
            "intensity": 1.0,
            "hold_duration": 0.05,
        })
    elif name == "Dip to Black":
        props.update({
            "color": "#000000",
            "intensity": 1.0,
            "hold_duration": 0.05,
        })
    elif name == "Blur Dissolve":
        props.update({
            "blur_radius": 24,
            "direction": "Both",
        })
    elif name in ("Wipe Left", "Wipe Right", "Wipe Up", "Wipe Down"):
        props.update({
            "feather": 15,
            "border_width": 0,
            "border_color": "#ffffff",
        })
    elif name == "Split Wipe":
        props.update({
            "direction": "Horizontal",
            "feather": 10,
        })
    elif name == "Clock Wipe":
        props.update({
            "feather": 5,
        })
    elif name in ("Push Left (Swipe)", "Push Right (Swipe)", "Push Up (Swipe)", "Push Down (Swipe)"):
        props.update({
            "motion_blur": True,
            "feather": 0,
        })
    elif name in ("Slide In", "Slide Out"):
        props.update({
            "direction": "Left",
            "shadow": True,
        })
    elif name == "Zoom In (Whoosh)":
        props.update({
            "zoom_scale": 2.5,
            "motion_blur": True,
        })
    elif name == "Whip Pan Transition":
        props.update({
            "direction": "Left",
            "blur_strength": 30,
        })
    elif name == "Digital Glitch":
        props.update({
            "glitch_strength": 0.8,
            "block_size": 24,
            "slice_count": 8,
        })
    elif name == "RGB Split Glitch":
        props.update({
            "offset_px": 16,
            "shake": True,
        })
    elif name == "Film Roll":
        props.update({
            "rolls": 1,
            "flicker": True,
        })
    elif name == "Lens Flare Flash":
        props.update({
            "flare_color": "#fffaee",
            "intensity": 1.0,
        })
    elif name == "Pixelate":
        props.update({
            "max_pixel_size": 32,
        })
    return props


def apply_easing(progress: float, easing_type: str = "Ease In-Out") -> float:
    """Evaluate non-linear easing curve for normalized progress [0.0, 1.0]."""
    p = max(0.0, min(1.0, progress))
    if easing_type == "Linear":
        return p
    elif easing_type == "Ease In":
        return p * p
    elif easing_type == "Ease Out":
        return 1.0 - (1.0 - p) * (1.0 - p)
    elif easing_type == "Smooth S-Curve":
        # Smoothstep
        return p * p * (3.0 - 2.0 * p)
    else:  # "Ease In-Out" default
        if p < 0.5:
            return 2.0 * p * p
        else:
            return 1.0 - math.pow(-2.0 * p + 2.0, 2) / 2.0


def composite_transition(
    painter: QPainter,
    dest_rect: QRectF,
    img_a: QImage | None,
    img_b: QImage | None,
    transition: Transition,
    raw_progress: float,
) -> None:
    """Draw the transition between image A (outgoing) and image B (incoming) into dest_rect (the non-card route)."""
    # Every transition is one map in animated_transitions, the same one the graphics card draws.
    # For the 25 originals both pictures are the clips' own crops and dest_rect is their shared rectangle.
    if transition.name not in animated.MAPPED_NAMES:return
    image=animated.composite(img_a,img_b,transition,raw_progress,(max(1,round(dest_rect.width())),max(1,round(dest_rect.height()))))
    painter.drawImage(dest_rect,image)
