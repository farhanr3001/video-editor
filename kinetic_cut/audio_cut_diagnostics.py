"""Disposable native audio-cut/seek checks. Never uses owner media or settings."""
import json
import os
import sys
import time
import wave
from pathlib import Path


def run(output):
    out = Path(output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ.update(KINETIC_CUT_HOME=str(out/"home"), QT_QPA_PLATFORM="windows",
                      QSG_RHI_BACKEND="d3d11")
    import numpy as np
    from PySide6.QtCore import QEventLoop, QTimer, Qt
    from PySide6.QtMultimedia import QMediaPlayer
    from PySide6.QtWidgets import QApplication
    from .model import MediaItem, Project, ProjectSettings, TimelineItem
    from .process import run as process

    # Optional source-only baseline uses the previously accepted frozen class.
    baseline = os.environ.get("KINETIC_AUDIO_BASELINE_EXE")
    if baseline:
        from PyInstaller.archive.readers import CArchiveReader
        from . import transport
        archive = CArchiveReader(baseline)
        pyz = archive.open_embedded_archive(next(n for n, v in archive.toc.items() if v[-1] == "z"))
        exec(pyz.extract("kinetic_cut.transport"), transport.__dict__)

    from .ui import MainWindow
    app = QApplication([])
    app.setProperty("kineticTestDiscardUnsaved", True)
    app.setQuitOnLastWindowClosed(False)
    report = dict(frozen=bool(getattr(sys, "frozen", False)), baseline=bool(baseline),
                  checks=[], cases=[], captured_buffers=[], speaker_loopback=False)

    def save():
        (out/"report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    def check(name, passed):
        report["checks"].append(dict(name=name, passed=bool(passed)))
        save()
        if not passed and not baseline:
            raise AssertionError(name)

    def wait(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def until(condition, seconds=6):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            if condition():
                return True
            wait(5)
        return False

    rate = 48000
    times = np.arange(rate*3)/rate
    signal = .25*np.sin(2*np.pi*220*times)
    removed = (times >= .9) & (times < 1.04)
    signal[removed] = .65*np.sin(2*np.pi*1300*times[removed])
    pcm = np.repeat((signal*32767).astype("<i2")[:, None], 2, axis=1)
    source = out/"marked-source.wav"
    with wave.open(str(source), "wb") as stream:
        stream.setnchannels(2)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(pcm.tobytes())
    compressed = out/"marked-source.m4a"
    process(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-c:a", "aac",
             "-b:a", "192k", str(compressed)], check=True, capture_output=True)

    window = MainWindow()
    window.autosave_timer.stop()
    window.preview_quality.request = lambda: None
    window.resize(1200, 800)
    window.show()
    transport = window.transport
    transport.set_monitor_gain(0)  # Decode normally without playing test tones to the owner.
    original_create = transport.create_decoder
    records = []
    case_name = ""

    def capture(key, buffer):
        decoder = transport.decoders.get(key)
        if not decoder or not transport.playing or key in transport.warm_keys or not buffer.isValid():
            return
        player, output, _ = decoder
        if output.isMuted() or not output.property("monitor_base_gain"):
            return
        records.append(dict(case=case_name, key=repr(key), source_us=buffer.startTime(),
                            duration_us=buffer.duration(), timeline=transport.position,
                            player_ms=player.position()))

    def create(key, media, video, audio_path):
        result = original_create(key, media, video, audio_path)
        if not video:
            player = transport.decoders[key][0]
            player.audioBufferOutput().audioBufferReceived.connect(lambda buffer: capture(key, buffer), Qt.QueuedConnection)
        return result

    transport.create_decoder = create
    for path in (source, compressed):
        media = MediaItem("m", str(path), "audio", path.name, 3, has_audio=True)
        project = Project(media=[media], timeline=[TimelineItem("left", "m", "audio_1", 0, .9),
                          TimelineItem("right", "m", "audio_1", 1.04, 1.96, in_point=1.04)])
        window.set_project(project)
        for repetition in range(3):
            for start in (.82, 1.065, 1.30, 1.045):
                case_name = f"{path.suffix}-{repetition}-{start}"
                transport.pause()
                transport.seek(start)
                check(case_name+" source loaded", until(lambda: all(d[0].mediaStatus() != QMediaPlayer.LoadingMedia
                      for d in transport.decoders.values()) and not getattr(transport, "_loading_audio_seeks", {})))
                wait(35)
                before = len(records)
                transport.play()
                check(case_name+" advances", until(lambda: transport.position >= max(1.35, start+.22)))
                transport.pause()
                rows = records[before:]
                right = [r for r in rows if r["timeline"] >= 1.055]
                wrong = [r for r in right if r["source_us"]+r["duration_us"] < 1_038_000]
                report["cases"].append(dict(name=case_name, buffers=len(rows), right_buffers=len(right),
                    stale_buffers=len(wrong), first_right_us=right[0]["source_us"] if right else None))
                check(case_name+" receives real decoded audio", bool(right))
                check(case_name+" no removed audio after right clip activation", not wrong)

        # Rapid realistic paused seek/play/pause must not restart a stale load.
        for start in (1.08, .95, 1.12, .88, 1.06):
            transport.seek(start)
            transport.play()
            wait(30)
            transport.pause()
        transport.seek(.96)
        transport.play()
        wait(25)
        check(path.suffix+" gap seek remains silent", all(output.isMuted() or output.volume() == 0
              for _, output, sink in transport.decoders.values() if sink is None))
        transport.pause()

    transport.pause()
    report["captured_buffers"] = records
    check("no audio preparation for plain trims", not transport.audio_pending and not transport.audio_cache)
    check("decoder count stays bounded", len(transport.decoders) <= 3)

    # Continuous blade cuts must keep the same real decoder and PCM clock.
    # QAudioBufferOutput is a decoded-buffer check, not speaker loopback.
    boundary_rows=[];boundary_starts=[]
    old_create=original_create
    def boundary_create(key,media,video,audio_path):
        result=old_create(key,media,video,audio_path)
        if not video:
            player=transport.decoders[key][0]
            native_play=player.play
            def begin():
                boundary_starts.append(dict(key=repr(key),clock=time.monotonic(),position=transport.position))
                native_play()
            player.play=begin
            def receive(buffer):
                if buffer.isValid() and transport.playing:
                    boundary_rows.append(dict(key=repr(key),start=buffer.startTime(),duration=buffer.duration(),
                                              position=transport.position,frames=buffer.frameCount()))
            player.audioBufferOutput().audioBufferReceived.connect(receive,Qt.QueuedConnection)
        return result
    transport.create_decoder=boundary_create
    continuous_cases=[]
    for path in (source,compressed):
        for fps in (30,60):
            media=MediaItem('continuous',str(path),'audio',path.name,3,has_audio=True)
            project=Project(settings=ProjectSettings(fps=fps),media=[media],timeline=[
                TimelineItem('continuous-left','continuous','audio_1',0,3)])
            for stamp in (.9,1.0417,1.35,1.7123):
                item=next(i for i in project.timeline if i.start<stamp<i.start+i.duration)
                project.split(item.id,stamp)
            window.set_project(project);transport.seek(.6)
            check(f'{path.suffix}-{fps} continuous source loads',until(lambda:not transport._loading_audio_seeks))
            wait(50);boundary_rows.clear();boundary_starts.clear()
            transport.play()
            check(f'{path.suffix}-{fps} plays across four unchanged splits',until(lambda:transport.position>2.05))
            transport.pause()
            rows=list(boundary_rows)
            keys={row['key'] for row in rows}
            check(f'{path.suffix}-{fps} one uninterrupted audio player',len(keys)==1 and len(boundary_starts)==1)
            check(f'{path.suffix}-{fps} receives audio on both sides',any(r['start']<850000 for r in rows) and any(r['start']>1800000 for r in rows))
            gaps=[b['start']-(a['start']+a['duration']) for a,b in zip(rows,rows[1:])]
            check(f'{path.suffix}-{fps} continuous decoded sample timestamps',all(abs(gap)<=1 for gap in gaps))
            continuous_cases.append(dict(source=path.suffix,fps=fps,players=len(keys),play_calls=len(boundary_starts),buffers=len(rows),max_sample_gap_us=max(map(abs,gaps),default=0)))

    # Different files still need separate sources: prime them beforehand and
    # hand over at the audio edge, independently of video-frame tick cadence.
    second=out/'second-source.wav';second.write_bytes(source.read_bytes())
    project=Project(settings=ProjectSettings(fps=30),media=[
        MediaItem('first-file',str(source),'audio','First',3,has_audio=True),
        MediaItem('second-file',str(second),'audio','Second',3,has_audio=True)],timeline=[
        TimelineItem('first','first-file','audio_1',0,.9137),
        TimelineItem('second','second-file','audio_1',.9137,1.5,in_point=1.2)])
    window.set_project(project);transport.seek(.5);wait(300);boundary_starts.clear();boundary_rows.clear()
    transport.play();check('different files play through join',until(lambda:transport.position>1.5));transport.pause()
    starts=[r for r in boundary_starts if 'second-file' in r['key']]
    check('different file is started once',len(starts)==1)
    check('different file handoff is scheduled at its audio edge',bool(starts) and 0<=starts[0]['position']-.9137<.025)
    check('different file receives its retained source samples',any('second-file' in r['key'] and r['start']>=1199000 for r in boundary_rows))
    report['continuous_audio_cases']=continuous_cases
    report['different_file_handoff']=dict(starts=starts,decoded_buffer_check=True,speaker_loopback=False)
    save()

    # Deliberately distinguish the two retained intervals visually. Reusing an
    # unpositioned player would otherwise leave a plausible-looking old frame.
    video = out/"marked-video.mp4"
    process(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=blue:s=640x360:r=60:d=3",
             "-vf", "drawbox=color=red:t=fill:enable='between(t,0.9,1.0399)',drawbox=color=green:t=fill:enable='gte(t,1.04)'",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video)], check=True, capture_output=True)
    media = MediaItem("video", str(video), "video", video.name, 3, 640, 360, 60)
    project = Project(settings=ProjectSettings(width=640, height=360, fps=60), media=[media], timeline=[
        TimelineItem("left-video", "video", "video_1", 0, .9),
        TimelineItem("right-video", "video", "video_1", 1.04, 1.96, in_point=1.04)])
    window.set_project(project)
    window.seek(.85)
    gpu = window.preview.gpu

    def colour_matches(channel):
        image = gpu.view.grabWindow()
        if image.isNull():
            return False
        colour = image.pixelColor(image.width()//2, image.height()//2)
        return colour.blue() > 200 if channel == "blue" else colour.green() > 90 and colour.blue() < 40 and colour.red() < 40

    blue = until(lambda: colour_matches("blue"), seconds=15)
    report["video_initial_diagnostics"] = gpu.diagnostics()
    gpu.view.grabWindow().save(str(out/"video-before.png"))
    check("native video initially shows retained blue section", blue)
    # Sample inside the retained frame, separately from Qt's tolerance for a
    # frame ending exactly on a millisecond-rounded seek boundary.
    transport.position = 1.06
    project.playhead = 1.06
    transport.sync()  # No explicit user-seek flag, as with a tick skipping a gap.
    green = until(lambda: colour_matches("green"))
    report["video_state"] = dict(timeline=transport.position, playhead=project.playhead,
        previous=repr(transport.previous_video), pending=repr(transport._pending_video_seeks),
        floors=repr(transport._video_seek_floor),
        sources=repr(getattr(gpu, "sources", {})), decoders=[dict(key=repr(key), position=player.position(),
        status=player.mediaStatus().name, state=player.playbackState().name, stamp=getattr(sink, "_frame_stamp", None))
        for key, (player, _, sink) in transport.decoders.items()])
    gpu.view.grabWindow().save(str(out/"video-after.png"))
    check("native video shared decoder enters retained green section", green)
    report["video_diagnostics"] = gpu.diagnostics()
    check("video remains GPU rendered", report["video_diagnostics"].get("graphics_backend") == "Direct3D11")
    # Exercise the complete native GPU video-export/mux path too, rather than
    # treating the standalone audio graph checks as a packaged export proof.
    from .exporter import export,ExportPreset
    import copy
    export_project=Project(settings=ProjectSettings(width=640,height=360,fps=60),media=[media,
        MediaItem('export-audio',str(source),'audio','Reference',3,has_audio=True)],timeline=[
        TimelineItem('export-video','video','video_1',0,3),
        TimelineItem('export-audio','export-audio','audio_1',0,3)])
    reference_audio=None
    report['export_continuity']=[]
    for label,split in (('unsplit',False),('split',True)):
        candidate=copy.deepcopy(export_project)
        if split:
            for stamp in (.17329,.42812,.90071,1.13509,1.63123):
                clip=next(i for i in candidate.timeline if i.track=='audio_1' and i.start<stamp<i.start+i.duration)
                candidate.split(clip.id,stamp)
        target=out/(label+'-gpu-export.mp4');messages=[]
        export(candidate,str(target),ExportPreset('Audio boundary verification','h264',4,192,'Diagnostic'),False,'NVIDIA',progress=lambda value,text:messages.append(text))
        native=any('Direct3D11 composition / NVENC' in message for message in messages)
        check(label+' export uses native GPU path',native)
        decoded=process(['ffmpeg','-v','error','-i',str(target),'-f','s16le','-acodec','pcm_s16le','pipe:1'],check=True,capture_output=True).stdout
        if reference_audio is None:reference_audio=decoded
        check(label+' full GPU export audio matches unsplit reference',decoded==reference_audio)
        report['export_continuity'].append(dict(name=label,native_gpu=native,decoded_bytes=len(decoded),matches_reference=decoded==reference_audio))
    window._project_clean = True
    window.close()
    check("normal diagnostic close", until(lambda: not window.isVisible()))
    report["passed"] = all(row["passed"] for row in report["checks"])
    save()
    return 0 if report["passed"] else 1
