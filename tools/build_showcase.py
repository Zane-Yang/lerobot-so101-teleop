"""Build Pages from the SAME frontend as the local workbench (standard library only)."""
import argparse
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def build(output):
    output = Path(output).resolve()
    if output == ROOT or ROOT.is_relative_to(output):
        raise ValueError('Choose a dedicated output directory')
    if output.exists() and any(output.iterdir()) and not (output/'.nojekyll').exists():
        raise ValueError('Output must be empty or a previous public-site build')
    output.mkdir(parents=True, exist_ok=True)
    frontend = ROOT/'vla_workbench/static'
    for path in frontend.iterdir():
        if path.is_file() and path.suffix in ('.js', '.css', '.svg'):
            shutil.copy2(path, output/path.name)
    html = (frontend/'index.html').read_text()
    html = html.replace('href="/', 'href="./').replace('src="/', 'src="./')
    html = html.replace('<link rel="icon" href="./favicon.svg" type="image/svg+xml">', '')
    html = html.replace('</head>', '<link rel="stylesheet" href="./public.css"></head>')
    html = html.replace('<script src="./model_view.js">', '<script src="./public.js"></script><script src="./model_view.js">')
    (output/'index.html').write_text(html)
    for name in ('public.js', 'public.css'):
        shutil.copy2(ROOT/'showcase'/name, output/name)
    shutil.copytree(ROOT/'showcase/recordings', output/'recordings', dirs_exist_ok=True)
    shutil.copy2(ROOT/'configs/studio.example.json', output/'config.json')
    (output/'.nojekyll').write_text('')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'.site')
    print(build(parser.parse_args().output))
