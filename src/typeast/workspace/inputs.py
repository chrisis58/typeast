"""Resolve a selected content tree, keeping executable extensions and output on the host."""
from contextlib import contextmanager, ExitStack
from dataclasses import replace
import os
from pathlib import Path
import warnings

from typeast import DiagnosticError
from typeast.engine.diagnostics import attach_diagnostic, attached_diagnostic, extension_boundary
from typeast.engine.execution import sync_result
from typeast.engine.extensions import extension_name

from ._contracts import BuildInput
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
    origin = {'provider': selected.provider, 'identity': selected.identity}
    if selected.identity is None and selected.selector is not None:
        origin['selector'] = selected.selector
    return origin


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
    if 'identity' in (detail.get('input') or {}):
        return detail
    root = selected.root
    result = dict(detail)
    result['input'] = request or input_origin(selected)
    if not selected.is_relocated:
        return result
    if detail.get('path'):
        result['path'] = _relative_path(root, detail['path'])
        # YAML readers may already prefix their message with the native source path.
        result['message'] = detail['message'].removeprefix(f"{detail['path']}: ")
    for key in ('message', 'hint'):
        if result.get(key):
            result[key] = _relative_text(root, result[key])
    return result


def failure_diagnostic(error, *, path=None, hint=None):
    """Share one diagnostic without replacing a Python caller's native exception or cause."""
    detail = attached_diagnostic(error)
    if detail is None:
        code = 'io_error' if isinstance(error, OSError) else 'validation_error'
        detail = DiagnosticError(code, str(error) or type(error).__name__, path=path, hint=hint)
        attach_diagnostic(error, detail)
    return detail


def describe_input_error(error, selected, *, request=None):
    """Preserve exception identity, cause and extension context while mapping its location."""
    if error.input and 'identity' in error.input:
        return  # An inner render has already located its input.
    request = error.input or request
    for item in (*error.related, *error.warnings):
        describe_input_error(item, selected, request=request)
    if selected.is_relocated or request:
        error.at(selected.source)
    if selected.is_relocated and error.cycle:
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
            self.progress(_relative_text(self.selected.root, message) if self.selected.is_relocated else message)

    def on_progress_event(self, event):
        if self.progress is None and event.kind == 'warning' and event.diagnostic:
            # Preserve the library warning channel when there is no progress observer.
            warnings.warn(_relative_text(self.selected.root, event.name), stacklevel=3)
            return
        observe = getattr(self.progress, 'on_progress_event', None)
        if not callable(observe):
            return
        if event.diagnostic:
            event = replace(event, diagnostic=input_diagnostic(self.selected, event.diagnostic))
        if self.selected.is_relocated and event.kind != 'output':
            root = self.selected.root
            event = replace(event, name=_relative_text(root, event.name),
                            path=Path(_relative_path(root, event.path)) if event.path else None)
        observe(event)


@contextmanager
def _provider_input(host, provider):
    # Only entry and cleanup belong to the provider. Preserve build stages and causes.
    name = host.provider
    with ExitStack() as stack:
        with extension_boundary('input', name, host.source):
            manager = sync_result(provider(host, host.selector), 'Input provider')
            selected = manager.__enter__()

            @stack.push
            def close(exc_type, error, traceback):
                path = selected.source if isinstance(selected, BuildInput) else host.source
                try:
                    with extension_boundary('input', name, path):
                        # A provider may release resources, but cannot suppress a build failure.
                        sync_result(manager.__exit__(exc_type, error, traceback), 'Input cleanup')
                except DiagnosticError as cleanup:
                    if error is None or cleanup is attached_diagnostic(error):
                        raise
                    if not isinstance(error, Exception):
                        raise error.with_traceback(traceback) from cleanup
                    # A nested failure already carries its own input. Attribute this
                    # cleanup to the provider whose context is actually being closed.
                    source = selected if isinstance(selected, BuildInput) else host
                    describe_input_error(cleanup, source)
                    primary = failure_diagnostic(error, path=getattr(error, 'filename', None) or path)
                    describe_input_error(primary, source)
                    primary.related += (cleanup, *cleanup.related)
                    if error is not primary and error.__cause__ is None:
                        # Keep the cleanup visible to Python when there is no earlier explicit cause.
                        raise error.with_traceback(traceback) from cleanup

            sync_result(selected, 'Input selection')
            if not isinstance(selected, BuildInput) or selected.original != host or selected.provider != name:
                raise DiagnosticError('invalid_input', f'{name} must yield a BuildInput for this request', field='input')
        yield selected


def _request(selector, default):
    if selector is None:
        return default, None
    usage = 'Expected PROVIDER or PROVIDER::SELECTOR'
    if not isinstance(selector, str):
        raise DiagnosticError('invalid_input', usage, field='input')
    name, separator, value = selector.partition('::')
    try:
        extension_name(name, 'input provider')
    except ValueError as cause:
        raise DiagnosticError('invalid_input', f'{cause}. {usage}', field='input',
                              hint='Run typeast inspect inputs to list the available providers.') from cause
    if separator and (not value.strip() or '\0' in value):
        raise DiagnosticError('invalid_input', 'Expected a nonempty input selector', field='input')
    return name, value if separator else None


class WorkspaceInputs:
    """One host configuration and provider registry for a build and its nested renders."""

    def __init__(self, source, config):
        self.source = Path(source).resolve()
        self.project = config if isinstance(config, WorkspaceConfig) else resolve_workspace(source, config)
        self.providers = None

    def _discover(self):
        from .pipeline import WorkspaceEngine

        project = self.project
        registry = WorkspaceEngine(project.path.parent, None, project.settings, config_path=project.path)
        self.providers = registry.input_providers

    @contextmanager
    def open(self, selector=None, *, resume=None):
        """Open an entry or reopen the input recorded by PARSE to use its resources."""
        from typeast.builtins._defaults import default_input

        default = default_input()
        default_name = default.__typeast_input__.name
        name, value = (_request(selector, default_name) if resume is None
                       else (resume.provider, resume.selector))
        project = self.project
        host = BuildInput(self.source, project.path, name, value)
        selected = None
        try:
            # The default is known before discovery. An in-place build can collect
            # its host declarations during normal initialization, in a single pass.
            if self.providers is None and name != default_name:
                self._discover()
            provider = default if self.providers is None else self.providers.get(name)
            if provider is None:
                raise DiagnosticError('unknown_input', f'Unknown input provider: {name}', field='input')
            with _provider_input(host, provider) as selected:
                if resume is not None and resume.identity is not None and selected.identity != resume.identity:
                    raise DiagnosticError('input_mismatch', 'The provider did not restore the parsed input identity',
                                          path=selected.source, field='input', hint='Parse the selected input again.')
                with extension_boundary('input', name, selected.config):
                    if resume is None and not selected.source.is_file():
                        raise DiagnosticError('missing_source', 'Selected input is missing the entry',
                                              path=selected.source, field='input')
                    if selected.is_relocated:
                        project = _content_project(selected, project)
                if selected.is_relocated and self.providers is None:
                    self._discover()
                yield selected, project
        except DiagnosticError as error:
            request = {'provider': name, 'selector': value} if selected is None else None
            describe_input_error(error, selected or host, request=request)
            raise
        except (ValueError, OSError, RuntimeError, ImportError) as cause:
            if selected is None:
                raise
            diagnostic = failure_diagnostic(cause, path=getattr(cause, 'filename', None) or selected.source)
            describe_input_error(diagnostic, selected)
            if selected.is_relocated:
                raise diagnostic from cause
            raise
