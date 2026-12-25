"""Validate an existing Word document or a newly published copy."""
from pathlib import Path
from tempfile import TemporaryDirectory


def _verification_paths(source, directory):
    return tuple(directory / (source.stem + suffix)
                 for suffix in ('-word.docx', '-word-check.json', '-word.pdf'))


def verify_existing(source, validator):
    outputs = _verification_paths(source, source.parent)
    validator(source, *outputs)
    return outputs


def verify_published(source, validator):
    """Expose a complete, independent set of artifacts for each publication."""
    with TemporaryDirectory(dir=source.parent, prefix='.typeast-verify-') as folder:
        staging = Path(folder) / 'results'
        staging.mkdir()
        outputs = _verification_paths(source, staging)
        validator(source, *outputs)
        for path in outputs:
            if not path.is_file():
                raise RuntimeError(f'Validator did not produce {path.name}')
        suffix = Path(folder).name.removeprefix('.typeast-verify-')
        destination = source.with_name(f'{source.stem}-verified-{suffix}')
        staging.rename(destination)
    return _verification_paths(source, destination)
