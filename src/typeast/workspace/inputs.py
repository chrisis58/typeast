"""Resolve a selected content tree, keeping executable extensions and output on the host."""
from contextlib import contextmanager, ExitStack
from dataclasses import replace
import os
from pathlib import Path
import warnings

from typeast import BuildInput, DiagnosticError
from typeast.engine.diagnostics import extension_boundary
from .config import WorkspaceConfig, resolve_workspace


def _content_project(selected, host):
    # Input data can select options, but may never introduce executable plugin factories.
    project = resolve_workspace(selected.source, selected.config)
    enabled = {(p['factory'], p.get('path')) for p in host.settings.get('plugins', [])}
    for index, plugin in enumerate(project.settings.get('plugins', [])):
        if (plugin['factory'], plugin.get('path')) not in enabled:
            field = 'path' if 'path' in plugin else 'factory'
            raise DiagnosticError('plugin_load_error', 'Plugin is not enabled in the current workspace',
                                  path=selected.config, field=f'plugins[{index}].{field}',
                                  hint='Enable the same factory and import path in the current project.')
    return replace(project, plugin_root=host.path.parent)


def input_origin(selected):
    """Use the same resolved identity in plans, diagnostics and build reports."""
    return {'provider': selected.provider, 'identity': selected.identity}


def original_path(selected, path):
    """Keep source locations meaningful after a temporary input has been released."""
    path = Path(path)
    if path.is_relative_to(selected.root):
        return selected.original.root / path.relative_to(selected.root)
    return path


def _relative_path(root, path):
    location = Path(path)
    if location.is_relative_to(root):
        return location.relative_to(root).as_posix()
    return str(path) if location.is_absolute() else location.as_posix()


def _relative_text(root, text):
    """Readers and OS errors can embed native, POSIX or quoted paths in their text."""
    if not text:
        return text
    native = str(root) + os.sep
    return (text.replace(native.replace('\\', '\\\\'), '').replace(native, '')
            .replace(root.as_posix() + '/', ''))


def input_diagnostic(selected, detail, *, request=None):
    """Map only paths in this content tree. Nested renders own their diagnostics."""
    if 'identity' in (detail.get('input') or {}) or not (selected.provider or request):
        return detail
    root = selected.root
    result = dict(detail)
    result['input'] = request or input_origin(selected)
    if detail.get('path'):
        result['path'] = _relative_path(root, detail['path'])
        # YAML readers may already prefix their message with the native source path.
        result['message'] = detail['message'].removeprefix(f"{detail['path']}: ")
    for key in ('message', 'hint'):
        if result.get(key):
            result[key] = _relative_text(root, result[key])
    return result


def describe_input_error(error, selected, *, request=None):
    """Preserve exception identity, cause and extension context while mapping its location."""
    if error.input and 'identity' in error.input:
        return  # An inner render has already located its input.
    request = error.input or request
    if not (selected.provider or request):
        return
    for item in error.related:
        describe_input_error(item, selected, request=request)
    error.at(selected.source)
    if error.cycle:
        paths = [_relative_path(selected.root, path) for path in error.cycle]
        for original, relative in zip(error.cycle, paths):
            error.message = error.message.replace(str(original), relative)
        error.cycle = tuple(map(Path, paths))
    detail = input_diagnostic(selected, error.as_dict(), request=request)
    error.input = detail['input']
    error.path, error.message, error.hint = detail['path'], detail['message'], detail['hint']
    error.args = (error.message,)


class NestedProgress:
    """Forward a child warning without starting a second lifecycle on the parent display."""

    def __init__(self, trace, role):
        self.trace, self.role = trace, role

    def __call__(self, message):
        self.trace.notify(f'[{self.role}] {message}' if self.role else message)

    def on_progress_event(self, event):
        if event.kind != 'warning':
            return
        if event.diagnostic:
            detail = dict(event.diagnostic)
            if self.role and detail.get('input'):
                detail['input'] = dict(detail['input'], role=self.role)
            self.trace.warnings.append(detail)
            event = replace(event, diagnostic=detail)
        if self.role:
            event = replace(event, name=f'[{self.role}] {event.name}')
        if self.trace.progress is None:
            warnings.warn(event.name, stacklevel=3)
            return
        observe = getattr(self.trace.progress, 'on_progress_event', None)
        if callable(observe):
            observe(event)


class InputProgress:
    """Expose the same stable paths in snapshot progress and in the saved report."""

    def __init__(self, selected, progress):
        self.selected, self.progress = selected, progress

    def __call__(self, message):
        if self.progress is not None:
            self.progress(_relative_text(self.selected.root, message))

    def on_progress_event(self, event):
        if self.progress is None and event.kind == 'warning' and event.diagnostic:
            # Preserve the library warning channel when there is no progress observer.
            warnings.warn(_relative_text(self.selected.root, event.name), stacklevel=3)
            return
        observe = getattr(self.progress, 'on_progress_event', None)
        if not callable(observe):
            return
        if event.kind != 'output':
            root = self.selected.root
            event = replace(event, name=_relative_text(root, event.name),
                            path=Path(_relative_path(root, event.path)) if event.path else None,
                            diagnostic=input_diagnostic(self.selected, event.diagnostic) if event.diagnostic else None)
        observe(event)


@contextmanager
def _provider_input(host, name, value, provider):
    # Only entry and cleanup belong to the provider. Preserve build stages and causes.
    with ExitStack() as stack:
        with extension_boundary('input', name, host.source):
            manager = provider(host, value)
            selected = manager.__enter__()

            @stack.push
            def close(*exc):
                path = selected.source if isinstance(selected, BuildInput) else host.source
                with extension_boundary('input', name, path):
                    return manager.__exit__(*exc)

            if (not isinstance(selected, BuildInput) or selected.original != host or selected.provider != name
                    or not isinstance(selected.identity, str) or not selected.identity):
                raise DiagnosticError('invalid_input', f'{name} must yield a relocated BuildInput', field='input')
            if selected.selector is None:
                selected = replace(selected, selector=value)
            elif not isinstance(selected.selector, str) or not selected.selector.strip():
                raise DiagnosticError('invalid_input', f'{name} must supply a nonempty selector', field='input')
        yield selected


@contextmanager
def open_input(source, config, selector, *, providers=None):
    project = config if isinstance(config, WorkspaceConfig) else resolve_workspace(source, config)
    host = BuildInput(Path(source).resolve(), project.path)
    selected = host
    request = None
    try:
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
        request = {'provider': name, 'selector': value}
        if name not in providers:
            raise DiagnosticError('unknown_input', f'Unknown input provider: {name}', field='input')
        with _provider_input(host, name, value, providers[name]) as selected:
            with extension_boundary('input', name, selected.config):
                if not selected.source.is_file():
                    raise DiagnosticError('missing_source', 'Selected input is missing the entry',
                                          path=selected.source, field='input')
                content = _content_project(selected, project)
            yield selected, content
    except DiagnosticError as error:
        describe_input_error(error, selected, request=request if selected is host else None)
        raise
    except (ValueError, OSError, RuntimeError, ImportError) as cause:
        if selected is host:
            raise
        code = 'io_error' if isinstance(cause, OSError) else 'validation_error'
        diagnostic = DiagnosticError(code, str(cause), path=getattr(cause, 'filename', None) or selected.source)
        describe_input_error(diagnostic, selected)
        raise diagnostic from cause
