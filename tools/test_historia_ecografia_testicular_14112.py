"""Ecografía testicular: subtype, exact patient, and synthetic report rendering."""
import ast
import asyncio
import html
import json
import re
import sqlite3
import uuid
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"historia-clinica/app"
source=(APP/"informes_clinicos.py").read_text(encoding="utf-8")
tree=ast.parse(source)
names={"_report_kind","_report_fields","_stored_raw_fields","_legacy_uretra","_body_from_fields","_age_at","_valid_date","_print_html","_has_report_signature","save_report","_report_row"}
nodes=[]
for n in tree.body:
    if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {"REPORT_TYPES","TYPE_BY_STORAGE"} for t in n.targets):
        nodes.append(n)
    if isinstance(n,ast.FunctionDef) and n.name in names:
        nodes.append(n)
save=next(n for n in ast.walk(tree) if isinstance(n,ast.AsyncFunctionDef) and n.name=="save_report")
save.decorator_list=[]
nodes.append(save)
class Response:
    def __init__(self,content,status_code=200): self.content=content;self.status_code=status_code
with TemporaryDirectory() as td:
    db_path=Path(td)/"test.sqlite"
    def connect(path):
        c=sqlite3.connect(path);c.row_factory=sqlite3.Row;return c
    def patient(c,p):
        return c.execute("SELECT * FROM patients WHERE id=?",(p,)).fetchone()
    with connect(db_path) as c:
        c.executescript("""
        CREATE TABLE patients(id TEXT PRIMARY KEY,name TEXT,national_id TEXT,birth_date TEXT,sex TEXT);
        INSERT INTO patients VALUES('p1','PACIENTE SINTÉTICO','0000000000','2000-01-01','M'),('p2','OTRO','0000000001','2001-01-01','M');
        CREATE TABLE encounters(id TEXT,patient_id TEXT,deleted_at TEXT);
        INSERT INTO encounters VALUES('e1','p1',NULL),('e2','p2',NULL);
        CREATE TABLE certificates(id TEXT PRIMARY KEY,patient_id TEXT,encounter_id TEXT,issued_at TEXT,diagnosis TEXT,cie10 TEXT,
          additional_diagnosis TEXT,additional_cie10 TEXT,procedure_text TEXT,rest_days INTEGER,rest_from TEXT,rest_to TEXT,
          body_text TEXT,certificate_no TEXT,certificate_type TEXT,extra_json TEXT,created_at TEXT,updated_at TEXT,deleted_at TEXT);
        CREATE TABLE electronic_signatures(document_type TEXT,document_id TEXT);
        """)
    ns={"json":json,"re":re,"date":date,"datetime":datetime,"_e":lambda x:html.escape(str(x or "")),
        "db_path":db_path,"_connect":connect,"_canonical_patient_id":lambda c,p:p,"_patient":patient,
        "_now":lambda:datetime.now().isoformat(),"_id":lambda:str(uuid.uuid4()),"Request":object,"JSONResponse":Response}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"isolated_reports","exec"),ns)
    kind="ecografia_testicular"
    values={"testiculo_derecho":"Hallazgo de prueba derecho","testiculo_izquierdo":"Hallazgo de prueba izquierdo",
            "cordones_doppler":"Descripción de prueba Doppler","conclusion":"Conclusión de prueba"}
    assert set(values)=={k for k,_,_ in ns["REPORT_TYPES"][kind]["fields"]}
    assert ns["_report_fields"](None,kind)==dict.fromkeys(values,"")
    def submit(**kw):
        payload=dict(type=kind,patient_id="p1",encounter_id="e1",from_consultation=True,issued_date="2026-11-30",fields=values)
        payload.update(kw)
        class Request:
            async def json(self):return payload
        return asyncio.run(ns["save_report"](Request()))
    result=submit()
    assert result.status_code==200,result.content
    cid=result.content["id"]
    assert submit(encounter_id="e2").status_code==409
    assert submit(report_id=cid,type="ecografia",fields={"estudio":"Otro tipo"}).status_code==409
    assert submit(report_id=cid,patient_id="p2",encounter_id="e2").status_code==409
    with connect(db_path) as c:
        row=ns["_report_row"](c,cid)
        assert row["certificate_type"]=="report_ultrasound"
        assert ns["_report_kind"](row)==kind
        assert ns["_report_kind"]({"certificate_type":"report_ultrasound","extra_json":"{}"})=="ecografia"
        assert ns["_report_fields"](row,kind)==values
        pdf_html=ns["_print_html"](row,{},False)
        assert "INFORME DE ECOGRAFÍA TESTICULAR" in pdf_html and "/static/doctor_logo.png" in pdf_html
        for v in values.values():assert v in pdf_html
        assert "Riñón derecho" not in pdf_html
        c.execute("INSERT INTO electronic_signatures VALUES('informe',?)",(cid,))
        panel={}
        exec(compile((APP/"patient_document_panel.py").read_text(encoding="utf-8"),"panel","exec"),panel)
        docs=panel["read_documents"](c,"p1")
        assert len(docs)==1 and docs[0]["kind"]=="informe" and docs[0]["label"]=="Informe de ecografía testicular" and docs[0]["signed"]
        assert panel["read_documents"](c,"p2")==[]
    assert submit(report_id=cid).status_code==409
assert "&tipo=ecografia_testicular" in (APP/"documentos_clinicos.py").read_text(encoding="utf-8")
print("HISTORIA_14112_TESTICULAR_SUBTYPE_PATIENT_SIGNATURE_TEMPLATE_OK")
