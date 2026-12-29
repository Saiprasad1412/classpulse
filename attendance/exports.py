"""Bounded report exports. No biometric fields or stored raw content."""
from io import BytesIO
import csv
import io

def escaped(v):
    return "'"+v if isinstance(v,str) and v[:1] in ("=","+","-","@","\t","\r","\n") else v

def csv_bytes(rows):
    out=io.StringIO()
    if rows:
        writer=csv.DictWriter(out,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k:escaped(v) for k,v in row.items()} for row in rows)
    return out.getvalue().encode("utf-8")

def excel_bytes(rows):
    from openpyxl import Workbook
    book=Workbook(write_only=True)
    sheet=book.create_sheet("Attendance")
    if rows:
        sheet.append(list(rows[0]))
        for row in rows:sheet.append([escaped(v) for v in row.values()])
    out=BytesIO();book.save(out);return out.getvalue()

def pdf_bytes(rows):
    import pymupdf
    import textwrap
    with pymupdf.open() as doc:
        def page():
            p=doc.new_page(width=595,height=842)
            p.draw_rect(pymupdf.Rect(0,0,595,9),fill=(.05,.50,.55),color=None)
            p.insert_text((40,40),"ClassPulse | Attendance report",fontsize=18,fontname="hebo",color=(.08,.15,.24))
            return p
        p=page();y=64
        for row in rows:
            line=f"Session {row['session_id']} | {row['title']} | {row['section']} | {row['student']} | {row['status'].title()} | {row['opened']}"
            line=line.encode("latin-1",errors="replace").decode("latin-1")
            for chunk in textwrap.wrap(line,82,break_long_words=True):
                if y>775:p=page();y=64
                p.insert_text((40,y),chunk,fontsize=10);y+=14
            y+=6
        for i,p in enumerate(doc):p.insert_text((40,810),f"Page {i+1} of {len(doc)}",fontsize=9)
        return doc.tobytes(deflate=True)
