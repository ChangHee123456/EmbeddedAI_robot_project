"""Check native exports and build a compact overview."""
import hashlib
import json
import pathlib
import re
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'artifacts/ppt_tools'))
sys.path.insert(0, str(ROOT / '.pdf-tools/python'))
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from pptx import Presentation

OUT = ROOT / 'presentations/dofbot_vision_sorting'
deck = OUT / 'DOFBOT_presentation_10slides.pptx'
assert len(Presentation(deck).slides) == 10
with zipfile.ZipFile(deck) as archive:
    assert archive.testzip() is None
previews = sorted((OUT / 'previews_10slides').glob('*.PNG'),
                  key=lambda p: int(re.search(r'\d+', p.stem).group()))
assert len(previews) == 10
pdf = OUT / 'DOFBOT_presentation_10slides.pdf'
assert len(PdfReader(str(pdf)).pages) == 10
audit = json.loads((OUT / 'powerpoint_audit_10slides.json').read_text(encoding='utf-8-sig'))
assert audit['text_overflow'] == [], audit['text_overflow']
sheet = Image.new('RGB', (1600, 3 * 254), '#e6edf2')
draw = ImageDraw.Draw(sheet)
font = ImageFont.truetype('C:/Windows/Fonts/malgun.ttf', 15)
for index, path in enumerate(previews):
    im = Image.open(path).convert('RGB')
    assert im.size == (1600, 900)
    im.thumbnail((390, 220))
    x, y = (index % 4) * 400 + 5, (index // 4) * 254 + 25
    sheet.paste(im, (x, y))
    draw.text((x + 5, y - 21), f'{index+1:02}', fill='#23354a', font=font)
sheet.save(OUT / 'overview_10slides.jpg', quality=90)
validation_path = OUT / 'validation_10slides.json'
validation = json.loads(validation_path.read_text(encoding='utf-8'))
validation.update({'powerpoint_render': 'passed', 'native_pdf_pages': 10,
                   'native_png_pages': 10, 'powerpoint_text_overflow': [],
                   'sha256': hashlib.sha256(deck.read_bytes()).hexdigest()})
validation_path.write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding='utf-8')
memo = OUT / 'PPT_수정_메모.txt'
previous = memo.read_text(encoding='utf-8')
override = '''최신 수정: 발표본 10장으로 축소 (2026-11-23)
- 최신 파일: DOFBOT_presentation_10slides.pptx / 같은 이름의 PDF
- 핵심 검출 → 좌표·높이 보정 → 파지 목표 → IK → 파지·분류만 설명합니다.
- 학습 수치, 배포 명령, 세부 예외, 부록은 발표본에서 제외합니다.
- 상세 설명과 질문·답은 발표자_설명.txt / 공부노트_단계별.txt에 보관합니다.
- 구현 근거는 main 881ec17입니다. Hyeseong의 미검증 실험은 사용하지 않습니다.
- 초기 두 마커 사용과 당시 실행 PC 원본 미확보 사실을 구분하여 설명합니다.
- 사진 6종(P01/P04/P05/P07/P08/P09), 데모 영상 V01은 10장에 삽입할 자리입니다.
- 아래 과거 메모와 충돌하면 이 최신 수정 내용을 따릅니다.

----- 과거 메모 -----
'''
if not previous.startswith('최신 수정: 발표본 10장으로 축소'):
    memo.write_text(override + previous, encoding='utf-8')
print(json.dumps({'slides': 10, 'pdf_pages': 10, 'png_pages': 10,
                  'text_overflow': 0, 'deck_bytes': deck.stat().st_size,
                  'pdf_bytes': pdf.stat().st_size}, ensure_ascii=True))
