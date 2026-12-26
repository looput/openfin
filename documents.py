from functools import cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader


@cache
def image_reader():
    from rapidocr import RapidOCR
    return RapidOCR(params={'Global.log_level': 'warning', 'EngineConfig.onnxruntime.intra_op_num_threads': 2,
                            'EngineConfig.onnxruntime.inter_op_num_threads': 1})


def extract(name, raw, nested=False):
    ext = Path(name).suffix.lower()
    if ext in {'.png', '.jpg', '.jpeg', '.webp'}:
        from PIL import Image
        with Image.open(BytesIO(raw), formats=('JPEG', 'PNG', 'WEBP')) as image:
            if image.width * image.height > 20000000:
                raise ValueError('图片尺寸过大')
            result = image_reader()(image.convert('RGB'))
        text = '\n'.join(result.txts or ())
        return '图片文字识别（请核对原图）\n' + text if text else ''
    if ext in {'.txt', '.md', '.csv', '.json'}:
        try:
            return raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            return raw.decode('gb18030')
    if ext == '.pdf':
        reader = PdfReader(BytesIO(raw))
        return '\n'.join(p.extract_text() or '' for p in reader.pages[:40])
    if ext in {'.docx', '.xlsx', '.pptx', '.zip'}:
        with ZipFile(BytesIO(raw)) as archive:
            members = archive.infolist()
            if len(members) > 1200 or sum(f.file_size for f in members) > 25000000:
                raise ValueError('文件解压后过大')
            if ext == '.zip':
                if nested:
                    raise ValueError('不支持多层压缩包')
                return '\n'.join(f.filename + '\n' + extract(f.filename, archive.read(f), True) for f in members[:30]
                                 if Path(f.filename).suffix.lower() in {'.md', '.txt', '.csv', '.json'})
            if ext == '.xlsx':
                strings = []
                if 'xl/sharedStrings.xml' in archive.namelist():
                    strings = [''.join(n.itertext()) for n in fromstring(archive.read('xl/sharedStrings.xml'))]
                lines = []
                for f in members:
                    if f.filename.startswith('xl/worksheets/sheet') and f.filename.endswith('.xml'):
                        for row in fromstring(archive.read(f)).iterfind('.//{*}row'):
                            cells = []
                            for cell in row.findall('{*}c'):
                                value = cell.findtext('{*}v') or ''.join(cell.itertext())
                                cells.append(strings[int(value)] if cell.get('t') == 's' else value)
                            lines.append('\t'.join(cells))
                return '\n'.join(lines)
            return '\n'.join(''.join(p.itertext()) for f in members if f.filename == 'word/document.xml' or
                             f.filename.startswith('ppt/slides/slide') and f.filename.endswith('.xml')
                             for p in fromstring(archive.read(f)).iterfind('.//{*}p'))
    raise ValueError('不支持此文档格式')
