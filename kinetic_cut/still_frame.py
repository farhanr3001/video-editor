"""One decoded frame of a source, for dialogs that draw on a still (tracking box, face box)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage


def decode_frame(path, kind, source_time, ffmpeg):
    if kind == 'image':
        image = QImage(path)
        if image.isNull():
            raise RuntimeError('The source image could not be opened.')
        return image.scaled(1280, 1280, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    from .process import run
    command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-ss', f'{source_time:.4f}', '-i', path, '-frames:v', '1', '-vf',
               'scale=1280:1280:force_original_aspect_ratio=decrease', '-f', 'image2pipe', '-vcodec', 'png', '-']
    result = run(command, capture_output=True, timeout=25)
    image = QImage()
    if result.returncode or not image.loadFromData(result.stdout, 'PNG'):
        raise RuntimeError('Could not decode this point of the clip. ' + result.stderr.decode(errors='replace')[-350:])
    return image
