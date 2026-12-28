"""File writers for already authorized report snapshots."""
import csv
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import re
from threading import Lock
from zipfile import ZipFile

from modules import estimation as e, reports
from modules.password_manager import Denied
from ui.theme import GREEN,NAVY,SUCCESS,BG,WHITE,AMBER,RED,INK,SLATE,LINE

WRITE_LOCK=Lock()


def printable(x):
    if x is None:
        return "N/A"
    if isinstance(x,(float,Decimal)):
        return e.fmt(x,"")
    return str(x)


def show(header,x):
    if x is None:
        return "N/A"
    if "INR" in header:
        return e.money(int(x*100))
    return printable(x)+("%" if header.endswith("%") else "")


def safe(x):
    value=printable(x)
    if isinstance(x,str) and (value.startswith(("\t","\r","\n")) or
            value.lstrip(" \t\r\n\ufeff").startswith(("=","+","-","@","＝","＋","－","＠"))):
        return "'"+value
    return value


def csv_files(path,s):
    path.mkdir()
    tables={"Report details":(("Field","Value"),reports.metadata(s)),**s["tables"]}
    for name,(headers,rows) in tables.items():
        target=path/(name.replace(" ","_")+".csv")
        with target.open("w",encoding="utf-8-sig",newline="") as stream:
            writer=csv.writer(stream,quoting=csv.QUOTE_ALL)
            writer.writerow(headers)
            writer.writerows([safe(x) for x in row] for row in rows)
        with target.open(encoding="utf-8-sig",newline="") as stream:
            reader=csv.reader(stream)
            if next(reader)!=list(headers):
                raise ValueError("CSV header mismatch")
            for row in rows:
                if next(reader)!=[safe(x) for x in row]:
                    raise ValueError("CSV value mismatch")
            if next(reader,None):
                raise ValueError("Unexpected CSV row")


def graphs(s):
    if not s["charts"] or not s["data"]["records"]:
        return
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from ui.chart_components import model,plot
    for title in s["charts"]:
        fig=Figure(figsize=(9.5,3.7),dpi=155,facecolor=WHITE)
        canvas=FigureCanvasAgg(fig)
        try:
            plot(fig,model(s["data"],title))
            buf=BytesIO()
            canvas.print_png(buf)
            buf.seek(0)
            yield title,buf
        finally:
            fig.clear()


def excel(path,s):
    from openpyxl import Workbook,load_workbook
    from openpyxl.styles import Alignment,Font,PatternFill
    from openpyxl.utils import get_column_letter as col
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.drawing.image import Image
    from openpyxl.worksheet.properties import PageSetupProperties
    book=Workbook()
    book.remove(book.active)
    def fill(color):
        return PatternFill("solid",fgColor="FF"+color[1:])
    def literal(cell,value):
        cell.value=value
        if isinstance(value,str):
            cell.data_type="s"
    for name,(headers,rows) in s["tables"].items():
        ws=book.create_sheet(name)
        ws.sheet_view.showGridLines=False
        end=col(len(headers))
        ws.sheet_properties.pageSetUpPr=PageSetupProperties(fitToPage=True)
        ws.page_setup.orientation="landscape" if len(headers)>6 else "portrait"
        ws.page_setup.paperSize=ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth=1
        ws.page_setup.fitToHeight=0
        ws.oddFooter.center.text="Hostel Mess    |    &P of &N"
        ws.freeze_panes="A6"
        ws.print_title_rows="1:5"
        meta=dict(reports.metadata(s))
        for i,line in enumerate((meta["Source"]+"   /   "+s["title"],name+"   ·   "+s["period"],
                                 meta["Filters"]+"   ·   "+s["stamp"],meta["Coverage"]),1):
            ws.merge_cells(f"A{i}:{end}{i}")
            c=ws.cell(i,1,line)
            c.font=Font(name="Calibri",size=15 if i==1 else 11,bold=i<=2,color=(GREEN if i==1 else NAVY)[1:])
            ws.row_dimensions[i].height=26 if i==1 else 21
        widths=[]
        for j,h in enumerate(headers,1):
            width=100 if len(headers)==1 else 45 if h in ("Reason","Food items","Model") else 31 if h=="Period" else 20 if "INR" in h or h=="Estimate" else 16
            widths.append(width)
            ws.column_dimensions[col(j)].width=width
            c=ws.cell(5,j,h)
            c.fill=fill(NAVY)
            c.font=Font(color=WHITE[1:],bold=True)
            c.alignment=Alignment(vertical="center",wrap_text=True)
            if h=="Severity" and rows:
                for level,color in (("Low",SUCCESS),("Moderate",AMBER),("High",RED),("Unrecorded",SLATE)):
                    ws.conditional_formatting.add(f"{col(j)}6:{col(j)}{len(rows)+5}",
                        CellIsRule(operator="equal",formula=['"'+level+'"'],fill=fill(color),
                                   font=Font(color=(INK if level=="Moderate" else WHITE)[1:])))
        ws.row_dimensions[5].height=28
        for i,row in enumerate(rows,6):
            lines=1
            for j,(h,x) in enumerate(zip(headers,row),1):
                c=ws.cell(i,j)
                literal(c,"N/A" if x is None else x)
                if isinstance(x,date):
                    c.number_format="yyyy-mm-dd"
                elif isinstance(x,(Decimal,int,float)):
                    if h.endswith("%"):
                        c.value=x/100
                        c.number_format="0.000%"
                    elif "INR" in h:
                        c.number_format='[$₹-en-IN] #,##0.00'
                    elif isinstance(x,(Decimal,float)):
                        c.number_format="0.000"
                c.fill=fill(BG if i%2==0 else WHITE)
                c.font=Font(name="Nirmala UI",size=10,color=INK[1:])
                c.alignment=Alignment(wrap_text=True,vertical="center",
                    horizontal="right" if isinstance(x,(Decimal,int,float)) else "left")
                lines=max(lines,sum(1+len(part)//max(1,int(widths[j-1]*.8)) for part in str(x).split("\n")))
            ws.row_dimensions[i].height=min(408,20*lines+5)
        ws.auto_filter.ref=f"A5:{end}{max(5,ws.max_row)}"
    sheets=None
    for index,(title,buf) in enumerate(graphs(s)):
        if sheets is None:
            sheets=book.create_sheet("Charts")
            sheets.sheet_view.showGridLines=False
            sheets["A1"]=meta["Source"]+"   ·   "+s["period"]+"   ·   "+meta["Filters"]
            sheets.sheet_properties.pageSetUpPr=PageSetupProperties(fitToPage=True)
            sheets.page_setup.fitToWidth=1
            sheets.page_setup.fitToHeight=1
        row=3+index*20
        sheets.cell(row,1,title).font=Font(bold=True,color=NAVY[1:])
        image=Image(buf)
        image.width,image.height=820,320
        sheets.add_image(image,f"A{row+1}")
        sheets.print_area=f"A1:M{row+18}"
    book.save(path)
    with ZipFile(path) as z:
        if z.testzip():
            raise ValueError("Damaged workbook")
    check=load_workbook(path,read_only=True)
    try:
        for key,(_,rows) in s["tables"].items():
            if check[key].max_row!=len(rows)+5:
                raise ValueError("Incomplete worksheet")
    finally:
        check.close()


def pdf(path,s):
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics as fonts
    from reportlab.pdfbase.ttfonts import TTFont,shapeStr
    from pypdf import PdfReader
    from functools import lru_cache
    face=Path("C:/Windows/Fonts/Nirmala.ttc")
    if not face.is_file():
        raise Denied("Install Nirmala UI with Tamil support before creating a PDF.")
    for i,key in enumerate(("Mess","MessBold")):
        if key not in fonts.getRegisteredFontNames():
            fonts.registerFont(TTFont(key,str(face),subfontIndex=i))
    W,H=landscape(A4) if s["title"]!=reports.TYPES[3] else A4
    margin=33
    width=W-2*margin
    doc=Canvas(str(path),pagesize=(W,H),pageCompression=1)
    doc.setTitle(s["title"])
    doc.setAuthor("Hostel Mess")
    meta=dict(reports.metadata(s))
    page=0
    @lru_cache(4096)
    def measure(t,size,bold):
        key="MessBold" if bold else "Mess"
        if any(ord(c) not in fonts.getFont(key).face.charToGlyph for c in t):
            raise Denied("Unsupported character in report. Use a compatible font or Excel.")
        v=shapeStr(t,key,size) if re.search("[\u0b80-\u0bff]",t) else t
        return v,fonts.stringWidth(v,key,size)
    def label(x,y,t,size=9,color=INK,bold=False,right=False):
        v,length=measure(t,size,bold)
        doc.setFillColor(HexColor(color))
        doc.setFont("MessBold" if bold else "Mess",size)
        doc.drawString(x-length if right else x,y,v)
    def rect(x,y,w,h,color):
        doc.setFillColor(HexColor(color))
        doc.rect(x,y,w,h,fill=1,stroke=0)
    def new_page():
        nonlocal page
        if page:
            doc.showPage()
        page+=1
        rect(0,H-7,W,7,GREEN)
        label(margin,H-27,"HOSTEL MESS   /   "+("DEMO DATA" if s["demo"] else "OPERATIONS"),9,GREEN,True)
        label(W-margin,H-27,s["stamp"],9,SLATE,right=True)
        label(margin,H-52,s["title"],18,NAVY,True)
        label(margin,H-71,s["period"]+"    |    "+meta["Filters"],10,SLATE)
        rect(margin,35,width,1,LINE)
        label(margin,20,meta["Coverage"],9,SLATE)
        label(W-margin,20,f"Page {page}",9,NAVY,True,True)
        return H-89
    def wrap(t,w,size,bold):
        lines=[]
        for part in t.replace("\t","    ").splitlines() or [""]:
            line=""
            for word in part.split():
                trial=(line+" "+word).strip()
                if measure(trial,size,bold)[1]<=w:
                    line=trial
                    continue
                if line:
                    lines.append(line)
                line=""
                for char in word:
                    if measure(line+char,size,bold)[1]>w:
                        lines.append(line)
                        line=""
                    line+=char
            lines.append(line)
        return lines
    y=new_page()
    t=s["data"]["total"]
    label(margin,y-10,"Executive summary",13,GREEN,True)
    y-=22
    tiles=[("Prepared",show("kg",t["food"])+" kg"),("Measured waste",show("kg",t["waste"])+" kg"),
           ("Waste rate",show("%",t["percent"])),("Estimated loss",show("INR",reports.rupees(t["loss"])))]
    for i,(title,val) in enumerate(tiles):
        x=margin+i*width/4
        rect(x,y-50,width/4-4,50,BG)
        label(x+8,y-17,title,9,SLATE,True)
        size=14
        while size>7 and measure(val,size,True)[1]>width/4-17:
            size-=1
        label(x+8,y-38,val,size,NAVY,True)
    y-=68
    label(margin,y,f"{t['services']} services    ·    {meta['Coverage']}    ·    Finalized attendance {show('%',t['attendance'])}",10,NAVY)
    y-=14
    for name,(headers,rows) in s["tables"].items():
        if name=="Summary":
            continue
        weights=[3.6 if h in ("Food items","Reason") else 2.4 if h=="Model" else 2.25 if h=="Period" and name=="Wastage reasons" else
                 1.5 if h in ("Period","Estimate","Meal","Date","Severity","Phase") or "INR" in h else 1.1 for h in headers]
        widths=[width*v/sum(weights) for v in weights]
        def prepare(row,bold=False):
            return [wrap(str(x) if bold else show(h,x),w-12,9,bold) for h,w,x in zip(headers,widths,row)]
        def draw(y,cells,raw,fill,bold=False):
            height=12*max(map(len,cells))+10
            rect(margin,y-height,width,height,fill)
            x=margin
            for w,lines,v in zip(widths,cells,raw):
                right=isinstance(v,(int,float,Decimal))
                for j,line in enumerate(lines):
                    label(x+w-6 if right else x+6,y-14-j*12,line,9,WHITE if bold else INK,bold,right)
                x+=w
            return y-height
        def header(y):
            label(margin,y-18,name,12,GREEN,True)
            return draw(y-26,prepare(headers,True),headers,NAVY,True)
        if y<155:
            y=new_page()
        y=header(y)
        if not rows:
            label(margin+6,y-17,"No matching records",9,SLATE)
            y-=26
        for i,row in enumerate(rows):
            cells=prepare(row)
            while any(cells):
                space=int((y-55)//12)
                if space<1 or max(map(len,cells))>space and y<H-165:
                    y=header(new_page())
                    space=int((y-55)//12)
                y=draw(y,[c[:space] for c in cells],row,BG if i%2==0 else WHITE)
                cells=[c[space:] for c in cells]
        y-=7
    for title,buf in graphs(s):
        image_width=min(width,530)
        height=image_width*3.7/9.5
        if y<height+78:
            y=new_page()
        label(margin,y-15,title,12,GREEN,True)
        doc.drawImage(ImageReader(buf),margin,y-height-23,width=image_width,height=height)
        y-=height+27
    doc.save()
    with path.open("rb") as stream:
        if len(PdfReader(stream,strict=True).pages)!=page:
            raise ValueError("PDF page count mismatch")


def write(path,s,fmt):
    with WRITE_LOCK:
        {"PDF":pdf,"Excel":excel,"CSV":csv_files}[fmt](path,s)

