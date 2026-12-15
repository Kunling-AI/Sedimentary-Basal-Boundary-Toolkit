"""Local PDF-only workflow; the output is an auditable candidate set."""
from pathlib import Path
import argparse,json,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from services.pdf_document import run

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path,help='New task directory; results are written in results/')
    parser.add_argument('--page-start',type=int,default=1,help='First PDF page to search (one-based)')
    parser.add_argument('--page-end',type=int,help='Last PDF page to search; at most 250 pages per invocation')
    args=parser.parse_args();pdf=args.pdf.resolve();directory=args.out.resolve()
    if not pdf.is_file() or pdf.suffix.lower()!='.pdf':parser.error('请选择有效PDF。')
    if directory.exists() and any(directory.iterdir()):parser.error('请选择新的空输出文件夹，避免覆盖旧结果。')
    directory.mkdir(parents=True,exist_ok=True)
    result=run(pdf,directory,pdf.stem,lambda message:print(message.get('detail','') if isinstance(message,dict) else message,flush=True),
               discovery_options={'page_start':args.page_start,'page_end':args.page_end})
    print(json.dumps({'out':str(directory/'results'),'success_count':result['success_count'],'section_count':result['section_count']},ensure_ascii=False))
    raise SystemExit(0 if result['success_count'] else 1)
