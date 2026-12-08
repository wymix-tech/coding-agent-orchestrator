"""Host-observed project choice evidence; CLI source labels are not authority."""
import re

from scripts.project_context import ROOT, digest, read
from scripts.state_store import atomic_json

ALIASES = {'springboot': ('springboot', 'spring boot'), 'junit5': ('junit5', 'junit 5', 'jupiter'),
           'typescript': ('typescript', 'ts'), 'javascript': ('javascript', 'js'),
           'notapplicable': ('not applicable', '不适用', '无框架', '无测试', '纯文档')}


def compact(value):
    return re.sub(r'[\s_.-]+', '', str(value).casefold())


def mentions(text, value):
    if value == 'not_applicable':
        return any(word in text.casefold() for word in ALIASES['notapplicable'])
    values = ALIASES.get(compact(value), (value,))
    for item in values:
        pieces = re.split(r'[\s_.-]+', item)
        pattern = r'(?<![a-z0-9])' + r'[\s_.-]*'.join(re.escape(piece) for piece in pieces) + r'(?![a-z0-9])'
        for match in re.finditer(pattern, text, flags=re.I):
            prefix = text[max(0, match.start() - 30):match.start()].casefold()
            if re.search(r"(?:不要|不用|不使用|而非|不是|not|without|don't use|do not use)\s*$", prefix):
                continue
            suffix = text[match.end():match.end() + 8].casefold()
            if re.match(r'\s*(?:or\b|还是|或者|或)', suffix):
                continue
            if re.search(r'(?:or\b|还是|或者|或)\s*$', prefix):
                continue
            return True
    return False


def observe_prompt(repo, prompt, host, session_id, *, selection=None):
    if not isinstance(prompt, str) or not prompt.strip() or not session_id:
        return
    from scripts.runtime_logs import redact
    if len(prompt.encode('utf-8')) > 65536:
        return
    prompt = redact(prompt)
    identity = 'user-' + digest({'prompt': prompt, 'host': host, 'session_id': session_id,
                                 **({'selection': selection} if selection else {})})
    path = repo / ROOT / 'evidence' / (identity + '.json')
    if not path.exists():
        atomic_json(path, {'id': identity, 'source': 'host-user-input', 'quote': prompt,
                           'host': host, 'session_id': session_id, **(selection or {})})
    return identity


def user_evidence(repo, reference, fields, delegated=False):
    if not reference or not re.fullmatch(r'user-[a-f0-9]{64}', reference):
        raise ValueError('PROJECT_SOURCE_REQUIRED: use evidence IDs from cao project inspect; restore explicit choices through a host-observed user message')
    evidence = read(repo / ROOT / 'evidence' / (reference + '.json'))
    if not evidence or evidence.get('id') != reference or evidence.get('source') != 'host-user-input':
        raise ValueError('PROJECT_SOURCE_INVALID')
    quote = evidence['quote']
    if delegated:
        # Explicit field names bound delegation; generic continue/provider answers never qualify.
        if not any(word in quote.casefold() for word in ('you choose', '你来选', '你决定', '由你选择')):
            raise ValueError('PROJECT_DELEGATION_REQUIRED')
        for key in fields:
            terms = {'language': ('language', '语言'), 'framework': ('framework', '框架'),
                     'build_tool': ('build', '构建'), 'test_framework': ('test', '测试'),
                     'storage': ('storage', '数据库', '存储'), 'delivery': ('delivery', '交付'),
                     'package_manager': ('package manager', '包管理'), 'runtime': ('runtime', '运行时'),
                     'architecture': ('architecture', '架构'),
                     'name': ('project', '项目', 'identity', '标识', '命名')}
            if not any(term in quote.casefold() for term in (*terms.get(key, (key,)), '技术栈', 'technology stack')):
                raise ValueError('PROJECT_DELEGATION_SCOPE_INVALID: ' + key)
    elif any(not mentions(quote, value) for value in fields.values()):
        raise ValueError('PROJECT_SOURCE_FIELD_NOT_COVERED: choices must occur in actual user input')
    return {**evidence, 'covered_fields': sorted(fields), 'source': 'user-delegated' if delegated else 'user-specified'}


def _question_index(questions, answer, reply):
    selectors = []
    for key in ('questionIndex', 'question_index'):
        if key in answer:
            index = answer[key]
            if type(index) is not int or not 0 <= index < len(questions):
                return None
            selectors.append(index)
    if 'question' in answer:
        matches = [i for i, question in enumerate(questions) if question.get('question') == answer['question']]
        if len(matches) != 1:
            return None
        selectors.append(matches[0])
    if selectors:
        return selectors[0] if len(set(selectors)) == 1 else None
    matches = [i for i, question in enumerate(questions)
               if any(option.get('label') == reply for option in question.get('options', []) if isinstance(option, dict))]
    return matches[0] if len(matches) == 1 else 0 if len(questions) == 1 else None


def observe_question(repo, raw, event, host, session_id):
    """Reuse the host's request-bound question reply extraction (including Pi)."""
    from scripts.native_route import bind_approval_question, observed_replies
    if (not session_id or (raw.get('tool_name') or raw.get('toolName')) != 'ask_user_question'
            or raw.get('isError') or raw.get('is_error')):
        return
    path = repo / ROOT / 'questions.json'
    record = read(path, {'id': 'project-setup', 'work_item_id': 'project-setup', 'contexts': [], 'questions': [], 'inputs': {}})
    context = {'host': host, 'session_id': session_id}
    if context not in record['contexts']:
        record['contexts'].append(context)
    call_id = raw.get('toolCallId') or raw.get('tool_call_id') or raw.get('tool_use_id')
    input_key = digest({'host': host, 'session_id': session_id, 'tool_call_id': call_id})
    if event == 'pre_tool':
        if bind_approval_question(record, 'project-setup', raw, host, session_id):
            inputs = raw.get('tool_input') or raw.get('input') or {}
            if len(str(inputs)) < 65536:
                record['inputs'][input_key] = inputs
            atomic_json(path, record)
        return
    replies = observed_replies(record, 'project-setup', raw, event, host, session_id)
    if not replies:
        return
    inputs = record['inputs'].get(input_key)
    # Legacy inputs were keyed only by call ID. Never reuse them after a
    # same-ID binding appeared on another host/session.
    if inputs is None and sum(row.get('tool_call_id') == call_id for row in record['questions']) == 1:
        inputs = record['inputs'].get(str(call_id))
    questions = (inputs or {}).get('questions', [])
    questions = questions if isinstance(questions, list) and all(isinstance(q, dict) for q in questions) else []
    response = raw.get('tool_response')
    details = raw.get('details') or (response.get('details') if isinstance(response, dict) else {})
    for answer in (details or {}).get('answers', []):
        if not isinstance(answer, dict):
            continue
        values = [answer.get('answer') or answer.get('selectedLabel')]
        values += [value.get('label') if isinstance(value, dict) else value for value in answer.get('selectedOptions', [])]
        for reply in values:
            if not isinstance(reply, str) or reply not in replies:
                continue
            index = _question_index(questions, answer, reply)
            question = questions[index] if index is not None else {}
            selected = [option for option in question.get('options', [])
                        if isinstance(option, dict) and option.get('label') == reply]
            quote = reply
            selection = {'tool_call_id': call_id, 'selected_reply': reply, 'question_index': index}
            if len(selected) == 1:
                option = {'label': reply, 'description': str(selected[0].get('description') or '')}
                quote += ' ' + option['description']
                selection.update(question=question.get('question'), selected_option=option)
            observe_prompt(repo, quote, host, session_id, selection=selection)
    return True
