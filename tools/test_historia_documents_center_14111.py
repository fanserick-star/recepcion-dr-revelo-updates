"""Synthetic document-center regression; no real patient, Neon, or signature."""
from __future__ import annotations
import ast
import asyncio
import html
import json
import re
import sqlite3
import threading
import uuid
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"historia-clinica/app"
app=(APP/"app.py").read_text(encoding="utf-8")
doc=(APP/"documentos_clinicos.py").read_text(encoding="utf-8")
sign=(APP/"firma_electronica.py").read_text(encoding="utf-8")
panel=(APP/"patient_document_panel.py").read_text(encoding="utf-8")
for source in (app,doc,sign,panel):
    ast.parse(source)
assert 'id="hcDocumentsBack"' in app and "hc-documents-workspace" in app
assert "kind==='hub'?'/documentos/centro'" in app
assert 'data-hub-url="/documentos/centro?patient_id=' in app
assert "data-documents-hub" in app and "historiaReturnToDocuments" in app
assert "width:min(1120px,calc(100vw - 100px))" in app and "backdrop-filter:blur(5px)" in app
assert app.count('id="patient-docs-open"') == 1
start=app.index('<div class="cp-profile-actions" aria-label="Acciones del paciente">')
end=app.index("{secondary_actions}",start)
assert "Crear documentos" in app[start:end] and "{consult_action}" in app[start:end]
assert "window.historiaOpenClinicalOverlay?.(documentUrl)" in app
assert "document_free" in panel and "Documento libre" in panel
assert "_FREE_DOCUMENT_LOCK" in sign and "return signed_original_readonly(request, kind, doc_id)" in sign
tree=ast.parse(doc)
def extract(name):
    node=next(n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name)
    node.decorator_list=[]
    return node
class Response:
    def __init__(self,content,status_code=200): self.content=content;self.status_code=status_code
with TemporaryDirectory() as d:
    path=Path(d)/"synthetic.sqlite"
    def conn(path):
        c=sqlite3.connect(path)
        c.row_factory=sqlite3.Row
        return c
    with conn(path) as c:
        c.executescript("""
        CREATE TABLE patients(id TEXT PRIMARY KEY,name TEXT);
        INSERT INTO patients VALUES('P1','PACIENTE FICTICIO'),('P2','OTRO PACIENTE');
        CREATE TABLE encounters(id TEXT PRIMARY KEY,patient_id TEXT);
        INSERT INTO encounters VALUES('E1','P1'),('E2','P2');
        CREATE TABLE certificates(id TEXT PRIMARY KEY,patient_id TEXT,encounter_id TEXT,issued_at TEXT,
          diagnosis TEXT,cie10 TEXT,additional_diagnosis TEXT,additional_cie10 TEXT,procedure_text TEXT,
          rest_days INTEGER,rest_from TEXT,rest_to TEXT,body_text TEXT,certificate_no TEXT,
          certificate_type TEXT,extra_json TEXT,created_at TEXT,updated_at TEXT,deleted_at TEXT);
        CREATE TABLE electronic_signatures(document_type TEXT,document_id TEXT);
        """)
    def lookup(c,table,id_):
        return c.execute(f"SELECT * FROM {table} WHERE id=?",(id_,)).fetchone()
    ns={"_connect":conn,"db_path":path,"_canonical_patient_id":lambda c,p:p,
        "_patient":lambda c,p:lookup(c,"patients",p),"_encounter":lambda c,p:lookup(c,"encounters",p),
        "_now":lambda:datetime.now().isoformat(),"_id":lambda:str(uuid.uuid4()),
        "_e":lambda s:html.escape(str(s)), "date":date,"datetime":datetime,"json":json,"re":re,
        "Request":object,"JSONResponse":Response,"firma":SimpleNamespace(_require_local=lambda r:None,_FREE_DOCUMENT_LOCK=threading.RLock())}
    exec(compile(ast.Module(body=[extract("free_document_save"),extract("_paginate_free_document")],type_ignores=[]),"synthetic","exec"),ns)
    def save(**kw):
        body=dict(patient_id="P1",encounter_id="E1",title="Indicaciones de prueba",issued_date="2026-11-30",body_text="Texto de prueba\nCon minúsculas y ñ.")
        body.update(kw)
        class Request:
            async def json(self):return body
        return asyncio.run(ns["free_document_save"](Request()))
    created=save()
    assert created.status_code==200,created.content
    cid=created.content["id"]
    assert save(document_id=cid,patient_id="P2",encounter_id="E2").status_code==409
    assert save(encounter_id="E2").status_code==409
    assert save(document_id=cid,title="Título actualizado").status_code==200
    with conn(path) as c:
        row=lookup(c,"certificates",cid)
        assert row["certificate_type"]=="document_free" and row["procedure_text"]=="Título actualizado"
        assert row["body_text"]=="Texto de prueba\nCon minúsculas y ñ." and row["diagnosis"]==""
        c.execute("INSERT INTO electronic_signatures VALUES('certificado',?)",(cid,))
    assert save(document_id=cid,title="Cambio no autorizado").status_code==409
    assert save(title="").status_code==400
    assert save(document_id="missing").status_code==404
    with conn(path) as c:
        n={}
        exec(compile(panel,"patient_document_panel.py","exec"),n)
        docs=n["read_documents"](c,"P1")
        assert len(docs)==1 and docs[0]["label"]=="Documento libre" and docs[0]["signed"]
        assert docs[0]["description"]=="Título actualizado"
        assert n["read_documents"](c,"P2")==[]
    template="<html><head></head><main class='sheet'><div class='cert-title'>Título</div><div class='body'>content</div><div class='sign'>FIRMA</div><img class='watermark'><footer>PIE</footer></main></html>"
    rendered=ns["_paginate_free_document"](template,"\n".join("línea "+str(i)+" <texto>" for i in range(40)))
    assert rendered.count("<main class='sheet'>")==3 and rendered.count("FIRMA")==1 and rendered.count("PIE")==3
    assert "&lt;texto&gt;" in rendered and "<texto>" not in rendered
print("HISTORIA_14111_DOCUMENT_CENTER_FREE_EXACT_PATIENT_SIGNED_IMMUTABLE_A4_OK")
