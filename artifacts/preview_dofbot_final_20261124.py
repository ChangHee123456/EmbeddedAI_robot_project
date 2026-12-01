"""Fallback preview/PDF using the repository's font-aware local renderer."""
from pathlib import Path
import json, shutil, sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'presentations/dofbot_vision_sorting'
source_path = ROOT / 'artifacts/preview_dofbot_presentation.py'
source = source_path.read_text(encoding='utf-8').replace(
    "PRE=OUT/('previews'+suffix)", "suffix='_final_20261124'\nPRE=OUT/('previews'+suffix)")
sys.argv = [str(source_path), 'DOFBOT_main_final_20261124.pptx']
exec(compile(source, str(source_path), 'exec'), {'__file__': str(source_path), '__name__': '__main__'})
from PIL import Image
images = [Image.open(p).convert('RGB') for p in sorted((OUT/'previews_final_20261124').glob('slide-*.png'))]
assert len(images) == 10
pdf = OUT / 'DOFBOT_main_final_20261124.pdf'
images[0].save(pdf, save_all=True, append_images=images[1:], resolution=120)
shutil.copy2(pdf, ROOT/pdf.name)
sheet = OUT/'전체_슬라이드_미리보기_final_20261124.jpg'
shutil.copy2(sheet, OUT/'overview_final_20261124.jpg')
validation_path = OUT/'validation_final_20261124.json'
validation = json.loads(validation_path.read_text(encoding='utf-8'))
validation['pdf_render'] = 'Local Pillow/font-metric rendering; not Microsoft Office rendering'
validation['office_render'] = 'unavailable in this execution session'
validation['preview_pages'] = len(images)
validation['layout_audit'] = json.loads((OUT/'layout_audit_final_20261124.json').read_text(encoding='utf-8'))
validation_path.write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({'pdf': str(pdf), 'slides':len(images)}, ensure_ascii=True))
