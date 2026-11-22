"""Export previously audited PNG previews to a PDF, without Office automation."""
from pathlib import Path
import sys, json
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'artifacts/ppt_tools'))
from PIL import Image
out = ROOT/'presentations/dofbot_vision_sorting'
paths = sorted((out/'previews_easy').glob('slide-*.png'))
assert len(paths) == 24, len(paths)
pages = [Image.open(p).convert('RGB') for p in paths]
pdf = out/'DOFBOT_vision_sorting_easy_preview.pdf'
pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=120.0,
              title='DOFBOT actual project workflow - preview',
              subject='Approximate PNG preview, not a native Office PDF export')
for im in pages:
    im.close()
print(json.dumps({'pdf':str(pdf),'pages':24,'bytes':pdf.stat().st_size},ensure_ascii=False))
