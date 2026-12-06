"""Build an allowlisted Pages artifact into a NEW directory; never deploy or delete."""
import argparse
import os
import shutil
from pathlib import Path
from public_files import ROOT, public_files
from gallery_media import check_gallery_markup, read_gallery_markup
from seo import public_pages


ANALYTICS = ('  <script async src="https://gc.zgo.at/count.js" '
             'data-goatcounter="https://axylusion.goatcounter.com/count" '
             """data-goatcounter-settings='{"allow_local": false, "allow_frame": false}'></script>""")


def build(destination, root=ROOT, analytics=False):
    root = root.resolve()
    names = public_files(root)
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError('Output already exists; choose a new directory (nothing deleted)')
    gallery_count = check_gallery_markup(read_gallery_markup(root / 'gallery.html'))
    tracked = set(public_pages(root)) if analytics else set()
    destination.mkdir(parents=True)
    for name in names:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        source = root / name
        if source in tracked:
            html = source.read_text(encoding='utf-8')
            target.write_text(html.replace('</head>', ANALYTICS + '\n</head>', 1), encoding='utf-8')
        else:
            shutil.copyfile(source, target)
    actual = sorted(p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file())
    if actual != names:
        raise ValueError('Public artifact does not match the allowlist')
    print(f'Gallery media verified for {gallery_count} cards.')
    print(f'Public artifact verified: {len(names)} files; no content/, docs/, tests/ or build scripts.')
    return names


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    build(args.output, analytics=os.environ.get('AXYLUSION_GOATCOUNTER_ENABLED') == 'true')
