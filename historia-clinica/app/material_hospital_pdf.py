"""Local, blank, one-page A4 forms. No clinical data or cloud calls."""
from io import BytesIO
from base64 import b64decode
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader

TITLES = {"hospitalizacion": "Hoja diaria de hospitalización", "kardex": "Kárdex de enfermería"}
NAVY = HexColor('#173b50')
INK = HexColor('#263842')
LINE = HexColor('#8295a0')
LIGHT = HexColor('#edf3f5')
X, W = 10, 190

class Sheet:
    def __init__(self, title, logo):
        self.out = BytesIO()
        self.c = canvas.Canvas(self.out, pagesize=A4, pageCompression=1, invariant=1)
        self.c.setTitle(title)
        self.c.setAuthor('Consultorio Dr. Armando Revelo')
        self.y = 35
        c = self.c
        if logo:
            image = ImageReader(BytesIO(logo))
            c.saveState()
            c.setFillAlpha(.065)
            c.drawImage(image, 83*mm, (297-151-44)*mm, 44*mm, 44*mm, preserveAspectRatio=True, mask='auto')
            c.restoreState()
            c.drawImage(image, X*mm, (297-12-16)*mm, 16*mm, 16*mm, preserveAspectRatio=True, mask='auto')
        self.text(29, 15.5, 'DR. ARMANDO REVELO', 10, True, NAVY)
        self.text(29, 21, 'Cirujano urólogo  |  Centro de Urología', 8, False, INK)
        self.text(200, 15.5, 'REGISTRO CLÍNICO', 8, True, NAVY, True)
        self.text(200, 21, 'Hoja de uso asistencial', 7.5, False, INK, True)
        self.text(X, 30.5, title.upper(), 16, True, NAVY)
        self.rule(X, 33, X+W, 33, NAVY, .8)
    def text(self, x, y, value, size=7.5, bold=False, color=INK, right=False):
        self.c.setFont('Helvetica-Bold' if bold else 'Helvetica', size)
        self.c.setFillColor(color)
        draw = self.c.drawRightString if right else self.c.drawString
        draw(x*mm, (297-y)*mm, value)
    def rule(self, x, y, xx, yy, color=LINE, weight=.42):
        self.c.setStrokeColor(color); self.c.setLineWidth(weight)
        self.c.line(x*mm,(297-y)*mm,xx*mm,(297-yy)*mm)
    def rect(self,x,y,w,h,fill=None):
        self.c.setStrokeColor(LINE); self.c.setLineWidth(.42)
        if fill: self.c.setFillColor(fill)
        self.c.rect(x*mm,(297-y-h)*mm,w*mm,h*mm,stroke=1,fill=int(fill is not None))
    def section(self, number, title):
        self.rect(X,self.y,W,5,LIGHT)
        self.text(X+2,self.y+3.5,f'{number:02d}  {title.upper()}',8,True,NAVY)
        self.y+=5
    def fields(self, items, height=8):
        total=sum(w for _,w in items); x=X
        for label, weight in items:
            w=W*weight/total
            self.rect(x,self.y,w,height)
            self.text(x+1.5,self.y+3.05,label,7,True)
            x+=w
        self.y+=height
    def grid(self, cols, rows, height=5, header=6):
        total=sum(w for _,w in cols); x=X
        for label, weight in cols:
            w=W*weight/total
            self.rect(x,self.y,w,header,LIGHT)
            parts=label.split('|')
            for i, part in enumerate(parts):
                self.text(x+1,self.y+2.8+i*2.5,part,6.8,True)
            for i in range(rows): self.rect(x,self.y+header+i*height,w,height)
            x+=w
        self.y+=header+rows*height
    def lines(self, n, height=5):
        for _ in range(n):
            self.rect(X,self.y,W,height); self.y+=height
    def gap(self): self.y+=2
    def finish(self, labels):
        if self.y>264: raise ValueError('El contenido excede la zona de firmas A4')
        for x,label in zip((15,110),labels):
            self.rule(x,279,x+80,279,NAVY,.65)
            self.c.setFont('Helvetica-Bold',8); self.c.setFillColor(INK)
            self.c.drawCentredString((x+40)*mm,(297-283)*mm,label)
        self.c.showPage(); self.c.save()
        return self.out.getvalue()

def hospital_pdf(kind, logo=None):
    if kind not in TITLES: raise ValueError('Formato no permitido')
    if logo is None:
        from documentos_clinicos import _OFFICIAL_DOCTOR_LOGO_B64
        logo=b64decode(_OFFICIAL_DOCTOR_LOGO_B64)
    s=Sheet(TITLES[kind],logo)
    s.section(1,'Identificación del registro'); s.fields([('Fecha',1),('N.º historia clínica',1),('Habitación / cama',1)]); s.gap()
    s.section(2,'Datos del paciente')
    if kind=='hospitalizacion':
        s.fields([('Apellidos y nombres',2),('Cédula',1)])
        s.fields([('Edad',.6),('Sexo',.6),('Fecha y hora de ingreso',1.8)])
        s.fields([('Diagnóstico de ingreso',1.6),('Alergias',1.4)])
        s.fields([('Procedimiento / cirugía',1)]); s.gap()
        s.section(3,'Control de signos vitales')
        s.grid([('Hora',13),('PA (mmHg)',17),('FC (lpm)',12),('FR (rpm)',12),('Temp. (°C)',13),('SpO2 (%)',12),('Dolor 0-10',12),('Iniciales',9)],5); s.gap()
        s.section(4,'Evolución médica / examen clínico'); s.lines(4); s.gap()
        s.section(5,'Indicaciones médicas / plan terapéutico'); s.lines(3); s.gap()
        s.section(6,'Tratamiento / medicación indicada'); s.grid([('Medicamento / indicación',42),('Dosis',18),('Vía',15),('Frecuencia / horario',25)],4); s.gap()
        s.section(7,'Observaciones de enfermería'); s.lines(3); s.gap()
        s.section(8,'Balance hídrico'); s.fields([('Ingresos (mL)',1),('Diuresis (mL)',1),('Otros egresos (mL)',1),('Balance (mL)',1)],9); s.gap()
        s.section(9,'Estado al final del día'); s.rect(X,s.y,W,7)
        for x,label in [(13,'Estable'),(48,'Observación'),(89,'Alta'),(119,'Traslado')]:
            s.rect(x,s.y+2,3,3); s.text(x+5,s.y+4.6,label,8)
        s.text(153,s.y+4.6,'Hora: __________',8); s.y+=7
        return s.finish(('Firma y sello del médico','Firma de enfermería / responsable'))
    s.fields([('Apellidos y nombres',2.2),('Cédula',1),('Edad',.5)])
    s.fields([('Diagnóstico',1.5),('Alergias',1.5)]); s.gap()
    s.section(3,'Resumen de indicaciones')
    s.fields([('Dieta',1),('Actividad',1),('Vía venosa',1)])
    s.fields([('Oxígeno',1),('Sonda vesical',1),('Cuidados especiales',1.5)]); s.gap()
    s.section(4,'Medicamentos y administración')
    s.grid([('Medicamento / solución',24),('Dosis',11),('Vía',8),('Frecuencia',11),('Hora|prog.',10),('Hora|real',10),('Firma /|iniciales',12),('Observaciones',14)],10,5.6,7)
    s.text(X+1,s.y+3.1,'Una fila por administración. Registrar hora real, iniciales y motivo si se omite o difiere una dosis.',7); s.y+=4; s.gap()
    s.section(5,'Procedimientos y cuidados de enfermería'); s.grid([('Procedimiento / cuidado',36),('Hora',13),('Responsable',22),('Observaciones',29)],4,6,6); s.gap()
    s.section(6,'Novedades / incidentes'); s.lines(4); s.gap()
    s.section(7,'Control y seguimiento'); s.fields([('Diuresis (mL)',1),('Evacuaciones',1),('Dolor (0-10)',1),('Respuesta al tratamiento',2)],12)
    return s.finish(('Firma de enfermería / responsable','Firma del médico tratante'))
