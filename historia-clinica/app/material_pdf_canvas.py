"""Small deterministic PDF writer for blank clinic forms; standard library only."""
import struct
import zlib

mm = 72 / 25.4
A4 = (210 * mm, 297 * mm)

def HexColor(value):
    return tuple(int(value[i:i+2], 16)/255 for i in (1, 3, 5))

def num(v):
    return f"{v:.5f}".rstrip("0").rstrip(".") or "0"

def literal(s):
    raw = s.encode("cp1252", errors="replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").replace(b"\r", b"\\r").replace(b"\n", b"\\n") + b")"

# Standard Helvetica widths for alignment of short right/centered captions.
_NARROW = {c: 278 for c in " !'.,:;ijlI"}
_WIDE = {"m":833,"w":722,"M":833,"W":944,"f":278,"t":278,"r":333,"i":222,"l":222," ":278}
def text_width(text, size, bold):
    return sum(_WIDE.get(c, _NARROW.get(c, 667 if c.isupper() else 556)) for c in text) * size / 1000

class ImageReader:
    def __init__(self, file):
        raw = file.read()
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Logo PNG inválido")
        p = 8
        palette = b""
        data = []
        header = None
        while p + 12 <= len(raw):
            n = struct.unpack_from(">I", raw, p)[0]
            tag = raw[p+4:p+8]
            chunk = raw[p+8:p+8+n]
            p += n+12
            if tag == b"IHDR":
                header = struct.unpack(">IIBBBBB", chunk)
            elif tag == b"PLTE":
                palette = chunk
            elif tag == b"IDAT":
                data.append(chunk)
            elif tag == b"IEND":
                break
        if header is None:
            raise ValueError("Logo PNG sin encabezado")
        w,h,depth,kind,comp,filt,interlace = header
        if kind != 3 or depth != 8 or interlace or not palette or not data:
            raise ValueError("El logo debe ser PNG indexado de 8 bits")
        self.w,self.h,self.data,self.palette = w,h,b"".join(data),palette

class Canvas:
    def __init__(self, out, pagesize=A4, **kwargs):
        self.out = out
        self.size = pagesize
        self.ops = []
        self.font = "F1"
        self.font_size = 8
        self.title = ""
        self.author = ""
        self.image = None
        self.pages = 0
    def add(self, line):
        self.ops.append(line.encode("ascii") if isinstance(line,str) else line)
    def setTitle(self, value): self.title = value
    def setAuthor(self, value): self.author = value
    def setFont(self, name, size):
        self.font = "F2" if name.endswith("Bold") else "F1"
        self.font_size = size
    def setFillColor(self, rgb): self.add(" ".join(map(num,rgb)) + " rg")
    def setStrokeColor(self, rgb): self.add(" ".join(map(num,rgb)) + " RG")
    def setLineWidth(self, w): self.add(num(w)+" w")
    def saveState(self): self.add("q")
    def restoreState(self): self.add("Q")
    def setFillAlpha(self, alpha):
        if abs(alpha-.065)>1e-6:
            raise ValueError("Opacidad no admitida")
        self.add("/GS1 gs")
    def drawImage(self, image, x,y,w,h, **kwargs):
        self.image = image
        scale = min(w/image.w,h/image.h)
        nw,nh = image.w*scale,image.h*scale
        x,y = x+(w-nw)/2,y+(h-nh)/2
        self.add("q "+ " ".join(map(num,(nw,0,0,nh,x,y)))+" cm /Im1 Do Q")
    def drawString(self,x,y,value):
        self.add(f"BT /{self.font} {num(self.font_size)} Tf 1 0 0 1 {num(x)} {num(y)} Tm ".encode("ascii")+literal(value)+b" Tj ET")
    def drawRightString(self,x,y,value):
        self.drawString(x-text_width(value,self.font_size,self.font=="F2"),y,value)
    def drawCentredString(self,x,y,value):
        self.drawString(x-text_width(value,self.font_size,self.font=="F2")/2,y,value)
    def line(self,x,y,xx,yy):
        self.add(f"{num(x)} {num(y)} m {num(xx)} {num(yy)} l S")
    def rect(self,x,y,w,h,stroke=1,fill=0):
        mode = "B" if stroke and fill else "f" if fill else "S" if stroke else "n"
        self.add(" ".join(map(num,(x,y,w,h)))+" re "+mode)
    def showPage(self): self.pages+=1
    def save(self):
        if self.pages != 1:
            raise ValueError("Se esperaba exactamente una página")
        def stream(data, extras=b""):
            return b"<< /Length "+str(len(data)).encode()+b" "+extras+b" >>\nstream\n"+data+b"\nendstream"
        w,h=self.size
        resources=b"<< /Font << /F1 4 0 R /F2 5 0 R >> /ExtGState << /GS1 6 0 R >>"
        if self.image:
            resources+=b" /XObject << /Im1 9 0 R >>"
        resources+=b" >>"
        objects=[
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {num(w)} {num(h)}] ".encode()+b"/Resources "+resources+b" /Contents 7 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
            b"<< /Type /ExtGState /ca 0.065 /CA 1 >>",
            stream(zlib.compress(b"\n".join(self.ops)),b"/Filter /FlateDecode"),
            b"<< /Title "+literal(self.title)+b" /Author "+literal(self.author)+b" >>",
        ]
        if self.image:
            i=self.image
            extras=(f"/Type /XObject /Subtype /Image /Width {i.w} /Height {i.h} /BitsPerComponent 8 ".encode()
                + b"/ColorSpace [/Indexed /DeviceRGB "+str(len(i.palette)//3-1).encode()+b" <"+i.palette.hex().encode()+b">] "
                + f"/Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors 1 /BitsPerComponent 8 /Columns {i.w} >>".encode())
            objects.append(stream(i.data, extras))
        result=bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets=[0]
        for n,obj in enumerate(objects,1):
            offsets.append(len(result))
            result.extend(f"{n} 0 obj\n".encode()+obj+b"\nendobj\n")
        start=len(result)
        result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
        for offset in offsets[1:]:
            result.extend(f"{offset:010d} 00000 n \n".encode())
        result.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R /Info 8 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
        self.out.write(result)
