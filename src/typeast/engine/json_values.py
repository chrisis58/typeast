"""JSON value checks shared by declarations, machine output and snapshots."""
from math import isfinite


class InvalidJSONValue(TypeError):
    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        super().__init__(reason)


def check_json(value, field: str, *, lossless: bool = False) -> None:
    """Reject ambiguous object keys and invalid values before encoding.

    Reports and CLI results accept tuples as arrays. A resumable snapshot
    must preserve Python value types across a round trip.
    """
    active = set()

    def visit(item, path):
        if isinstance(item, (dict, list)) or (not lossless and isinstance(item, tuple)):
            identity = id(item)
            if identity in active:
                raise InvalidJSONValue(path, 'Circular JSON reference')
            active.add(identity)
            if isinstance(item, dict):
                for key, child in item.items():
                    if not isinstance(key, str):
                        raise InvalidJSONValue(path, 'Object keys must be strings')
                    if not key.isascii():
                        check_text(key, path)
                    visit(child, f'{path}.{key}')
            else:
                for index, child in enumerate(item):
                    visit(child, f'{path}[{index}]')
            active.remove(identity)
        elif item is None:
            return
        elif type(item) is str or (not lossless and isinstance(item, str)):
            if not item.isascii():
                check_text(item, path)
        elif type(item) in (bool, int) or (not lossless and isinstance(item, int)):
            return
        elif type(item) is float or (not lossless and isinstance(item, float)):
            if not isfinite(item):
                raise InvalidJSONValue(path, 'Expected a finite JSON number')
        else:
            raise InvalidJSONValue(path, f'Expected a finite JSON value, got {type(item).__name__}')

    def check_text(text, path):
        try:
            text.encode('utf-8')
        except UnicodeEncodeError as error:
            raise InvalidJSONValue(path, 'Expected UTF-8 text') from error

    try:
        visit(value, field)
    except RecursionError as error:
        raise InvalidJSONValue(field, 'JSON value nested too deeply') from error
