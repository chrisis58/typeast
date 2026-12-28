"""Entry and lexical parameter resolution shared by readers and builds."""
from collections.abc import Callable
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path

from .diagnostics import DiagnosticError
from .markdown_reader import Template, parse_markdown
from .metadata import ProfileSelector, local_parameters, resolve_profile
from .parameters import namespaces, view
from .providers import Scope, overlay, provided
from .selectors import child_slots
from .sources import LocalDiv, SourceDiv, classes, div_parameters, has_parameters, take_source
from .validation import validate_document


@contextmanager
def _source_errors(path):
    try:
        yield
    except DiagnosticError as error:
        error.at(path)
        raise
    except (ValueError, OSError) as error:
        raise DiagnosticError('template_io' if isinstance(error, OSError) else 'invalid_template',
                              str(error), path=path, hint='Check the template path, frontmatter and includes.') from error


@dataclass(frozen=True)
class ParameterLoader:
    """Configuration only. A load never selects extensions or changes a running build."""
    packages: dict | None = None
    profile: str | ProfileSelector | None = None
    defaults: Callable[[Template], dict] | None = None

    def load(self, source, *, profile=None, overrides=None, child=False):
        """Load an entry or apply its already selected profile to a child source."""
        path = Path(source.path if isinstance(source, Template) else source).resolve()
        with _source_errors(path):
            template = (replace(source, path=path) if isinstance(source, Template)
                        else Template.load(path, packages=self.packages))
            if child:
                selected = profile
                template.params = local_parameters(template.params, selected, path)
            else:
                params = self.defaults(template) if self.defaults else template.params
                template.params, selected = resolve_profile(
                    params, path, self.profile if profile is None else profile,
                    overrides=overrides, packages=self.packages)
            if 'parser' in template.params:
                template.parser = template.params.pop('parser')
                if not isinstance(template.parser, str) or not template.parser.strip():
                    raise DiagnosticError('invalid_parser', 'parser must be a nonempty name', field='parser', path=path)
            classes(template.params, path)
            namespaces(template.params, path)
            try:
                provided(template.params, path)
            except ValueError as error:
                raise DiagnosticError('invalid_params', str(error), path=path, field='provide') from error
            return template, selected


@dataclass(eq=False)
class Fields:
    path: Path
    values: dict
    providers: Scope
    defaults: dict
    local: dict | None
    cache: dict = field(default_factory=dict)

    @classmethod
    def entry(cls, path, values):
        classes(values, path)
        defaults = namespaces(values, path)
        return cls(path, values, Scope(provided(values, path)), defaults, None)

    def div(self, node, profile):
        """Return the lexical fields and any leading parameter block to consume."""
        typed = None
        if isinstance(node, SourceDiv):
            path, values = node.source_path, node.params
            if not isinstance(values, dict):
                raise DiagnosticError('invalid_params', 'Source parameters must be a mapping', path=path, field='params')
            if node['c'][0][2]:
                values = {**values, **div_parameters(node, path, profile, read_fence=False)}
            classes(values, path)
        else:
            local = isinstance(node, LocalDiv)
            fence = not local and has_parameters(node['c'][1])
            if not (node['c'][0][2] or local or fence):
                return self, None
            values = div_parameters(node, self.path, profile, read_fence=fence)
            if fence:
                # Keep the relative source declaration so later scans can resolve
                # it again if an extension moves the Div under a different parent.
                typed = values.copy()
            if local:
                values = {**values, **node.params}
            path = take_source(values, self.path)
        # An outer namespace is a default here. Only this occurrence's own
        # namespace takes precedence over its shorthand attributes.
        defaults = overlay(self.defaults, self.local) if self.local else self.defaults
        fields = Fields(path, values, self.providers.child(provided(values, path)),
                        defaults, namespaces(values, path))
        return fields, typed

    def metadata(self, stage='', name=''):
        key = stage, name
        if key not in self.cache:
            self.cache[key] = view(self.values, stage, name, self.providers, entry=self.defaults, local=self.local)
        return self.cache[key]


def walk_parameters(items, inherited, profile, *, declare=None, bind=None, parent=None):
    """Visit scopes in document order. Only a build supplies a node binding callback."""
    for owner, slot, node in child_slots(items):
        fields, typed = inherited, None
        if node['t'] == 'Div':
            fields, typed = inherited.div(node, profile)
            if declare is not None and fields is not inherited:
                declare(node, fields)
        frame = bind(owner, slot, node, parent, fields, typed) if bind is not None else None
        if isinstance(node.get('c'), (list, dict)):
            walk_parameters(node['c'], fields, profile, declare=declare, bind=bind, parent=frame)


def read_source_parameters(source: str | Path | Template, tree: dict | None = None, *,
                           engine=None, profile=None, overrides=None) -> tuple[tuple[Path, dict], ...]:
    """Read one Markdown source without composing files or running build callbacks.

    Pass a path or a loaded Template. An optional Pandoc document supplies the
    body's blocks, so a checker can reuse its AST. Metadata comes from the
    source. The first pair holds the effective source path and entry fields.
    Each later pair describes a local parameter scope in document order.
    """
    loader = engine._parameter_loader() if engine is not None else ParameterLoader()
    template, selected = loader.load(source, profile=profile, overrides=overrides)
    with _source_errors(template.path):
        origin = take_source(template.params, template.path)
        if tree is None:
            tree = parse_markdown(template.body, template.path.parent)
        validate_document(tree)
        result = []

        def collect(_, fields):
            result.append((fields.path, deepcopy(fields.values)))

        root = Fields.entry(origin, template.params)
        collect(None, root)
        walk_parameters(tree['blocks'], root, selected, declare=collect)
        return tuple(result)
