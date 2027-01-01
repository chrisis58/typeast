"""Declarative, single-value extension options. No parser or workspace dependencies."""
from collections.abc import Mapping
from dataclasses import dataclass
import math
import re
from types import MappingProxyType
from typing import TypeAlias, cast

from .diagnostics import DiagnosticError
from .metadata import merge_metadata, parse_overrides


# Workspace command options cannot be claimed by extensions.
RESERVED = frozenset('--help --config --output --profile --set --input --skip-hook --progress --quiet '
                     '--explain --final --format --json --keep-intermediate --lang --builtins'.split())


_OptionType: TypeAlias = type[str] | type[int] | type[float] | type[bool]


@dataclass(frozen=True)
class CliOption:
    """Declare a typed CLI spelling for a private key relative to this extension."""

    key: str
    type: _OptionType = str
    choices: tuple | list = ()
    metavar: str | None = None
    help: str = ''

    def __post_init__(self):
        if not isinstance(self.key, str) or not re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', self.key):
            raise ValueError('CliOption key must be a relative dotted name')
        if self.type not in (str, int, float, bool):
            raise TypeError('CliOption type must be str, int, float or bool')
        if not isinstance(self.choices, (tuple, list)):
            raise TypeError('CliOption choices must be a list or tuple')
        if any(type(c) is not self.type for c in self.choices):
            raise TypeError('CliOption choices must match its type')
        if self.type is float:
            for index, choice in enumerate(self.choices):
                if not math.isfinite(choice):
                    raise DiagnosticError('invalid_option', 'Expected a finite CLI option choice',
                                          field=f'cli.{self.key}.choices[{index}]')
        object.__setattr__(self, 'choices', tuple(self.choices))
        if not isinstance(self.help, str) or (self.metavar is not None and not isinstance(self.metavar, str)):
            raise TypeError('CliOption help and metavar must be text')

    def parse(self, flag: str, raw: str) -> str | int | float | bool:
        value: str | int | float | bool
        try:
            if self.type is bool:
                value = {'true': True, 'false': False}[raw.lower()]
            else:
                value = self.type(raw)
            if self.type is float and not math.isfinite(cast(float, value)):
                raise ValueError
        except (ValueError, KeyError):
            expected = 'true or false' if self.type is bool else self.type.__name__
            raise DiagnosticError('invalid_option', f'{flag}: expected {expected}', field=flag) from None
        if self.choices and value not in self.choices:
            raise DiagnosticError('invalid_option', f'{flag}: choose from {", ".join(map(str, self.choices))}',
                                  field=flag)
        return value


def declarations(options):
    if not isinstance(options, Mapping):
        raise TypeError('cli must map long option names to CliOption declarations')
    for flag, option in options.items():
        if not isinstance(flag, str) or not re.fullmatch('--[a-z][a-z0-9-]*', flag):
            raise ValueError(f'Invalid extension CLI option: {flag!r}')
        if flag in RESERVED:
            raise ValueError(f'Reserved CLI option: {flag}')
        if not isinstance(option, CliOption):
            raise TypeError(f'{flag}: expected a CliOption declaration')
    return MappingProxyType(dict(options))


@dataclass(frozen=True)
class BoundOption:
    kind: str
    name: str
    option: CliOption

    @property
    def path(self):
        return f'params.{self.kind}.{self.name}.{self.option.key}'


def bind_options(parsers, rules, hooks):
    result = {}
    groups = (('parser', (handler.__typeast_parser__ for handler in parsers.values())),
              ('hook', hooks.values()),
              (None, (rule.declaration for rule in rules)))
    for owner, group in groups:
        for declaration in group:
            name = declaration.name
            kind = owner or declaration.stage
            for flag, option in declaration.cli.items():
                bound = BoundOption(kind, name, option)
                if flag in result:
                    raise ValueError(f'Duplicate CLI option {flag}: {result[flag].path} and {bound.path}')
                result[flag] = bound
    return MappingProxyType(result)


@dataclass(frozen=True)
class OptionValues:
    """Keep occurrences ordered until the chosen workspace has registered its extensions."""
    items: tuple

    def resolve(self, registry):
        result = {}
        for flag, raw in self.items:
            if flag == '--set':
                layer = parse_overrides([raw])
            else:
                bound = registry.get(flag)
                if bound is None:
                    raise DiagnosticError('unknown_option', f'Unknown extension option: {flag}', field=flag)
                layer = bound.option.parse(flag, raw)
                for key in reversed(bound.path.split('.')):
                    layer = {key: layer}
            result = merge_metadata(result, layer)
        return result
