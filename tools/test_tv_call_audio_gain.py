"""Regression checks for independent call audio (no clinical data)."""
import array, io, sys, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"recepcion/app"))
from reception_tv_speech import amplify_call_wav, call_volume_percent

def wav(values):
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        data=array.array("h",values)
        if sys.byteorder!="little": data.byteswap()
        w.writeframes(data.tobytes())
    return buf.getvalue()

def samples(data):
    with wave.open(io.BytesIO(data),"rb") as w:
        assert w.getframerate()==22050 and w.getsampwidth()==2
        out=array.array("h",w.readframes(w.getnframes()))
        if sys.byteorder!="little": out.byteswap()
        return list(out)

raw=wav([0,1000,-1000,2000,-2000,30000,-30000])
assert amplify_call_wav(raw,100)==raw
assert samples(amplify_call_wav(raw,0))==[0]*7
assert samples(amplify_call_wav(raw,50))==[0,500,-500,1000,-1000,15000,-15000]
boost=samples(amplify_call_wav(raw,200))
assert boost[:5]==[0,2000,-2000,4000,-4000]
assert max(map(abs,boost))<=31100 and boost[-2]>30000 and boost[-1]==-boost[-2]
voice=wav([0,500,-500,1000,-1000]*100)
v=samples(amplify_call_wav(voice,150,normalize_voice=True))
assert v[1]>750 and v[3]>1500 and max(map(abs,v))<=31100
assert all(x==0 for x in samples(amplify_call_wav(voice,0,normalize_voice=True)))
assert call_volume_percent(None,150)==150
assert call_volume_percent("bad",100)==100
assert call_volume_percent(999,100)==200
assert call_volume_percent(-1,100)==0
print("TV_CALL_AUDIO_GAIN_MUTE_LIMITER_OK")
