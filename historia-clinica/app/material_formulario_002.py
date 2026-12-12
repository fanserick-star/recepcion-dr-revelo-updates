"""Blank two-page vector reproduction of SNS-MSP/HCU-form.002/2021.

This local printing material does not read, store or sign clinical data.
"""
from html import escape

GREEN = "#ccffcc"
LILAC = "#cdcaf0"
BLUE = "#a8d6ef"
LEFT, RIGHT = 28, 679


class FormPage:
    def __init__(self):
        self.parts = []

    def rect(self, x, y, w, h, fill="white"):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="#444" stroke-width=".75"/>')

    def text(self, x, y, label, size=9, bold=False, anchor="start", rotate=False):
        lines = label.split("\n")
        transform = f' transform="rotate(-90 {x} {y})"' if rotate else ""
        weight = "700" if bold else "400"
        for n, line in enumerate(lines):
            yy = y + (n - (len(lines)-1)/2) * (size + .4)
            self.parts.append(f'<text x="{x}" y="{yy}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" dominant-baseline="central"{transform}>{escape(line)}</text>')

    def heading(self, y, title, note="", h=18):
        self.rect(LEFT, y, RIGHT-LEFT, h, LILAC)
        self.text(LEFT+2, y+h/2, title, 13, True)
        if note:
            self.text(RIGHT-2, y+h/2, note, 6.4, anchor="end")

    def cells(self, xs, y, height, labels=None, fill="white", size=8, bold=False, align="middle", rotate=False):
        for i, (x, end) in enumerate(zip(xs, xs[1:])):
            color = fill[i] if isinstance(fill, (tuple, list)) else fill
            self.rect(x, y, end-x, height, color)
            if labels is not None and labels[i]:
                xx = (x+end)/2 if align == "middle" else x+2
                self.text(xx, y+height/2, labels[i], size, bold, align, rotate)

    def ruled(self, y, bottom, count):
        h = (bottom-y)/count
        for i in range(count):
            self.rect(LEFT, y+i*h, RIGHT-LEFT, h)

    def checks(self, bounds, y, h, labels, size=6.2, code_width=0, codes=None):
        for i, (x, end) in enumerate(zip(bounds, bounds[1:])):
            stop = end-19
            if code_width:
                self.rect(x, y, code_width, h, GREEN)
                self.text(x+1.5, y+h/2, codes[i], size, True)
            self.rect(x+code_width, y, stop-x-code_width, h, GREEN)
            self.text(x+code_width+1.4, y+h/2, labels[i], size)
            self.rect(stop, y, end-stop, h)

    def footer(self, y, name):
        self.text(LEFT, y, "SNS-MSP / HCU-form.002 / 2021", 7.5, True)
        self.text(RIGHT, y, name, 12, True, "end")

    def svg(self, title):
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 708 1000" '
                'role="img" aria-label="' + escape(title, quote=True) + '" '
                'font-family="Arial, Helvetica, sans-serif" fill="#111">'
                + "".join(self.parts) + "</svg>")


def _page_one():
    p = FormPage()
    p.heading(33, "A. DATOS DEL ESTABLECIMIENTO Y USUARIO / PACIENTE")
    xs = [28,161,220,361,543,648,679]
    p.cells(xs,51,22,["INSTITUCIÓN DEL SISTEMA","UNICÓDIGO","ESTABLECIMIENTO DE SALUD","NÚMERO DE HISTORIA CLÍNICA ÚNICA","NÚMERO DE ARCHIVO","No.\nHOJA"],GREEN,8,True)
    p.cells(xs,73,26)
    xs = [28,169,311,453,598,639,679]
    p.cells(xs,99,22,["PRIMER APELLIDO","SEGUNDO APELLIDO","PRIMER NOMBRE","SEGUNDO NOMBRE","SEXO","EDAD\n(Años)"],GREEN,8.2,True)
    p.cells(xs,121,28)
    p.cells([28,392,472,513,638,679],159,18,["B. MOTIVO DE CONSULTA","PRIMERA","","SUBSECUENTE",""],[LILAC,LILAC,"white",LILAC,"white"],10,True)
    # Left-align the section heading as in the paper form.
    p.rect(28,159,364,18,LILAC)
    p.text(30,168,"B. MOTIVO DE CONSULTA",13,True)
    p.ruled(177,202,1)
    labels = ["1. CARDIOPATÍA","2.\nHIPERTENSIÓN","3. ENF. C.\nVASCULAR","4. ENDÓCRINO\nMETABÓLICO","5. CÁNCER","6. TUBERCULOSIS","7. ENF.\nMENTAL","8. ENF.\nINFECCIOSA","9. MAL\nFORMACIÓN","10. OTRO"]
    bounds = [28,98,168,230,300,361,442,493,557,619,679]
    p.heading(212,"C. ANTECEDENTES PATOLÓGICOS PERSONALES","DATOS CLÍNICO - QUIRÚRGICOS, OBSTÉTRICOS, ALÉRGICOS RELEVANTES")
    p.checks(bounds,230,18,labels,5.9)
    p.ruled(248,344,4)
    p.heading(354,"D. ANTECEDENTES PATOLÓGICOS FAMILIARES")
    p.checks(bounds,372,17,labels,5.9)
    p.ruled(389,461,3)
    p.heading(471,"E. ENFERMEDAD O PROBLEMA ACTUAL","CRONOLOGÍA - LOCALIZACIÓN - CARACTERÍSTICAS - INTENSIDAD -\nFRECUENCIA - FACTORES AGRAVANTES")
    p.ruled(489,606,5)
    p.heading(616,"F. CONSTANTES VITALES Y ANTROPOMETRÍA")
    xs=[28,78,129,169,220,270,321,371,421,472,523,573,628,679]
    p.cells(xs[:3],634,66,["FECHA","HORA"],GREEN,9,True)
    vital=["Temperatura\n(°C)","Presión\nArterial\n(mmHg)","Pulso / min","Frecuencia\nRespiratoria\n/min","Peso (Kg)","Talla (cm)","IMC (Kg / m²)","Perímetro\nAbdominal\n(cm)","Hemoglobina\ncapilar (g/dl)","Glucosa\ncapilar (mg/dl)","Pulsioximetría\n(%)"]
    # Rotate complete text groups rather than individual lines.
    for i, label in enumerate(vital,2):
        x,end=xs[i],xs[i+1]
        p.rect(x,634,end-x,66,GREEN)
        cx,cy=(x+end)/2,667
        p.parts.append(f'<g transform="rotate(-90 {cx} {cy})">')
        p.text(cx,cy,label,8,True,"middle")
        p.parts.append("</g>")
    for y in (700,723):
        p.cells(xs,y,23)
        p.text(194.5,y+11.5,"/",12,anchor="middle")
    p.heading(756,"G. REVISIÓN ACTUAL DE ÓRGANOS Y SISTEMAS","MARCAR “X” CUANDO PRESENTE PATOLOGÍA Y DESCRIBA")
    bounds=[28,148,280,401,543,679]
    p.checks(bounds,774,17,["PIEL - ANEXOS","RESPIRATORIO","DIGESTIVO","MÚSCULO - ESQUELÉTICO","HEMO - LINFÁTICO"],6.8,10,["1","3","5","7","9"])
    p.checks(bounds,791,17,["ÓRGANOS DE LOS\nSENTIDOS","CARDIO - VASCULAR","GENITO - URINARIO","ENDOCRINO","NERVIOSO"],6.8,10,["2","4","6","8","10"])
    p.ruled(808,879,3)
    p.footer(887,"CONSULTA EXTERNA - ANAMNESIS (1)")
    return p.svg("Consulta externa - Anamnesis (1)")


def _page_two():
    p=FormPage()
    p.heading(33,"H. EXAMEN FÍSICO","MARCAR “X” CUANDO PRESENTE PATOLOGÍA Y DESCRIBA",20)
    p.cells([28,402,679],53,17,["REGIONAL","SISTÉMICO"],BLUE,9,True)
    bounds=[28,149,270,402,523,679]
    labels=[
        ["PIEL - FANERAS","BOCA","ABDOMEN","ÓRGANOS DE\nLOS SENTIDOS","URINARIO"],
        ["CABEZA","OROFARINGE","COLUMNA\nVERTEBRAL","RESPIRATORIO","MÚSCULO -\nESQUELÉTICO"],
        ["OJOS","CUELLO","INGLE-PERINÉ","CARDIO -\nVASCULAR","ENDÓCRINO"],
        ["OÍDOS","AXILAS - MAMAS","MIEMBROS\nSUPERIORES","DIGESTIVO","HEMO - LINFÁTICO"],
        ["NARIZ","TÓRAX","MIEMBROS\nINFERIORES","GENITAL","NEUROLÓGICO"],
    ]
    for i,row in enumerate(labels):
        p.checks(bounds,70+i*23,23,row,8.4,20,[f"{i+1}R",f"{i+6}R",f"{i+11}R",f"{i+1}S",f"{i+6}S"])
    p.ruled(185,339,5)
    p.cells([28,270,311,331,353,599,640,660,679],350,21,["","CIE","PRE","DEF","","CIE","PRE","DEF"],LILAC,8,True)
    p.text(30,360,"I. DIAGNÓSTICO",13,True)
    p.text(268,360,"PRE= PRESUNTIVO\nDEF= DEFINITIVO",6.5,anchor="end")
    xs=[28,38,270,311,331,353,363,599,640,660,679]
    for i in range(3):
        p.cells(xs,371+i*(68/3),68/3,[str(i+1)+".","","","","",str(i+4)+".","","","",""],[GREEN,"white","white","white","white",GREEN,"white","white","white","white"],7,True)
    p.heading(450,"J. PLAN DE TRATAMIENTO","DIAGNÓSTICO, TERAPÉUTICO Y EDUCACIONAL",21)
    p.ruled(471,780,10)
    p.heading(791,"K. DATOS DEL PROFESIONAL RESPONSABLE",h=21)
    xs=[28,108,169,360,532,679]
    p.cells(xs,812,21,["FECHA\n(aaaa-mm-dd)","HORA\n(hh:mm)","PRIMER NOMBRE","PRIMER APELLIDO","SEGUNDO APELLIDO"],GREEN,8,True)
    p.cells(xs,833,30)
    xs=[28,169,402,679]
    p.cells(xs,863,24,["NÚMERO DE DOCUMENTO DE\nIDENTIFICACIÓN","FIRMA","SELLO"],GREEN,8,True)
    p.cells(xs,887,50)
    p.footer(956,"CONSULTA EXTERNA - EXAMEN FÍSICO Y PRESCRIPCIONES (2)")
    return p.svg("Consulta externa - Examen físico y prescripciones (2)")


def formulario_002_html(print_now=False):
    auto = "true" if print_now else "false"
    return """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Formulario 002 MSP · Consulta externa</title>
<style>
*{box-sizing:border-box}html,body{margin:0;background:#edf2f6;color:#24374a;font-family:Arial,Helvetica,sans-serif}
.toolbar{max-width:210mm;margin:12px auto;padding:8px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.toolbar a,.toolbar button{font:700 14px Arial;background:#173b66;color:#fff;border:0;border-radius:8px;padding:10px 15px;text-decoration:none;cursor:pointer}
.toolbar small{font-size:12px}.page{width:210mm;max-width:100%;margin:0 auto 14px;background:#fff;box-shadow:0 4px 16px #172b4d22}
.page svg{display:block;width:100%;height:auto}
@page{size:A4 portrait;margin:0}
@media print{html,body{background:#fff;margin:0;padding:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}.toolbar{display:none!important}.page{width:210mm;height:296.5mm;max-width:none;margin:0;box-shadow:none;break-inside:avoid;page-break-inside:avoid}.page svg{width:100%;height:100%}.page+.page{break-before:page;page-break-before:always}}
</style></head><body><div class="toolbar"><button type="button" id="print-002">Imprimir</button>
<a href="/material">Volver a Material</a><small>Formulario 002 · reproducción digital del formato MSP 2021 · 2 páginas A4 · en blanco</small></div>
<main><section class="page">""" + _page_one() + """</section><section class="page">""" + _page_two() + """</section></main>
<script>
function printForm(){window.print();}
document.getElementById("print-002").addEventListener("click",printForm);
if(""" + auto + """)window.addEventListener("load",()=>setTimeout(printForm,300),{once:true});
</script></body></html>"""
