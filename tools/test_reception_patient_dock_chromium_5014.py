"""Real Chromium 1600x900 test of the docked patient record in Reception.

Runs only against static files and synthetic demographics. No production login,
real patient data, Neon, billing, WhatsApp or clinical endpoints are called.
"""
from __future__ import annotations
import json
import threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"recepcion"/"app"
OUT=ROOT/"reports"/"reception-514-patients-dossier-1600x900.png"
OUT.parent.mkdir(parents=True,exist_ok=True)

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):
        super().__init__(*a,directory=str(APP),**kw)
    def log_message(self,*_):
        pass

server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/static/index.html"
try:
  with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    page=browser.new_page(viewport={"width":1600,"height":900},device_scale_factor=1)
    errors=[]
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    page.goto(url,wait_until="domcontentloaded",timeout=30000)
    page.wait_for_function("typeof openPatient==='function' && window.__reception501",timeout=20000)
    page.evaluate(r"""async () => {
      const patient={
        id:21,nombre:'PACIENTE APELLIDO LARGO SEGUNDO APELLIDO DOS NOMBRES',
        cedula:'0000000001',celular:'0990001234',
        correo:'persona-sintetica-muy-larga@example.invalid',
        fecha_nacimiento:'2002-03-07',lugar:'QUEVEDO',
        notas:'Observaciones para comprobar el panel derecho de la ficha.',
        visitas:[],visits:[],appointments:[],emissions:[],billing:[]
      };
      window.api=async url=>{
        if(String(url).includes('/api/patients/21/profile'))return patient;
        throw new Error('No synthetic endpoint: '+url);
      };
      window.loadClinicalDelivery=()=>{};
      document.querySelector('#app')?.classList.remove('hidden');
      document.querySelector('#login')?.classList.add('hidden');
      for(const section of document.querySelectorAll('#app>main>section'))
        section.classList.add('hidden');
      document.querySelector('#pacientes')?.classList.remove('hidden');
      document.querySelector('#patientResults').innerHTML=
        '<button class="patient-compact-row" type="button"><span class="patient-compact-main"><b class="patient-compact-name">PACIENTE SINTÉTICO</b></span></button>';
      await openPatient(21,'patients');
    }""")
    page.wait_for_function("document.querySelector('#modal.v501-docked-profile.v50-dossier-open .modalbox.v4413-profile-shell')!==null",timeout=12000)
    coords=page.evaluate(r"""() => {
      const rect=s=>{
        const el=document.querySelector(s);const r=el?.getBoundingClientRect();
        return r?{x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom}:null;
      };
      return {
        viewport:window.innerWidth,documentWidth:document.documentElement.scrollWidth,
        dossier:rect('#modal.v501-docked-profile .modalbox.v4413-profile-shell'),
        notes:rect('#modal.v501-docked-profile .v499-profile-note-panel'),
        personal:rect('#modal.v501-docked-profile .v499-personal-panel'),
        actions:rect('#modal.v501-docked-profile .v4413-profile-actions'),
        tabBar:rect('#modal.v501-docked-profile .v4413-profile-tabs'),
        patientList:rect('#patientResults'),
        computedWidth:getComputedStyle(document.querySelector('#modal .modalbox')).width,
        summary:document.querySelector('.v499-personal-panel')?.textContent||''
      };
    }""")
    print("PATIENT_DOCK_1600X900",json.dumps(coords,ensure_ascii=False))
    assert coords["dossier"] and coords["notes"] and coords["personal"] and coords["actions"],coords
    assert coords["dossier"]["x"]>=coords["patientList"]["right"]-10,coords
    for name in ("dossier","notes","personal","actions","tabBar"):
        assert coords[name]["x"]>=0 and coords[name]["right"]<=1592,(name,coords)
    assert coords["notes"]["width"]>=180 and coords["personal"]["width"]>=260,coords
    assert coords["documentWidth"]<=1602,coords
    assert "QUEVEDO" in coords["summary"],coords
    assert not errors,errors
    page.screenshot(path=str(OUT),full_page=False)
    # Inicio: reutiliza la MISMA ficha, pero en el centro; no abre panel lateral.
    page.evaluate(r"""async () => {
      closeModal();
      document.querySelector('#pacientes').classList.add('hidden');
      document.querySelector('#inicio').classList.remove('hidden');
      await openPatient(21,'home');
    }""")
    page.wait_for_function(
      "document.querySelector('#modal.v50-dossier-open:not(.v501-docked-profile) .v5021-dossier')!==null",
      timeout=12000
    )
    page.wait_for_timeout(50)
    home=page.evaluate(r"""() => {
      const m=document.querySelector('#modal'), box=m.querySelector('.modalbox');
      const b=box.getBoundingClientRect();
      return {x:b.x,y:b.y,width:b.width,height:b.height,
        centerX:b.x+b.width/2,centerY:b.y+b.height/2,
        overlay:getComputedStyle(m).display,
        backdrop:getComputedStyle(m).backgroundColor,
        fixed:getComputedStyle(m).position,
        documentWidth:document.documentElement.scrollWidth,
        docked:m.classList.contains('v501-docked-profile')};
    }""")
    print("HOME_PATIENT_MODAL_1600X900",json.dumps(home,ensure_ascii=False))
    assert not home["docked"],home
    assert home["overlay"]=="grid" and home["fixed"]=="fixed",home
    assert abs(home["centerX"]-800)<24 and abs(home["centerY"]-450)<24,home
    assert home["width"]<=1000 and home["height"]<=860,home
    assert home["documentWidth"]<=1602,home
    assert not errors,errors
    # Facturación: actual production assets, isolated from every live API.
    bpage=browser.new_page(viewport={"width":1600,"height":900},device_scale_factor=1)
    bpage.route("**/api/**",lambda route: route.fulfill(status=200,content_type="application/json",body=json.dumps(
        {"last_date":"2026-11-28","last_result":{"status":"complete"}} if "/night-close/status" in route.request.url else
        {"available":True,"date":"2026-11-28","run_status":"complete","run_skipped":0,"run_uncertain":0,
         "generated_at":"2026-11-30T15:00:00-05:00","financial":{
         "manual":{"count":3,"authorized":2,"in_process":1,"needs_review":0,"authorized_value_cents":8000,"in_process_value_cents":4000,"unknown_amount":0},
         "automatic":{"count":5,"authorized":5,"in_process":0,"needs_review":0,"authorized_value_cents":20000,"unknown_amount":0},
         "total":{"count":8,"authorized":7,"in_process":1,"needs_review":0,"authorized_value_cents":28000,"unknown_amount":0}}}
         if "/night-close/financial-report" in route.request.url else {})))
    bpage.goto(url,wait_until="domcontentloaded")
    bpage.wait_for_function("document.getElementById('v5024Report') && document.getElementById('rpNightFinancialReport')")
    bpage.evaluate(r"""async () => {
      document.querySelector('#app').classList.remove('hidden');
      document.querySelector('#login')?.classList.add('hidden');
      for(const section of document.querySelectorAll('#app>main>section'))section.classList.add('hidden');
      document.querySelector('#facturacion').classList.remove('hidden');
      document.querySelector('#bEstado').value='PENDIENTE';
      const items=Array.from({length:24},(_,i)=>({patient:{id:i+1,nombre:'PACIENTE SINTÉTICO '+(i+1),cedula:'0000000000'},
        visit:{id:i+1,fecha:'2026-11-28',valor:40,procedimiento:'Consulta médica',estado:'ACTIVA'},
        billing:{estado:'PENDIENTE'},azur:null}));
      window.api=async url=>String(url).startsWith('/api/billing?')?{items,counts:{PENDIENTE:24,APROBADA:0,EMITIDA:80}}:{};
      await window.loadBilling();
    }""")
    bpage.wait_for_function("document.querySelectorAll('#billingList .v4842-row').length===24")
    bpage.wait_for_timeout(100)
    for width,height in ((1600,900),(1366,768)):
        bpage.set_viewport_size({"width":width,"height":height})
        bpage.wait_for_timeout(100)
        coords=bpage.evaluate(r"""() => {
          const r=s=>{let a=document.querySelector(s).getBoundingClientRect();return {top:a.top,bottom:a.bottom,left:a.left,right:a.right,height:a.height};};
          return {viewport:innerHeight,doc:document.documentElement.scrollHeight,main:document.querySelector('#app>main').scrollHeight,
            queue:r('#v4842Workspace'),pager:r('#v5024Pager'),actions:r('#v4842Detail .v4842-detail-actions'),
            visible:[...document.querySelectorAll('#billingList .v4842-row:not([hidden])')].map(e=>e.getBoundingClientRect().bottom),
            list:r('#billingList'),report:getComputedStyle(document.querySelector('#rpNightFinancialReport')).display};
        }""")
        print("BILLING_QUEUE_VIEWPORT",width,height,json.dumps(coords))
        assert coords["queue"]["bottom"]<=height and coords["pager"]["bottom"]<=height,coords
        assert coords["actions"]["bottom"]<=height,coords
        assert coords["doc"]<=height+2 and coords["report"]=="none",coords
        assert len(coords["visible"])>=2 and max(coords["visible"])<=coords["list"]["bottom"]+1,coords
        from playwright.sync_api import expect
        expect(bpage.locator('#v5024Pager span')).to_contain_text("Página 1 de ")
        initial_key=bpage.locator('#billingList .v4842-row:not([hidden])').first.get_attribute("data-key")
        bpage.locator('#v5024Pager [data-next]').click()
        expect(bpage.locator('#v5024Pager span')).to_contain_text("Página 2 de ")
        assert bpage.locator('#billingList .v4842-row:not([hidden])').first.get_attribute("data-key")!=initial_key
        bpage.locator('#v5024Pager [data-prev]').click()
        expect(bpage.locator('#v5024Pager span')).to_contain_text("Página 1 de ")
        assert bpage.locator('#billingList .v4842-row:not([hidden])').first.get_attribute("data-key")==initial_key
    bpage.set_viewport_size({"width":1600,"height":900})
    bpage.screenshot(path=str(ROOT/"reports"/"reception-5024-billing-queue.png"))
    bpage.locator('#v5024Report').click()
    bpage.wait_for_function("document.querySelector('#rpFinanceSummary').textContent.includes('importe verificado')")
    assert bpage.locator('#v4842Workspace').is_hidden()
    assert bpage.locator('#rpNightFinancialReport').is_visible()
    assert bpage.locator('#rpFinancePrint').bounding_box()["y"]+bpage.locator('#rpFinancePrint').bounding_box()["height"]<=900
    bpage.screenshot(path=str(ROOT/"reports"/"reception-5024-billing-report.png"))
    bpage.locator('#v5024Report').click()
    assert bpage.locator('#v4842Workspace').is_visible()
    assert bpage.locator('#rpNightFinancialReport').is_hidden()
    bpage.close()
    browser.close()
finally:
  server.shutdown()
print("RECEPTION_PATIENT_DOCK_NO_RIGHT_CROP_1600X900_OK",OUT)
