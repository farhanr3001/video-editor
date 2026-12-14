"""Transparent compound movies the graphics card can make and play.

Ordinary hardware video has no transparency. A packed movie is twice as tall: the
picture as drawn over black on top, and below it how solid each pixel is. The native
compositor writes it, the viewer and the exporter put it back together on the card.
The helpers here are for the few readers that work on decoded pixels instead.
"""
from pathlib import Path

SUFFIX = '-matte.mkv'
TALLEST = 8192  # The largest side NVENC accepts, for HEVC.


def packed(path):
    return str(path).endswith(SUFFIX)


def path_for(path):
    path = Path(path)
    return path.with_name(path.stem + SUFFIX)


def picture_only():
    return 'crop=iw:ih/2:0:0'


def unpack_filter():
    """One input, one output: straight RGBA at the real size."""
    return ('format=gbrp,split[packed_a][packed_b];[packed_a]crop=iw:ih/2:0:0[packed_c];[packed_b]crop=iw:ih/2:0:ih/2,extractplanes=g[packed_m];'
            '[packed_c][packed_m]alphamerge,unpremultiply=inplace=1')


def unpack(pixels):
    """Straight RGBA from one decoded RGB(A) frame."""
    import numpy as np
    half = pixels.shape[0] // 2
    solid = pixels[half:half * 2, :, 1]
    solid = np.where(solid < 3, 0, np.where(solid > 252, 255, solid)).astype(np.uint8)
    scale = solid.astype(np.uint16)[..., None]
    colour = np.minimum(255, (pixels[:half, :, :3].astype(np.uint32) * 255 + scale // 2) // np.maximum(scale, 1)).astype(np.uint8)
    colour[solid == 0] = 0
    return np.ascontiguousarray(np.dstack((colour, solid)))
