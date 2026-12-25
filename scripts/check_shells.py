from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
paths = 'a-list 404 music videos tools blog-welcome'.split()
paths += ['a-list/' + x for x in '3d-generation image-editing image-generation music-generation upscaling video-generation voice-tts'.split()]

def missing(path, html):
    prefix = '/' if path == '404' else '../' if '/' in path else ''
    required = [f'href="{prefix}cinematic.css"', 'class="cn-page"', 'class="cn-header"', 'class="cn-nav"', 'id="site-menu"', 'class="cn-footer"', f'src="{prefix}scripts/cinematic.js"']
    return [x for x in required if x not in html] + re.findall(r'href="[./]*styles.css"', html)

errors = {}
for path in paths:
    failures = missing(path, (root / (path + '.html')).read_text(encoding='utf-8'))
    if failures:
        errors[path] = failures
if errors:
    raise SystemExit(str(errors))
