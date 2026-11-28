"""Editable Korean deck: main implementation, novice explanations, media requests.

Only pinned main source files are read as implementation evidence. The initial
two-marker setup is attributed to the user's account, not a recovered script.
No camera, model, SSH connection, or arm hardware is opened by this builder.
"""
from pathlib import Path
import hashlib
import json
import math
import re
import shutil
import zipfile

import sys, pathlib, json, math, re, zipfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'artifacts/ppt_tools'))
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from PIL import Image, ImageDraw, ImageFont

OUT = ROOT / 'presentations/dofbot_vision_sorting'
OUT.mkdir(parents=True, exist_ok=True)
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
BG='F4F6F9'; NAVY='12243A'; TEAL='007F85'; GOLD='D5962B'; TEXT='23354A'; MUTED='586B7D'; WHITE='FFFFFF'; RED='B84848'; LINE='D8E1E9'; CODE='172B43'
FONT='맑은 고딕'
pages=[]; current=None
def rgb(h): return RGBColor.from_string(h)
def rect(x,y,w,h,fill=WHITE,line=None,radius=False):
    s=current.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE, Inches(x),Inches(y),Inches(w),Inches(h))
    s.fill.solid(); s.fill.fore_color.rgb=rgb(fill)
    if line: s.line.color.rgb=rgb(line)
    else: s.line.fill.background()
    if radius:
        try:s.adjustments[0]=0.08
        except Exception:pass
    return s
def text(x,y,w,h,value,size=18,color=TEXT,bold=False,font=FONT,align=None):
    s=current.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
    tf=s.text_frame; tf.clear(); tf.word_wrap=True
    tf.margin_left=tf.margin_right=Inches(.02); tf.margin_top=tf.margin_bottom=Inches(.02)
    for i,line in enumerate(str(value).replace('−','-').split('\n')):
        p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
        p.text=line; p.font.name=font; p.font.size=Pt(size); p.font.bold=bold; p.font.color.rgb=rgb(color)
        p.space_after=Pt(6); p.line_spacing=1.12
        if align is not None:p.alignment=align
        # Explicit East Asian font to keep Korean consistent on Windows.
        for run in p.runs:
            from pptx.oxml.xmlchemy import OxmlElement
            ea=OxmlElement('a:ea'); ea.set('typeface',FONT); run._r.get_or_add_rPr().append(ea)
    return s
def line(x1,y1,x2,y2,color=TEAL,width=2):
    s=current.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Inches(x1),Inches(y1),Inches(x2),Inches(y2));s.line.color.rgb=rgb(color);s.line.width=Pt(width);return s
def arrow(x,y,w=.35,h=.25,color=TEAL):return rect(x,y,w,h,color) if w<.08 else _arrow(x,y,w,h,color)
def _arrow(x,y,w,h,color):
    s=current.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW,Inches(x),Inches(y),Inches(w),Inches(h));s.fill.solid();s.fill.fore_color.rgb=rgb(color);s.line.fill.background();return s
from pptx.enum.dml import MSO_LINE_DASH_STYLE

COMMIT = '881ec1725b4f5d4f53b45669864c79cbea9ce9f1'
EXPECTED = {
    'docs/vision_3rd_model.md': 'a124b2a5ed2a80c25b1a331ae54a548dd1621518',
    'docs/vision_2nd_model_validation.md': 'ba8633a215040940d6959e0b07bef059a628e663',
    'docs/control_guide.md': '93e1cc8bd5372be1a0da12284485fbb69c61374e',
    'docs/APPLY_LATEST.md': 'd8d96fc45e9911f784c165c33d961e527d6e9263',
    'jetson/ctrl/calib/calib.json': '3819ac4ddc67d2973055fefc73b2e2be55424634',
    'jetson/ctrl/calib_homography.py': '3ff2fabb5b218174527a24623ee674eaaaabb08d',
    'jetson/ctrl/detect_bridge.py': '6e57528226708a40f7f530a206cfeed0cfe1ef0b',
    'jetson/ctrl/sort_l2.py': '785bdf008ff39cae9064659c7b2e5918ea788b4e',
    'jetson/ctrl/dofbot_arm.py': 'd3e65f4871d9ba2838e0b70d4829637a5942753d',
    'jetson/ctrl/dofbot_kin.py': 'da37c333bfddaa048144efeabbbf24a4ffd907a3',
    'jetson/ctrl/calib_from_markers.py': '147a5ed55344448885ec6a11a644eeadd93d94f8',
    'jetson/ctrl/calib_by_cube.py': 'a4b098cd520bde8376f3311c6ec384fd80bb37fc',
}
for path, expected in EXPECTED.items():
    raw = (ROOT / 'main-latest' / path).read_bytes()
    actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    assert actual == expected, ('Source differs from pinned main', path, actual)

pages.clear()
fits = []
media = []
raw_text = text


def text(x, y, w, h, value, size=19, color=TEXT, bold=False, font=FONT, align=None):
    value = str(value).replace('−', '-')
    initial = size
    filename = ('consolab.ttf' if bold else 'consola.ttf') if font == 'Consolas' else ('malgunbd.ttf' if bold else 'malgun.ttf')
    while True:
        f = ImageFont.truetype('C:/Windows/Fonts/' + filename, round(size * 2))
        line_count = 0
        for paragraph in value.split('\n'):
            line_count += 1
            buf = ''
            for char in paragraph:
                if buf and f.getlength(buf + char) > (w - .07) * 144:
                    line_count += 1
                    buf = char
                else:
                    buf += char
        height_pt = line_count * size * 1.18 + (len(value.split('\n')) - 1) * 3
        if height_pt <= (h - .045) * 72:
            break
        size -= .5
        minimum = 13 if font == 'Consolas' else (15 if initial >= 16 else initial - 1)
        if size < minimum:
            raise ValueError(('Text too dense', len(prs.slides), value[:90], w, h))
    s = raw_text(x, y, w, h, value, size, color, bold, font, align)
    for p in s.text_frame.paragraphs:
        p.space_after = Pt(3)
        p.line_spacing = 1.1
    if size != initial:
        fits.append({'slide': len(prs.slides), 'from': initial, 'to': size, 'text': value[:60]})
    return s


def new(section, title, subtitle, source, notes, question, answer, dark=False):
    global current
    current = prs.slides.add_slide(prs.slide_layouts[6])
    current.background.fill.solid()
    current.background.fill.fore_color.rgb = rgb(NAVY if dark else BG)
    rect(0, 0, .12, 7.5, TEAL)
    text(.65, .28, 11.9, .30, section, 11, '8DD2CF' if dark else TEAL, True)
    text(.65, .85, 12.03, .70, title, 29, WHITE if dark else NAVY, True)
    text(.68, 1.62, 11.95, .48, subtitle, 15, 'C7D9E4' if dark else MUTED)
    line(.68, 6.93, 12.65, 6.93, '42566C' if dark else LINE, .8)
    text(.68, 7.04, 11.18, .24, source, 9, 'B8CEDD' if dark else MUTED)
    text(12.05, 7.0, .58, .31, f'{len(prs.slides):02}', 11, '8DD2CF' if dark else TEAL, True, align=PP_ALIGN.RIGHT)
    page = {'slide': len(prs.slides), 'section': section, 'title': title, 'subtitle': subtitle,
            'source': source, 'notes': notes, 'question': question, 'answer': answer}
    pages.append(page)
    current.notes_slide.notes_text_frame.text = notes + '\n\n[공부 질문] ' + question + '\n[답] ' + answer + '\n\n[출처] main ' + COMMIT + '\n' + source


def panel(x, y, w, h, title, body, accent=TEAL, size=19):
    rect(x, y, w, h, WHITE, radius=True)
    rect(x, y, .055, h, accent)
    text(x + .2, y + .17, w - .4, .5, title, 20, accent, True)
    text(x + .2, y + .85, w - .4, h - 1.02, body, size)


def banner(value, color=TEAL):
    rect(.72, 6.30, 11.87, .43, 'E2F0EF' if color == TEAL else 'FFF0DA', radius=True)
    text(.87, 6.35, 11.55, .32, value, 13.5, color, True)


def dot(x, y, r=.07, fill=TEAL):
    s = current.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x-r), Inches(y-r), Inches(2*r), Inches(2*r))
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    s.line.fill.background()
    return s


def dashed(x1, y1, x2, y2, color=TEAL, width=1.5):
    s = line(x1, y1, x2, y2, color, width)
    s.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    return s


def codebox(lines, x=.72, y=2.28, w=7.35, h=3.72, title='main 코드 핵심 발췌 · 줄바꿈 편집', size=16):
    rect(x, y, w, h, CODE, radius=True)
    text(x+.2, y+.15, w-.4, .28, title, 10, '91D2D0', True)
    text(x+.22, y+.64, w-.44, h-.8, '\n'.join(lines), size, 'F0F5F9', font='Consolas')


def placeholder(tag, description, x, y, w, h, priority='권장', details=''):
    s = rect(x, y, w, h, 'EAF0F5', LINE, radius=True)
    s.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    text(x+.18, y+.14, w-.36, .35, ('영상 삽입 필요' if tag.startswith('V') else '사진 필요') + ' · ' + tag, 14, TEAL, True)
    text(x+.22, y+.7, w-.44, h-1.25, description, 20, MUTED, True, align=PP_ALIGN.CENTER)
    text(x+.2, y+h-.4, w-.4, .26, '촬영 후 이 영역에 삽입', 11, MUTED, align=PP_ALIGN.CENTER)
    media.append({'id':tag, 'slide':len(prs.slides), 'description':description.replace('\n',' '), 'priority':priority, 'details':details})


def three(items, y=2.35, h=3.65):
    for i, (a, b) in enumerate(items):
        panel(.72+i*4.08, y, 3.73, h, a, b)


def flow(items, y=2.75, h=2.5):
    gap = .34
    w = (11.88-gap*(len(items)-1))/len(items)
    for i, (a, b) in enumerate(items):
        x = .72+i*(w+gap)
        panel(x, y, w, h, a, b, size=18)
        if i < len(items)-1:
            arrow(x+w+.07, y+h/2-.1, .2, .23)


