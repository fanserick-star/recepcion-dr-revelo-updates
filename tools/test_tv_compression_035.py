"""Synthetic speech-like audio verifies loudness, silence and peak safety."""
import array, io, math, sys, wave
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"recepcion/app"))
from reception_tv_speech import amplify_call_wav
def wav(values):
    b=io.BytesIO()
    with wave.open(b,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(22050)
        a=array.array("h",values)
        if sys.byteorder!="little": a.byteswap()
        w.writeframes(a.tobytes())
    return b.getvalue()
def read(data):
    with wave.open(io.BytesIO(data),"rb") as w:
        assert w.getframerate()==22050 and w.getsampwidth()==2
        a=array.array("h",w.readframes(w.getnframes()))
        if sys.byteorder!="little": a.byteswap()
        return a
def rms(a):return math.sqrt(sum(x*x for x in a)/len(a))
x=[int((1400 if i<11025 else 6500)*math.sin(2*math.pi*600*i/22050)) for i in range(22050)]
raw=wav(x)
old=read(amplify_call_wav(raw,150,normalize_voice=True))
new=read(amplify_call_wav(raw,150,normalize_voice=True,broadcast_voice=True))
assert len(new)==len(x)
assert rms(new)>1.15*rms(old), (rms(new),rms(old))
assert max(map(abs,new))<=31100
assert not any(read(amplify_call_wav(raw,0,normalize_voice=True,broadcast_voice=True)))
assert not any(read(amplify_call_wav(wav([0]*22050),200,normalize_voice=True,broadcast_voice=True)))
print("TV_BROADCAST_VOICE_COMPRESSION_OK")
