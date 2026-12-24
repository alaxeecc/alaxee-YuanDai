"""Create a new, isolated Unreal review project (standard Python, outside UE).

Never points at an existing project and never modifies the source GLB. Run
--help and read ../UE5_本地AI导入.md before using. UE itself is not bundled.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

PROJECT_NAME = 'YuanDaiHomeReview'
MARKER = 'YUANDAI_HOME_REVIEW.json'
EXPECTED_SHA256 = 'fec2e5ebeca81683448172d4e148e30ca8174afbe4b7315abefa5cc935274808'


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def create_project(project_dir: Path, glb: Path, engine_association: str) -> Path:
    if not re.fullmatch(r'5\.\d{1,2}', engine_association):
        raise ValueError('engine association must be the installed major.minor, e.g. 5.5')
    source = glb.expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != '.glb':
        raise ValueError('source must be an existing .glb file')
    digest = sha256(source)
    if digest != EXPECTED_SHA256:
        raise ValueError(f'GLB SHA-256 mismatch: {digest}; expected {EXPECTED_SHA256}')
    target = project_dir.expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f'refusing to use an existing path: {target}')
    if not target.parent.is_dir():
        raise ValueError(f'parent directory must already exist: {target.parent}')
    target = target.parent.resolve() / target.name
    for parent in target.parents:
        if (parent / '.git').exists() or any(parent.glob('*.uproject')):
            raise ValueError(f'project must be outside repositories and existing UE projects: {parent}')
    target.mkdir()  # atomic fail if the destination already exists
    target = target.resolve()
    project = {
        'FileVersion': 3,
        'EngineAssociation': engine_association,
        'Category': '',
        'Description': 'Isolated YuanDai home import review; not a production project.',
        'Plugins': [{'Name': 'PythonScriptPlugin', 'Enabled': True},
                    {'Name': 'EditorScriptingUtilities', 'Enabled': True}],
    }
    marker = {
        'schema': 1, 'project_name': PROJECT_NAME, 'project_dir': str(target),
        'glb_path': str(source), 'glb_sha256': digest,
        'engine_association': engine_association,
        'purpose': 'isolated-home-review',
    }
    (target / f'{PROJECT_NAME}.uproject').write_text(json.dumps(project, indent=2) + '\n', encoding='utf-8')
    (target / MARKER).write_text(json.dumps(marker, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return target / f'{PROJECT_NAME}.uproject'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-dir', required=True, type=Path, help='a new, non-existing directory outside existing projects')
    parser.add_argument('--glb', required=True, type=Path, help='current repository design/home/export/yuandai_home_web.glb')
    parser.add_argument('--engine-association', required=True, help='installed UE major.minor, e.g. 5.5')
    args = parser.parse_args()
    try:
        path = create_project(args.project_dir, args.glb, args.engine_association)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'ERROR: {exc}\n')
    print('Created isolated project:', path)
    print('Open this .uproject in Unreal Editor, then follow UE5_本地AI导入.md.')


if __name__ == '__main__':
    main()
