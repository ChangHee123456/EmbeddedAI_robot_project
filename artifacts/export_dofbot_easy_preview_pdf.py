"""Export previously audited PNG previews to a PDF, without Office automation."""
from pathlib import Path
import sys, json
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'artifacts/ppt_tools'))
from PIL import Image
out = ROOT/'presentations/dofbot_vision_sorting'
main_version = len(sys.argv) > 1 and sys.argv[1] == 'main_100mm'
paths = sorted((out/('previews_main_100mm' if main_version else 'previews_easy')).glob('slide-*.png'))
expected = 25 if main_version else 24
assert len(paths) == expected, len(paths)
pages = [Image.open(p).convert('RGB') for p in paths]
pdf = out/('DOFBOT_main_100mm_2markers_preview.pdf' if main_version else 'DOFBOT_vision_sorting_easy_preview.pdf')
pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=120.0,
              title='DOFBOT actual project workflow - preview',
              subject='Approximate PNG preview, not a native Office PDF export')
for im in pages:
    im.close()
print(json.dumps({'pdf':str(pdf),'pages':expected,'bytes':pdf.stat().st_size},ensure_ascii=False))
