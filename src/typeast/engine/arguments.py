"""Collect command-line assignments without importing a workspace or running plugins twice."""
import argparse
import re

from .options import OptionValues, RESERVED


class _Assign(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        current = getattr(namespace, self.dest)
        setattr(namespace, self.dest, OptionValues((*current.items, (option_string, values))))


def add_assignments(command, argv, *, registry=None):
    """Capture one value per option, including options that precede the source path.

    For a build, validation waits for the actual input's registry. Only help needs
    a registry before parsing. Never allow a prefix to silently select another flag.
    """
    command.allow_abbrev = False
    command.add_argument('--set', dest='overrides', action=_Assign, default=OptionValues(()),
                         metavar='KEY=VALUE', help='Override a dotted entry key with YAML (repeatable)')
    command.add_argument('--skip-hook', dest='skip_hooks', action='append', default=[], metavar='NAME',
                         help='Remove a registered hook from the selected queues (repeatable)')
    if registry is None:
        flags = set()
        for index, token in enumerate(argv):
            if token == '--':
                break
            flag, separator, _ = token.partition('=')
            # A bare switch has no possible extension value. Leave it to argparse.
            if not separator and (index + 1 == len(argv) or argv[index + 1].startswith('--')):
                continue
            if flag not in RESERVED and re.fullmatch('--[a-z][a-z0-9-]*', flag):
                flags.add(flag)
        for flag in sorted(flags):
            command.add_argument(flag, dest='overrides', action=_Assign, help=argparse.SUPPRESS)
        return
    if registry:
        group = command.add_argument_group('extension options')
        for flag, bound in sorted(registry.items()):
            spec = bound.option
            label = spec.metavar or (('{' + ','.join(map(str, spec.choices)) + '}') if spec.choices
                                     else spec.type.__name__.upper())
            description = f'{spec.help} ({bound.path})'.strip().replace('%', '%%')
            group.add_argument(flag, dest='overrides', action=_Assign, metavar=label, help=description)
