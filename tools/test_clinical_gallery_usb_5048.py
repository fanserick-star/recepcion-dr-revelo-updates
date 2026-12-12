"""Synthetic pairing, gallery, and technical thumbnail guards."""
import ast
import re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
py=(root/"recepcion/app/clinical_video_library.py").read_text(encoding="utf-8")
js=(root/"recepcion/app/static/clinical_delivery.js").read_text(encoding="utf-8")
nodes=[n for n in ast.parse(py).body if isinstance(n,ast.FunctionDef) and n.name in {"_usb_thumbnail_name","_pair_usb_thumbnails"}]
scope={"re":re,"Path":Path}
exec(compile(ast.Module(body=nodes,type_ignores=[]),"usb_pair","exec"),scope)
def entry(name,kind,folder="video",drive="D",token="x"):
    return dict(name=name,kind=kind,folder=folder,drive=drive,token=token,supported=True,size=10000)
visible,technical=scope["_pair_usb_thumbnails"]([entry("20261210_161250.mp4","video"),entry("20261210_161250_ths.JPG","image",token="preview"),entry("20261210_161250.jpg","image"),entry("20261210_161250.mp4","video",folder="other"),entry("other_ths.jpg","image")])
assert technical==2 and len(visible)==3
assert visible[0]["preview_token"]=="preview"
assert "preview_token" not in visible[2]
assert visible[1]["name"].endswith(".jpg")
assert 'if _usb_thumbnail_name(Path(path).name)' in py and 'if _usb_thumbnail_name(filename)' in py
assert 'def reception_usb_preview' in py and '_require_reception_loopback(request)' in py
assert "confirmVideoArchive(selected)" in js
assert "if(state.pid!==pid)" in js
assert "importUsbSelection" in js and "studySection" in js and "panels.deliveries" in js
print("CLINICAL_GALLERY_USB_TECHNICAL_THUMBNAILS_PATIENT_SELECTION_OK")

assert 'def reception_usb_play' in py and '_local_mp4_response(Path(path)' in py
assert "grids[item.kind==='image'?'image':'video'].append(row)" in js
assert "openLocalMedia('/api/clinical-videos/usb/play/" in js
assert "openLocalMedia('/api/clinical-videos/usb/preview/" in js
assert "documents,study_id:existing.value" in js
assert "await confirmStudyArchive(snapshot)" in js and "dialog.showModal()" in js
assert "window.confirm('Agrupar " not in js
assert "JSON.stringify(payload)" in js and "state.pid===snapshot.pid" in js

# Gallery, scoped archive confirmations and delivery progress independent of the modal.
assert 'rp-study-gallery-overview' in js and 'expandedStudies' in js
assert 'createStudyCornerProgress()' in js and 'corner.finish(result,null)' in js
assert 'confirmArchiveAction(' in js and 'window.confirm(message)' not in js
assert 'clinicalLoadedRoot===root' in js and 'serial===clinicalLoadSerial' in js
assert 'Se conserva la última vista' in js
