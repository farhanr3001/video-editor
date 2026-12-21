"""Runs only inside the optional isolated runtimes; never imported by the editor.

vocal_worker.py MODELS OUTPUT PACKAGES LIST
LIST names one source wave per line. Every source is separated in one process, so the model loads once. The vocals are
written one after another into OUTPUT. The NVIDIA graphics engine supplies the graphics
card engine; PACKAGES is where the separation package itself lives. It never runs the
model on the processor.
"""
import sys
from pathlib import Path


def main(repo,output,packages,listing):
    sources=Path(listing).read_text(encoding="utf-8").splitlines()
    print("KINETIC_PROGRESS 9 Loading vocal separation model",flush=True)
    import torch
    if not torch.cuda.is_available():raise RuntimeError("No usable NVIDIA graphics card was found. Update its driver, then try again.")
    # That runtime has no torchaudio, and separation never uses it.
    import types
    sys.path.append(packages); sys.modules.setdefault("torchaudio",types.ModuleType("torchaudio"))
    import soundfile as sf
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    torch.set_num_threads(1); torch.set_num_interop_threads(1)
    model=get_model("955717e8",repo=Path(repo)); model.eval(); model.to("cuda")
    infos=[sf.info(source) for source in sources]
    assert all(info.samplerate==44100 and info.channels==2 for info in infos)
    everything=max(1,sum(info.frames for info in infos)); done=0; block=44100*20; context=44100*2
    with sf.SoundFile(output,"w",samplerate=44100,channels=2,subtype="FLOAT") as target:
        for source in sources:
            with sf.SoundFile(source) as stream:
                total=len(stream)
                for begin in range(0,total,block):
                    end=min(total,begin+block); left=max(0,begin-context); right=min(total,end+context)
                    stream.seek(left); audio=stream.read(right-left,dtype="float32",always_2d=True).T
                    wav=torch.from_numpy(audio); ref=wav.mean(0); mean=ref.mean(); std=ref.std().clamp(min=1e-8)
                    with torch.inference_mode():
                        stems=apply_model(model,((wav-mean)/std)[None],device="cuda",shifts=0,split=True,overlap=.25,progress=False,num_workers=0,segment=5)[0]
                        vocal=(stems[model.sources.index("vocals")].cpu()*std+mean).numpy()
                    target.write(vocal[:,begin-left:end-left].T); done+=end-begin
                    print(f"KINETIC_PROGRESS {10+85*done/everything:.1f} Separating vocals on the graphics card · {done/44100:.0f} / {everything/44100:.0f} seconds",flush=True)
    print("KINETIC_PROGRESS 96 Vocal separation complete",flush=True)


if __name__=="__main__":main(*sys.argv[1:])
