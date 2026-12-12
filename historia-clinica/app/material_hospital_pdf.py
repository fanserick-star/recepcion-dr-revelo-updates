"""Blank A4 clinic forms, vector text and rules; no logos or patient data."""
from io import BytesIO
from material_pdf_canvas import Canvas, A4, mm, HexColor, text_width, num

TITLES = {"hospitalizacion": "Hoja de hospitalización", "kardex": "Kárdex de enfermería"}
NAVY = HexColor("#10294f")
INK = HexColor("#10213c")
LINE = HexColor("#526c89")
LIGHT = HexColor("#bcd9ed")
TABLE = HexColor("#deebf6")
X, W = 8, 194

class Sheet:
    def __init__(self, title, subtitle):
        self.out = BytesIO()
        self.c = Canvas(self.out, pagesize=A4, pageCompression=1, invariant=1)
        self.c.setTitle(title)
        self.c.setAuthor("Consultorio Dr. Armando Revelo")
        self.y = 34
        self.text(X+4, 8, "DR. ARMANDO REVELO", 16, True)
        self.text(X+4, 14, "Cirujano urólogo | Centro de Urología", 11)
        self.rounded(X+W-43, 3.5, 42, 7, 2.6, None, True)
        self.text(X+W-22, 8.3, "REGISTRO CLÍNICO", 9.5, True, align="center")
        self.text(X+W-1, 15, subtitle, 10, align="right")
        self.rule(X, 18.4, X+W, 18.4, NAVY, .65)
        label = title.upper()
        size = 20
        span = text_width(label,size,True)/mm
        self.text(105, 28, label, size, True, align="center")
        self.rule(X,25.5,105-span/2-5,25.5,NAVY,.85)
        self.rule(105+span/2+5,25.5,X+W,25.5,NAVY,.85)
    def text(self,x,y,value,size=9,bold=False,color=INK,align="left"):
        self.c.setFont("Times-Bold" if bold else "Times-Roman",size)
        self.c.setFillColor(color)
        method={"left":self.c.drawString,"center":self.c.drawCentredString,"right":self.c.drawRightString}[align]
        method(x*mm,(297-y)*mm,value)
    def rule(self,x,y,xx,yy,color=LINE,weight=.45):
        self.c.setStrokeColor(color); self.c.setLineWidth(weight)
        self.c.line(x*mm,(297-y)*mm,xx*mm,(297-yy)*mm)
    def rect(self,x,y,w,h,fill=None):
        self.c.setStrokeColor(LINE); self.c.setLineWidth(.5)
        if fill is not None: self.c.setFillColor(fill)
        self.c.rect(x*mm,(297-y-h)*mm,w*mm,h*mm,stroke=1,fill=int(fill is not None))
    def rounded(self,x,y,w,h,r,fill=None,stroke=False):
        c=self.c; k=.55228475
        c.setStrokeColor(LINE); c.setLineWidth(.5)
        if fill is not None: c.setFillColor(fill)
        def pt(x,y): return f"{num(x*mm)} {num((297-y)*mm)}"
        commands=[pt(x+r,y)+" m",pt(x+w-r,y)+" l",
          pt(x+w-r+k*r,y)+" "+pt(x+w,y+r-k*r)+" "+pt(x+w,y+r)+" c",
          pt(x+w,y+h-r)+" l",pt(x+w,y+h-r+k*r)+" "+pt(x+w-r+k*r,y+h)+" "+pt(x+w-r,y+h)+" c",
          pt(x+r,y+h)+" l",pt(x+r-k*r,y+h)+" "+pt(x,y+h-r+k*r)+" "+pt(x,y+h-r)+" c",
          pt(x,y+r)+" l",pt(x,y+r-k*r)+" "+pt(x+r-k*r,y)+" "+pt(x+r,y)+" c",
          "h", "B" if fill is not None and stroke else "f" if fill is not None else "S"]
        c.add(" ".join(commands))
    def section(self,number,title):
        self.rounded(X,self.y,W,6,1.15,LIGHT)
        self.text(X+3,self.y+4.25,f"{number:02d}.  {title.upper()}",10.3,True,NAVY)
        self.y+=6.4
    def fields(self,items,height=7.8):
        total=sum(w for _,w in items); x=X
        for label,weight in items:
            w=W*weight/total
            self.rect(x,self.y,w,height)
            self.text(x+2.3,self.y+3.6,label+":",9.2,True)
            x+=w
        self.y+=height
    def grid(self,cols,rows,height=4.5,header=6.2):
        total=sum(w for _,w in cols); x=X
        for label,weight in cols:
            w=W*weight/total
            self.rect(x,self.y,w,header,TABLE)
            parts=label.split("|")
            for i,part in enumerate(parts):
                baseline=self.y+header/2+1.15+(i-(len(parts)-1)/2)*3.3
                size=min(9, (w-2)*mm*9/max(text_width(part,9,True),1))
                self.text(x+w/2,baseline,part,size,True,align="center")
            for i in range(rows): self.rect(x,self.y+header+i*height,w,height)
            x+=w
        self.y+=header+rows*height
    def lines(self,n,height=4.7):
        h=n*height+2
        self.rect(X,self.y,W,h)
        for i in range(n):
            y=self.y+(i+1)*height
            self.rule(X+3,y,X+W-3,y)
        self.y+=h
    def gap(self): self.y+=2.5
    def finish(self,labels):
        if self.y>272: raise ValueError("El contenido excede la zona de firmas A4")
        for x,label in zip((17,113),labels):
            self.rule(x,282,x+80,282,NAVY,.7)
            self.text(x+40,286,label,10,True,align="center")
        self.c.showPage(); self.c.save()
        return self.out.getvalue()

def hospital_pdf(kind, logo=None):
    # logo is accepted for compatibility but deliberately never rendered.
    if kind not in TITLES: raise ValueError("Formato no permitido")
    subtitle = "Hoja diaria de hospitalización" if kind=="hospitalizacion" else "Hoja de uso asistencial"
    s=Sheet(TITLES[kind],subtitle)
    s.section(1,"Identificación del registro")
    s.fields([("Fecha",1),("N.º historia clínica",1.05),("Habitación / cama",1)])
    s.gap(); s.section(2,"Datos del paciente")
    s.fields([("Apellidos y nombres",59),("Cédula",25),("Edad",16)])
    if kind=="hospitalizacion":
        s.fields([("Diagnóstico de ingreso",1)])
        s.gap(); s.section(3,"Evolución clínica del día"); s.lines(4,4.1)
        s.gap(); s.section(4,"Signos vitales")
        s.grid([("Hora",11),("T° (°C)",11),("PA (mmHg)",12),("FC (lpm)",12),("FR (rpm)",12),("SpO2 (%)",12),("Observaciones",30)],4,4.35)
        s.gap(); s.section(5,"Balance hídrico")
        s.fields([("Ingresos (mL)",23),("Egresos (mL)",23),("Balance (mL)",23),("Observaciones",31)],9.5)
        s.gap(); s.section(6,"Tratamiento / indicaciones médicas"); s.lines(4,3.9)
        s.gap(); s.section(7,"Procedimientos y cuidados de enfermería")
        s.grid([("Procedimiento / cuidado",38),("Hora",11),("Responsable",22),("Observaciones",29)],4,4.1)
        s.gap(); s.section(8,"Medicación administrada")
        s.grid([("Medicamento / solución",28),("Dosis",10),("Vía",9),("Hora",9),("Responsable",16),("Observaciones",28)],4,4.1)
        s.gap(); s.section(9,"Novedades / eventos relevantes"); s.lines(4,4.1)
    else:
        s.fields([("Diagnóstico",1),("Alergias",1)])
        s.gap(); s.section(3,"Resumen de indicaciones")
        s.fields([("Dieta",31),("Actividad",35),("Vía venosa",34)])
        s.fields([("Oxígeno",28),("Sonda vesical",32),("Cuidados especiales",40)])
        s.gap(); s.section(4,"Medicamentos y administración")
        s.grid([("Medicamento / solución",25),("Dosis",10.5),("Vía",8.3),("Frecuencia",12.2),("Hora|prog.",8.4),("Hora|real",8.3),("Firma /|iniciales",11.3),("Observaciones",16)],11,5.0,8.8)
        s.gap(); s.section(5,"Procedimientos y cuidados de enfermería")
        s.grid([("Procedimiento / cuidado",36),("Hora",13),("Responsable",23),("Observaciones",28)],4,4.9)
        s.gap(); s.section(6,"Novedades / incidentes"); s.lines(4,4.2)
        s.gap(); s.section(7,"Control y seguimiento")
        s.fields([("Diuresis (mL)",23),("Evacuaciones",22),("Dolor (0-10)",20),("Respuesta al tratamiento",35)],12)
    return s.finish(("Firma de enfermería / responsable","Firma del médico tratante"))
