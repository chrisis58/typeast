"""Resolved, data-only decisions carried from LOAD into RENDER."""
from dataclasses import dataclass

from .diagnostics import DiagnosticError
from .metadata import same_value


@dataclass(frozen=True, slots=True)
class BuildPlan:
    """Keep scheduling separate from editable metadata and run-local callbacks."""

    profile: str | None
    pre_render: tuple[str, ...] = ()
    rule_overrides: frozenset[tuple[str, str]] = frozenset()
    _settings: tuple[tuple[str, object], ...] = ()

    @classmethod
    def capture(cls, profile, build, pre_render, rule_overrides):
        # LOAD has resolved overrides and skips. Only the remaining queues and
        # output settings cross PARSE. Queue values are flat lists of names.
        settings = tuple((key, tuple(value) if isinstance(value, list) else value)
                         for key, value in build.items()
                         if key not in ('pre-parse', 'post-parse', 'pre-render'))
        return cls(profile, tuple(pre_render), frozenset(rule_overrides), settings)

    def settings(self) -> dict:
        """A fresh projection for the existing build field, never the plan's backing store."""
        return {key: list(value) if isinstance(value, tuple) else value for key, value in self._settings}


def check_entry_config(params, path, stage, name, expected):
    """Extensions may rewrite content, but cannot reschedule a loaded entry."""
    if not isinstance(params, dict):
        raise DiagnosticError('invalid_template', f'{stage} {name!r} must leave entry parameters as a mapping',
                              path=path)
    field = next((key for key in ('profiles', 'include', 'parser', 'renderer') if key in params), None)
    build = params.get('build', {})
    if not same_value(expected, build) or (not expected and 'build' in params):
        field = 'build'
        if isinstance(build, dict) and 'build' in params:
            for key in sorted(expected.keys() | build.keys(), key=str):
                if key not in build or key not in expected or not same_value(build[key], expected[key]):
                    field = f'build.{key}'
                    break
    if field:
        raise DiagnosticError('frozen_entry_config', f'{stage} {name!r} changed {field} after loading',
                              field=field, path=path,
                              hint='Set build options and profiles on the source entry before parsing.')
