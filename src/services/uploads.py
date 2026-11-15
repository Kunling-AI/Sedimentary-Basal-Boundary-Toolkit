"""Single-file input decoding; bulk files use the bounded chunk uploader."""
import base64
from pathlib import Path

def save_upload(directory,key,item):
    if not isinstance(item,dict) or not isinstance(item.get('data'),str):
        raise ValueError('请选择有效文件：'+key)
    suffix=Path(item.get('name','')).suffix.lower()
    allowed={'pdf':{'.pdf'},'image':{'.png','.jpg','.jpeg','.tif','.tiff','.bmp'},
             'mask':{'.png','.jpg','.jpeg','.tif','.tiff','.bmp'},'candidates':{'.json'}}
    allowed['sediment']={'.png','.tif','.tiff','.bmp'}
    if suffix not in allowed[key]: raise ValueError('文件类型不正确：'+key)
    content=base64.b64decode(item['data'],validate=True)
    if not content: raise ValueError('文件为空：'+key)
    path=directory/(key+suffix); path.write_bytes(content)
    return str(path)
