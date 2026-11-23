"""Compatibility entry point for the detailed presentation."""
from pathlib import Path
source = Path(__file__).with_name('build_dofbot_detailed_process.py')
exec(compile(source.read_text(encoding='utf-8'), str(source), 'exec'), globals())
