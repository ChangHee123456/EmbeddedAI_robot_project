"""Export previously audited PNG previews to a PDF, without Office automation."""
from pathlib import Path
import sys, json
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'artifacts/ppt_tools'))
from PIL import Image
out = ROOT/'presentations/dofbot_vision_sorting'
mode = sys.argv[1] if len(sys.argv)>1 else 'easy'
main_version = mode == 'main_100mm'
rubric_version = mode == 'L2'
process_version = mode == 'process'
preview_dir = ('previews_process' if process_version else
               ('previews_L2' if rubric_version else ('previews_main_100mm' if main_version else 'previews_easy')))
paths = sorted((out/preview_dir).glob('slide-*.png'))
expected = 20 if process_version else (25 if (main_version or rubric_version) else 24)
assert len(paths) == expected, len(paths)
pages = [Image.open(p).convert('RGB') for p in paths]
pdf = out/('DOFBOT_process_story_preview.pdf' if process_version else
          ('DOFBOT_L2_main_100mm_2markers_preview.pdf' if rubric_version else
           ('DOFBOT_main_100mm_2markers_preview.pdf' if main_version else 'DOFBOT_vision_sorting_easy_preview.pdf')))
pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=120.0,
              title='DOFBOT actual project workflow - preview',
              subject='Approximate PNG preview, not a native Office PDF export')
for im in pages:
    im.close()
print(json.dumps({'pdf':str(pdf),'pages':expected,'bytes':pdf.stat().st_size},ensure_ascii=False))
