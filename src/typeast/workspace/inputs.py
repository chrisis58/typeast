"""Resolve a selected content tree, keeping executable extensions and output on the host."""
from contextlib import contextmanager, ExitStack
from dataclasses import replace
from pathlib import Path

from typeast.engine import BuildInput, DiagnosticError
from typeast.engine.diagnostics import extension_boundary
from .config import WorkspaceConfig, resolve_workspace


def _content_project(selected, host):
    # Input data can select options, but may never introduce executable plugin factories.
    try:
        project = resolve_workspace(selected.source, selected.config)
        enabled = {(p['factory'], p.get('path')) for p in host.settings.get('plugins', [])}
        for index, plugin in enumerate(project.settings.get('plugins', [])):
            if (plugin['factory'], plugin.get('path')) not in enabled:
                field = 'path' if 'path' in plugin else 'factory'
                raise DiagnosticError('plugin_load_error', 'Plugin is not enabled in the current workspace',
                                      field=f'plugins[{index}].{field}',
                                      hint='Enable the same factory and import path in the current project.')
        return replace(project, plugin_root=host.path.parent)
    except DiagnosticError as error:
        label = f'{selected.provider}:{selected.identity}'
        raise DiagnosticError(error.code, f'{label}: {error.message}', path=selected.original.config,
                              field=error.field, hint=error.hint) from error


@contextmanager
def open_input(source, config, selector, *, providers=None):
    project = config if isinstance(config, WorkspaceConfig) else resolve_workspace(source, config)
    host = BuildInput(Path(source).resolve(), project.path)
    if selector is None:
        yield host, project
        return
    if not isinstance(selector, str) or ':' not in selector:
        raise DiagnosticError('invalid_input', 'Expected a provider:selector input', field='input')
    name, value = selector.split(':', 1)
    if not value.strip():
        raise DiagnosticError('invalid_input', 'Expected a nonempty input selector', field='input')
    if providers is None:
        from .pipeline import WorkspaceEngine
        registry = WorkspaceEngine(host.root, None, project.settings, config_path=project.path)
        providers = registry.input_providers
    if name not in providers:
        raise DiagnosticError('unknown_input', f'Unknown input provider: {name}', field='input')
    # Attribute the provider's entry and cleanup separately. Errors in the
    # build inside the context must keep their own origin.
    with ExitStack() as stack:
        with extension_boundary('input', name, host.source):
            manager = providers[name](host, value)
            selected = manager.__enter__()

            @stack.push
            def close(*exc):
                with extension_boundary('input', name, host.source):
                    return manager.__exit__(*exc)

            if (not isinstance(selected, BuildInput) or selected.original != host or selected.provider != name
                    or not isinstance(selected.identity, str) or not selected.identity):
                raise DiagnosticError('invalid_input', f'{name} must yield a relocated BuildInput', field='input')
            if not selected.source.is_file():
                raise DiagnosticError('missing_source', f'{selector} is missing {host.source.relative_to(host.root)}',
                                      path=host.source, field='input')
        yield selected, _content_project(selected, project)
