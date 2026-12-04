"""Optional PDF renderer and coordinate adapters used by PDF evidence extraction."""
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory


PNG = b"\x89PNG\r\n\x1a\n"


def transform(box, matrix):
    a,b,c,d,e,f=matrix
    x0,y0,x1,y1=box
    points=[(x*a+y*c+e,x*b+y*d+f) for x in (x0,x1) for y in (y0,y1)]
    xs,ys=zip(*points)
    return [min(xs),min(ys),max(xs),max(ys)]


def rotation_pair(rotation, display_width, display_height):
    if rotation == 90:
        return ([0,1,-1,0,display_width,0],[0,-1,1,0,0,display_width])
    if rotation == 180:
        return ([-1,0,0,-1,display_width,display_height],[-1,0,0,-1,display_width,display_height])
    if rotation == 270:
        return ([0,-1,1,0,0,display_height],[0,1,-1,0,display_height,0])
    return ([1,0,0,1,0,0],[1,0,0,1,0,0])


def png_size(path):
    with path.open("rb") as stream:
        header=stream.read(24)
    if len(header)!=24 or header[:8]!=PNG or header[12:16]!=b"IHDR":
        raise ValueError("Renderer did not create a valid PNG header")
    return struct.unpack(">II",header[16:24])


def render_page(path, number, directory, backend=None, fitz_page=None):
    directory.mkdir(parents=True,exist_ok=True)
    image=directory/f"page-{number:03d}.png"
    with TemporaryDirectory(prefix="pdf-render-",dir=directory) as scratch:
        temporary=Path(scratch)/image.name
        actual=rasterize(path,number,temporary,backend,fitz_page)
        png_size(temporary)
        temporary.replace(image)
    return image,actual


def rasterize(path, number, image, backend, fitz_page):
    if backend is None and fitz_page is not None:
        fitz_page.get_pixmap(dpi=144,alpha=False).save(image)
        return "pymupdf"
    missing=[]
    for runner in [backend] if backend else ["pypdfium2","pymupdf","pdftoppm"]:
        try:
            if runner=="pypdfium2":
                import pypdfium2
                with pypdfium2.PdfDocument(path) as document:
                    page=document[number-1]
                    try:
                        bitmap=page.render(scale=2)
                        try:
                            picture=bitmap.to_pil()
                            try:
                                picture.save(image)
                            finally:
                                picture.close()
                        finally:
                            bitmap.close()
                    finally:
                        page.close()
            elif runner=="pymupdf":
                import pymupdf
                with pymupdf.open(path) as document:
                    document[number-1].get_pixmap(dpi=144,alpha=False).save(image)
            elif runner=="pdftoppm":
                exe=shutil.which("pdftoppm")
                if not exe:
                    raise ImportError("Poppler rasterizer is absent")
                subprocess.run([exe,"-f",str(number),"-l",str(number),"-r","144","-cropbox",
                                "-png","-singlefile",str(path),str(image.with_suffix(""))],
                               check=True,timeout=40,capture_output=True)
            else:
                raise ValueError("unknown PDF renderer: "+str(runner))
        except ImportError as error:
            missing.append(str(error))
            continue
        return runner
    raise ValueError("No PDF renderer available: "+"; ".join(missing))


def plumber_page(page, number, characters):
    # pdfplumber positions use the displayed page and a top-left origin.
    media=page.bbox
    crop=page.cropbox or media
    crop=(max(media[0],crop[0]),max(media[1],crop[1]),
          min(media[2],crop[2]),min(media[3],crop[3]))
    if crop[2]<=crop[0] or crop[3]<=crop[1]:
        raise ValueError(f"Page {number} has an invalid CropBox")
    visible=page if tuple(crop)==tuple(media) else page.crop(crop)
    width,height=crop[2]-crop[0],crop[3]-crop[1]
    turn=page.rotation%360
    forward,inverse=rotation_pair(turn,width,height)

    def display(box):
        return [box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]]

    def box(obj):
        return display((obj["x0"],obj["top"],obj["x1"],obj["bottom"]))

    native_size=[height,width] if turn in {90,270} else [width,height]
    data={"page":number,"rotation":turn,"display_size":[width,height],"native_size":native_size,
          "cropbox":list(crop),"native_to_display":forward,"display_to_native":inverse,"geometry":True}
    words=[{"text":word["text"],"bbox":transform(box(word),inverse),"display_bbox":box(word)}
           for word in visible.extract_words() if word["text"].strip()]
    images=[transform(box(img),inverse) for img in visible.images]
    if characters:
        data["characters"]=[{"text":ch["text"],"font":ch.get("fontname"),"size":ch.get("size"),
                             "bbox":transform(box(ch),inverse),"display_bbox":box(ch)} for ch in visible.chars]
    tables=[]
    for region in visible.find_tables():
        rows=region.extract()
        tables.append({"page":number,"bbox":transform(display(region.bbox),inverse),
                       "display_bbox":display(region.bbox),"rows":rows,"header":rows[0] if rows else [],
                       "cells":[transform(display(cell),inverse) for cell in region.cells]})
    return data,words,images,tables
