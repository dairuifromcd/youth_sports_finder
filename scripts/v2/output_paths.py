"""Path isolation for local acquisition and the approved combined export."""
from pathlib import Path
import os
import stat
import tempfile

PUBLIC = 'public'
INPUTS = 'data/v2/inputs'
COMBINED = 'public/data/v2/combined'
PRIVATE_RUNS = 'data/v2/private/runs'
CLAIM_GATE = 'data/v2/private/claim-gate'


def local_path(root, value):
    path = Path(value).absolute()
    if any(item.is_symlink() for item in (path, *path.parents)):
        raise ValueError('Output symlinks are not supported')
    path = path.resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError('Output must be an isolated project-local path')
    return path


def parts(path):
    # Protected names must also work on case-insensitive filesystems.
    return tuple(part.casefold() for part in path.parts)


def overlaps(left, right):
    a, b = parts(left), parts(right)
    common = min(len(a), len(b))
    return a[:common] == b[:common]


def isolated_path(root, path, protected):
    path = local_path(root, path)
    if any(overlaps(path, root / target) for target in protected):
        raise ValueError('Requires an isolated output or cache outside protected paths')
    return path


def check_cache(path):
    """Collectors use fixed cache names. Refuse links before they open them."""
    for child in path.rglob('*'):
        info = child.lstat()
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1):
            raise ValueError('Acquisition cache contains an unsafe entry')


def acquisition_directory(root, args, names):
    protected = (PUBLIC, INPUTS, PRIVATE_RUNS, CLAIM_GATE, '.git')
    output = isolated_path(root, args.output, protected)
    check_targets(output, names)
    if getattr(args, 'cache', None) is not None:
        cache = isolated_path(root, args.cache, protected)
        check_cache(cache)
    return output


def check_targets(directory, names):
    if directory.exists() and not directory.is_dir():
        raise ValueError('Output directory must be a directory')
    for name in names:
        path = directory / name
        if path.is_symlink() or path.exists() and not path.is_file():
            raise ValueError('Unsafe output file target')


def write_acquisition_files(directory, outputs):
    check_targets(directory, outputs)
    directory.mkdir(parents=True, exist_ok=True)
    for name, body in outputs.items():
        with tempfile.NamedTemporaryFile(dir=directory, prefix='.acquisition-', delete=False) as file:
            stage = Path(file.name)
            try:
                file.write(body)
                file.close()
                os.replace(stage, directory / name)
            finally:
                stage.unlink(missing_ok=True)
