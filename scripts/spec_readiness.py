"""Check the opt-in design handoff in the project's canonical Markdown specification."""

from pathlib import PureWindowsPath
import re
from urllib.parse import unquote


SPEC = 'docs/TECHNICAL_SPECIFICATION.md'
FORMAT_COLUMNS = ['Data / purpose', 'Selected format(s)', 'Direction', 'Contract / evidence']
SCENARIO_COLUMNS = ['Scenario', 'Objects and working set', 'Coordinated surfaces',
                    'Edit, feedback and recovery', 'Acceptance']
CAPABILITY_COLUMNS = ['Capability', 'Actor and input', 'Operations and state', 'Surface or interface',
                      'Downstream handoff', 'Task and proof']
HANDOFF_FIELDS = {'Design handoff', 'Status', 'Surface', 'Interaction model', 'Workspace concept',
                  'Panel concepts', 'Visual exception', 'File exchange'}


def markdown_content(path):
    """Examples inside Markdown fences and comments cannot declare project decisions."""
    text = path.read_text(encoding='utf-8-sig')
    text = re.sub(r'<!--.*?(?:-->|\Z)', '', text, flags=re.S)
    return re.sub(r'^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)', '',
                  text, flags=re.M | re.S)


def concrete(value):
    """Reject common empty template entries without grading design prose."""
    return bool(value and any(c.isalnum() for c in value)
                and not re.search(r'\b(?:TBD|TODO)\b', value, re.I)
                and not re.fullmatch(r'<[^>]+>|n/?a|none|unknown|pending|placeholder|to be (?:decided|determined)', value, re.I))


def project_file(root, base, value):
    # CRITICAL: resolve links and parent components before opening a referenced
    # artifact. A spec can only claim evidence that belongs to its own project.
    value = value.strip().strip('`')
    if not value or ':' in value or PureWindowsPath(value).anchor:
        return None
    path = (base / value).resolve()
    return path if path.is_relative_to(root.resolve()) and path.is_file() else None


def raster(path):
    """Verify common raster containers by their headers without decoding untrusted images."""
    if path is None:
        return False
    with path.open('rb') as stream:
        head = stream.read(32)
    if len(head) < 24:
        return False
    suffix = path.suffix.lower()
    if suffix == '.png':
        return head.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR') and all(
            int.from_bytes(head[start:start + 4], 'big') for start in (16, 20))
    if suffix in {'.jpg', '.jpeg'}:
        return head.startswith(b'\xff\xd8\xff')
    if suffix == '.webp':
        return head[:4] == b'RIFF' and head[8:12] == b'WEBP' and head[12:16] in (b'VP8 ', b'VP8L', b'VP8X')
    if suffix == '.gif':
        return head[:6] in (b'GIF87a', b'GIF89a') and all(
            int.from_bytes(head[start:start + 2], 'little') for start in (6, 8))
    # Windows and OS/2 bitmap headers have a small set of standard DIB sizes.
    return (suffix == '.bmp' and head.startswith(b'BM')
            and int.from_bytes(head[14:18], 'little') in {12, 40, 52, 56, 64, 108, 124})


def section_body(text, title):
    sections = re.findall(rf'^## {re.escape(title)}[ \t]*\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    return sections[0] if len(sections) == 1 else None


def table_problems(section, title, columns, *, check_row=None):
    if section is None:
        return [f'needs one ## {title} section with a populated decision table']
    lines = section.splitlines()

    def cells(line):
        if not line.strip().startswith('|'):
            return []
        return [cell.strip().strip('`') for cell in re.split(r'(?<!\\)\|', line.strip().strip('|'))]

    for index, line in enumerate(lines):
        if cells(line) != columns:
            continue
        divider = cells(lines[index + 1]) if index + 1 < len(lines) else []
        if len(divider) != len(columns) or not all(re.fullmatch(r':?-{3,}:?', cell) for cell in divider):
            return [f'{title} table needs a Markdown divider after the column names']
        rows = 0
        for data in lines[index + 2:]:
            values = cells(data)
            if not values:
                break
            if (len(values) != len(columns) or not all(concrete(value) for value in values)
                    or len(set(values)) == 1 or values == columns):
                return [f'{title} needs a concrete decision in each cell of each row']
            if check_row:
                problem = check_row(values)
                if problem:
                    return [f'{title}, {values[0]}: {problem}']
            rows += 1
        return [] if rows else [f'{title} needs at least one populated row']
    return [f'{title} needs a Markdown table with columns ' + ' | '.join(columns)]


def capability_problems(root, spec, text, surface, exception_scope):
    visible_capability = False

    def check_surface(row):
        nonlocal visible_capability
        value = row[3]
        # A fragment names a region of a mockup for the design reviewer. The
        # structural check can inspect the local image, not the named region.
        links = re.findall(r'\[[^\]\n]*\]\(([^()\n]+)\)', value)
        paths = [unquote(link.partition('#')[0]) for link in links]
        image_links = '![' in value or any(PureWindowsPath(path).suffix.lower() in {
            '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg', '.tif', '.tiff', '.avif'} for path in paths)
        if surface == 'headless':
            if not value.startswith('Interface: ') or not concrete(value.removeprefix('Interface: ')):
                return 'describe the callable entry point as Interface: followed by its command or operation'
            if image_links:
                return 'a headless interface needs its callable operation without image references'
            return None
        if value.startswith('Internal: ') and concrete(value.removeprefix('Internal: ')):
            return 'an Internal: row describes a nonvisual operation without images' if image_links else None
        if value.startswith('Visual exception: '):
            if not exception_scope or not concrete(value.removeprefix('Visual exception: ')):
                return 'a visual exception needs a row scope and the user-directed specification exception'
            if not paths:
                visible_capability = True
                return None
        if paths:
            if not all(raster(project_file(root, spec.parent, path)) for path in paths):
                return 'every capability image link must resolve to a raster in this project'
            visible_capability = True
            return None
        return 'link this graphical capability to its concept image or declare its nonvisual Internal: operation'

    problems = table_problems(section_body(text, 'Capability coverage'), 'Capability coverage',
                              CAPABILITY_COLUMNS, check_row=check_surface)
    if (not problems and surface == 'graphical' and not visible_capability
            and not re.search(r'\bcapability coverage\b', exception_scope, re.I)):
        problems.append('Capability coverage needs a visible workflow; all declared capabilities are Internal:')
    return problems


def format_problems(root, spec, text):
    section = section_body(text, 'File exchange')
    links = re.findall(r'^Format contract:[ \t]*\[[^\]\n]+\]\(([^)\n]+)\)[ \t]*$', section or '', re.M)
    if links:
        if len(links) != 1:
            return ['use one direct Format contract link to the selected format table']
        linked = project_file(root, spec.parent, links[0])
        if linked is None or linked.suffix.lower() != '.md':
            return ['Format contract must link to an existing project Markdown file']
        section = section_body(markdown_content(linked), 'File exchange')
    return table_problems(section, 'File exchange', FORMAT_COLUMNS)


def spec_problems(root, *, required=True):
    """Automatic checks preserve older projects that have neither seeded roles nor the v1 marker."""
    spec = project_file(root, root, SPEC)
    if spec is None:
        return [f'{SPEC} is missing or outside the project'] if required else []
    text = markdown_content(spec)
    header = re.split(r'^## ', text, maxsplit=1, flags=re.M)[0]
    fields, errors = {}, []
    for line in header.splitlines():
        name, separator, value = line.partition(':')
        if not separator or name not in HANDOFF_FIELDS:
            continue
        if name in fields:
            errors.append(f'duplicate handoff field {name}')
        fields[name] = value.strip()
    if 'Design handoff' not in fields and not required:
        return []
    if fields.get('Design handoff') != 'v1':
        errors.append('needs Design handoff: v1 in the specification header')
    if fields.get('Status') != 'READY':
        errors.append('needs Status: READY in the specification header')

    surface = fields.get('Surface')
    interaction = fields.get('Interaction model')
    if interaction not in {'workstation', 'focused', 'headless'}:
        errors.append('Interaction model must choose workstation, focused or headless')
    elif (interaction == 'headless') != (surface == 'headless'):
        errors.append('Interaction model must agree with Surface (graphical uses workstation or focused)')
    if interaction == 'workstation':
        errors.extend(table_problems(section_body(text, 'Workstation scenarios'), 'Workstation scenarios', SCENARIO_COLUMNS))
    exception_scope = ''
    if surface == 'graphical':
        exception = fields.get('Visual exception', '')
        reason = exception.removeprefix('user-directed ')
        waived = reason != exception and concrete(reason)
        if waived:
            exception_scope = reason
        if exception and not waived:
            errors.append('Visual exception needs user-directed scope and reason')
        concepts = []
        for name in ('Workspace concept', 'Panel concepts'):
            value = fields.get(name, '')
            if not value and waived:
                continue
            paths = value.split('|') if name == 'Panel concepts' else [value]
            files = [project_file(root, spec.parent, item) for item in paths]
            if not all(raster(path) for path in files):
                errors.append(f'{name} needs existing project-relative raster evidence (paths relative to the specification)')
            else:
                concepts.extend(files)
        if not waived and len(set(concepts)) != len(concepts):
            errors.append('Workspace concept and Panel concepts require distinct resolved image paths')
    elif surface != 'headless':
        errors.append('Surface must choose graphical or headless')

    errors.extend(capability_problems(root, spec, text, surface, exception_scope))
    exchange = fields.get('File exchange', '')
    if exchange == 'applicable':
        errors.extend(format_problems(root, spec, text))
    else:
        excluded = re.fullmatch(r'none\s*[-\u2013\u2014]\s*(.+)', exchange)
        if not excluded or not concrete(excluded[1]):
            errors.append('File exchange must be applicable or none with a concrete reason after a dash')
    return [f'{SPEC}: {error}' for error in errors]
