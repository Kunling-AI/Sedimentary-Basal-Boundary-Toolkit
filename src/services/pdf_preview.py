"""PDF preview rendering; independent of HTTP requests and queue scheduling."""
from pathlib import Path
import secrets
import shutil
import subprocess
from PIL import Image
from pypdf import PdfReader
from .uploads import save_upload

def preview_pdf(payload,preview_root):
    page=payload.get('page',1)
    if isinstance(page,bool) or not isinstance(page,int) or page<1:raise ValueError('页码必须为正整数。')
    ident=secrets.token_hex(12);directory=Path(preview_root)/ident;directory.mkdir(parents=True)
    path=save_upload(directory,'pdf',payload.get('pdf'))
    return render_pdf(path,directory,page,str(payload['pdf'].get('name','paper.pdf')))


def render_pdf(path,directory,page=1,pdf_name='paper.pdf'):
    path=str(path);directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    ident=directory.name
    if isinstance(page,bool) or not isinstance(page,int) or page<1:raise ValueError('页码必须为正整数。')
    reader=PdfReader(path)
    if reader.is_encrypted:raise ValueError('请先解密论文 PDF。')
    count=len(reader.pages)
    if page>count:raise ValueError(f'论文只有 {count} 页，请检查页码。')
    target=reader.pages[page-1];box=target.cropbox;width=float(box.width);height=float(box.height)
    if not 0<width<10000 or not 0<height<10000:raise ValueError('论文页面尺寸异常。')
    dpi=min(300.,72.*(12000000/max(width*height,1))**.5)
    poppler=shutil.which('pdftoppm')
    bundled=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin/pdftoppm.exe'
    if not poppler and bundled.is_file():poppler=str(bundled)
    prefix=directory/'page'
    if not poppler:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(path) as document:
            pdf_page=document[page-1]
            bitmap=None
            try:
                bitmap=pdf_page.render(scale=dpi/72.)
                bitmap.to_pil().convert('RGB').save(prefix.with_suffix('.png'))
            finally:
                if bitmap is not None:bitmap.close()
                pdf_page.close()
        with Image.open(prefix.with_suffix('.png')) as image:size=image.size
        return {'preview_id':ident,'url':f'/previews/{ident}/page.png','width':size[0],'height':size[1],
                'page':page,'page_count':count,'render_dpi':dpi,'pdf_name':str(pdf_name)[:160]}

    command=[poppler,'-f',str(page),'-l',str(page),'-r',str(dpi),'-cropbox','-singlefile','-png',path,str(prefix)]
    result=subprocess.run(command,capture_output=True,timeout=90)
    if result.returncode or not prefix.with_suffix('.png').is_file():raise ValueError('论文页面预览失败，请检查 PDF 或先上传截图。')
    with Image.open(prefix.with_suffix('.png')) as image:size=image.size
    return {'preview_id':ident,'url':f'/previews/{ident}/page.png','width':size[0],'height':size[1],
            'page':page,'page_count':count,'render_dpi':dpi,'pdf_name':str(pdf_name)[:160]}
