"""Suggest identity conveniences from accepted technology, never choose a stack."""
import shlex

from scripts.project_context import load_context, read
from scripts.project_sources import compact
from scripts.setup_rules import describe


def identity_navigation(repo, scope='root'):
    data = (load_context(repo) or {}).get('scopes', {}).get(scope) or {}
    technology = data.get('technology') or {}
    language = technology.get('language') or {}
    candidates = []
    if language.get('status') == 'accepted':
        framework = technology.get('framework', {}).get('value')
        for rid, rule in describe(framework=framework).items():
            if compact(rule['language']) != compact(language.get('value')):
                continue
            if any(technology.get(field, {}).get('status') == 'accepted'
                   and compact(technology[field]['value']) not in {compact(value) for value in allowed}
                   for field, allowed in rule.get('technology', {}).items()):
                continue
            candidates.append(rid)
    from scripts.identity_interview import path as identity_path
    saved = read(identity_path(repo, scope)) if data else None
    saved_rule = (saved or {}).get('rule') or ((data.get('identity') or {}).get('rule') or {}).get('id')
    quoted = shlex.quote(scope)
    if saved_rule == 'explicit' or not candidates:
        instruction = ('Preserve the accepted stack and saved identity answers; use an explicit initialization plan: '
                       '`cao project setup draft --scope ' + quoted + '` without --rule, then fill exact files/checks/basis. '
                       'Architecture template IDs are not initialization rules.')
    elif saved_rule and saved_rule not in candidates:
        instruction = ('Preserve saved identity rule `' + saved_rule + '` and its answers. '
                       'Inspect the changed project technology before choosing another setup rule; do not erase the interview.')
    elif len(candidates) == 1:
        instruction = ('Collect only missing identity fields with `cao project setup identity --scope ' + quoted
                       + ' --rule ' + candidates[0] + '`. This is an initialization identity rule, not an architecture template. '
                       'Reuse saved answers and their evidence.')
    else:
        instruction = ('Inspect `cao project setup rules --scope ' + quoted + '` for compatible initialization rules: '
                       + ', '.join(candidates) + '. Preserve accepted technology and saved identity; do not pass an architecture template as --rule.')
    return {'setup_rule_candidates': candidates, 'saved_rule': saved_rule, 'instruction': instruction}
