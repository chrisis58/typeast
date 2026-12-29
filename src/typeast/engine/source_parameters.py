"""Entry and lexical parameter resolution shared by readers and builds."""
from collections.abc import Callable
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path

from .diagnostics import DiagnosticError
from .template import Template
from .metadata import ProfileSelector, local_parameters, resolve_profile
from .parameters import Metadata, namespaces, view
from .providers import Scope, overlay, provided
from .selectors import Cursor, child_slots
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

    def read(self, source, tree, *, read_body, profile, overrides):
        """Collect declarations using a caller-supplied body reader only if needed."""
        template, selected = self.load(source, profile=profile, overrides=overrides)
        with _source_errors(template.path):
            origin = take_source(template.params, template.path)
            if tree is None:
                tree = read_body(template.body, template.path.parent)
            validate_document(tree)
            root = Fields.entry(origin, template.params)
            scopes = {id(tree): root}

            def collect(node, fields):
                key = id(node)
                if key in scopes:
                    raise DiagnosticError.ambiguous_node(fields.path)
                scopes[key] = fields

            walk_parameters(tree['blocks'], root, selected, declare=collect)
            return SourceView(tree, scopes)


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


@dataclass(frozen=True, slots=True, eq=False)
class SourceMatch:
    """A selected Pandoc node and the lexical fields visible at this occurrence."""
    node: dict
    _fields: Fields = field(repr=False)

    @property
    def path(self) -> Path:
        return self._fields.path

    @property
    def meta(self) -> Metadata:
        """Ordinary fields and inherited providers, without selecting an extension."""
        return self._fields.metadata()

    def meta_for(self, stage: str, name: str) -> Metadata:
        """View an extension's options without registering or invoking it."""
        return self._fields.metadata(stage, name)


@dataclass(frozen=True, slots=True, eq=False)
class SourceView:
    """One unmodified Pandoc tree. Only the root and declaring Divs retain fields."""
    tree: dict
    _scopes: dict[int, Fields] = field(repr=False)

    @property
    def parameters(self) -> tuple[tuple[Path, dict], ...]:
        """Return independent declarations, starting with the source entry."""
        return tuple((fields.path, deepcopy(fields.values)) for fields in self._scopes.values())

    def select(self, selector: str) -> list[SourceMatch]:
        """Select in document order, including the document itself for :root."""
        result = []
        for match in Cursor(self.tree).matching(selector, include_self=True):
            owner = match
            # A match can itself be a declaration. The document always owns a scope.
            while (fields := self._scopes.get(id(owner.node))) is None:
                owner = owner.parent
            result.append(SourceMatch(match.node, fields))
        return result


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
