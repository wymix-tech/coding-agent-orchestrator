"""Advisory native business-detail diagnostics; no semantic approval authority."""
import re

PENDING = re.compile(r'待确认|待定|尚未明确|\b(?:TBD|TODO)\b|\bto be (?:decided|confirmed)\b|'
                     r'按(?:用户)?确认(?:后)?(?:的)?[\u4e00-\u9fff]{0,8}(?:规则|标准|语义)', re.I)
SECTIONS = {'intent', 'tasks & acceptance', 'acceptance', 'acceptance criteria', '验收标准', '需求意图'}


def readiness_diagnostics(path):
    content = path.read_text(encoding='utf-8-sig')
    # Preserve physical line numbers while excluding illustrative comments.
    content = re.sub(r'<!--[\s\S]*?-->', lambda match: '\n' * match[0].count('\n'), content)
    frozen, section, fence = False, False, None
    diagnostics, total = [], 0
    for number, line in enumerate(content.splitlines(), 1):
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(fence[1]) + r',}\s*', line):
                fence = None
            continue
        if marker:
            fence = (marker[1][0], len(marker[1]))
            continue
        if '<frozen-after-approval' in line:
            frozen = True
            continue
        if '</frozen-after-approval' in line:
            frozen = False
            section = False
            continue
        heading = re.match(r'^##\s+(.+?)\s*$', line)
        if heading:
            section = heading[1].casefold() in SECTIONS
            continue
        visible = re.sub(r'`+[^`]*`+', '', line)
        if not (frozen or section) or not PENDING.search(visible):
            continue
        total += 1
        if len(diagnostics) < 20:
            diagnostics.append({'code': 'NATIVE_SPEC_UNRESOLVED_DETAIL', 'field': 'spec.business_detail',
                'path': str(path), 'line': number, 'severity': 'warning', 'excerpt': line.strip()[:240],
                'expected': 'Resolve this detail through native planning/review with concrete inputs, constraints and observable outcomes. '
                            'An empty Open Questions section is not semantic readiness; this warning is not approval or a new gate.'})
    if total > len(diagnostics):
        diagnostics.append({'code': 'NATIVE_SPEC_DIAGNOSTICS_TRUNCATED', 'field': 'spec.business_detail',
                            'path': str(path), 'severity': 'warning', 'omitted': total - len(diagnostics)})
    return diagnostics
