"""检查资源：JSON 是否符合 MaaFramework 的 schema，引用的节点、图片、自定义动作和识别是否存在。

用法：uv run --with jsonschema --with referencing python tools/check.py <MaaFramework/tools 的路径>
不给路径时只检查引用。
"""

import ast
import json
import re
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
BASE = ASSETS / 'resource' / 'base'
REGISTER = ASSETS.parent / 'agent' / 'custom' / '__init__.py'
# agent 里报告结果的文件各属于哪个任务，见 agent/custom/message.py 的 result()
REPORTERS = {'mission': 'Letters', 'farm': 'Farm', 'goal': 'Goal', 'inventory': 'LetterBuy', 'forge': 'ForgeMake', 'unlock': 'Unlock'}
# 每个任务都有的结果，不能用作某个任务自己的
OUTCOMES = {'done', 'failed', 'skipped', 'aborted', 'blocked', 'stopped'}
JOBS = ASSETS.parent / 'tools' / 'mxu' / 'ui' / 'jobs.ts'
# 预设会带到每台电脑上，不能运行某个人的程序，也不能有本机路径和网址
PERSONAL = re.compile(r'__MXU_|[A-Za-z]:[\\/]|\.exe\b|https?:', re.I)
LINKS = ('next', 'on_error')
JUMP = '[JumpBack]'
GUARD = f'{JUMP}PopupAntiCheat'
# 这些识别由 agent 决定还要不要再来一次，所以不需要 max_hit
COUNTED = {'RedDot', 'FarmStep', 'GoalStep'}
SPENDING = re.compile('购买|兑换|充值|签约|铸造确认|开始铸造|加速|追忆|根源|^\\^?解锁')
# 会花掉东西的节点：点之前依次核对的三项，和唯一能走到它的节点
PAYS = {
    'LetterPay': (('__LetterPayButton', '__LetterPayTitle', '__LetterPayStep'), 'LettersLoop'),
    'ForgePay': (('__ForgePayTitle', '__ForgePayButton', '__ForgePayStep'), 'ForgeMakeLoop'),
    'BatchPay': (('__BatchPayTitle', '__BatchPayButton', '__BatchPayStep'), 'ForgeMakeLoop'),
    'RecallPay': (('__RecallPayTitle', '__RecallPayButton', '__RecallPayStep'), 'UnlockLoop'),
    'SourcePay': (('__SourcePayTitle', '__SourcePayButton', '__SourcePayStep'), 'UnlockLoop'),
}
# 提交惠赠物品的节点和它所在的界面，以及勾选「声名」才打开的入口
GIVE, GIVE_PAGE, GIVE_ENTRY = 'ClaimRenownSubmit', 'ClaimRenownGiftPage', 'ClaimRenown'
PAY_STEPS = {'pay', 'start', 'recall', 'unlock'}
INPUTS = ('Click', 'LongPress', 'Swipe', 'MultiSwipe', 'ClickKey', 'LongPressKey', 'InputText', 'Scroll', 'KeyDown', 'KeyUp', 'TouchDown')
KEYS = ('ClickKey', 'LongPressKey', 'KeyDown', 'InputText')
# 会进入关卡的动作。用到它们的任务中止以后还留在关卡中
ENTERS = {'PlayMission', 'PlayLetters', 'PlayFarm', 'PlayGoal', 'PlayTheatre', 'PlayMoonHunter', 'ReelIn'}


def many(value):
    """可以写成一项，也可以写成列表的字段。"""
    return [value] if isinstance(value, str) else value


def linked(node, links=LINKS):
    """node 能走到的节点。"""
    listed = [item for link in links for item in many(node.get(link, []))]
    return [name_of(item) for item in listed]


def name_of(item):
    return re.sub(r'^(\[[^\]]+\])+', '', item) if isinstance(item, str) else item['name']


def walk(value, key):
    """value 里所有名叫 key 的字段的值。"""
    if isinstance(value, dict):
        for k, v in value.items():
            if k == key:
                yield v
            yield from walk(v, key)
    elif isinstance(value, list):
        for v in value:
            yield from walk(v, key)


def load(problems):
    nodes, where = {}, {}
    for file in sorted((BASE / 'pipeline').rglob('*.json')):
        for name, node in json.loads(file.read_text('utf-8')).items():
            if name.startswith('$'):
                continue
            if name in nodes:
                problems.append(f'{file.name}: 节点 {name} 和 {where[name]} 里的重名')
            nodes[name], where[name] = node, file.name
    return nodes, where


def type_of(node, part):
    value = node.get(part, '')
    return value if isinstance(value, str) else value.get('type', '')


def is_input(node):
    return type_of(node, 'action') in INPUTS or 'TapDot' in walk(node, 'custom_action')


def check_guard(nodes, where, problems):
    """这些输入动作不看反作弊的停用标记，走到它之前要先看有没有反作弊提示。"""
    for name, node in nodes.items():
        for link in LINKS:
            bare = [n for n in linked(node, [link]) if n in nodes and is_input(nodes[n])]
            if bare and many(node[link])[0] != GUARD:
                problems.append(f'{where[name]}: {name} 的 {link} 会执行 {"、".join(bare)}，开头要加 {GUARD}')


def check_nodes(nodes, where, problems):
    code = REGISTER.read_text('utf-8')
    known = {kind: set(re.findall(rf"register_custom_{kind}\('(\w+)'", code)) for kind in ('action', 'recognition')}
    for name, node in nodes.items():
        used = linked(node)
        used += [n for group in walk(node, 'all_of') for n in group if isinstance(n, str)]
        used += [n for group in walk(node, 'any_of') for n in group if isinstance(n, str)]
        used += [n for key in ('forget', 'reset') for group in walk(node, key) for n in group]
        problems += [f'{where[name]}: {name} 引用了不存在的节点 {n}' for n in used if n not in nodes]
        for kind, names_known in known.items():
            for custom in walk(node, f'custom_{kind}'):
                if custom not in names_known:
                    problems.append(f'{where[name]}: {name} 用了没有注册的 {custom}')
        for template in walk(node, 'template'):
            for image in many(template):
                if not (BASE / 'image' / image).exists():
                    problems.append(f'{where[name]}: {name} 缺图片 {image}')


def check_limits(nodes, where, problems):
    """跳转后会回到原来的列表，timeout 也重新计时，没有 max_hit 就可能一直重复。SceneAnyEnter… 以识别不到为止，不点击。"""
    jumps = {name_of(i) for node in nodes.values() for link in LINKS for i in many(node.get(link, [])) if JUMP in str(i)}
    for name in sorted(jumps & nodes.keys() - {name_of(GUARD)}):
        counted = COUNTED.intersection(walk(nodes[name], 'custom_recognition'))
        if 'max_hit' not in nodes[name] and not counted and (is_input(nodes[name]) or not name.startswith('SceneAnyEnter')):
            problems.append(f'{where[name]}: {name} 会跳转后返回，要有 max_hit')


def check_reached(nodes, where, sources, problems):
    """没有节点、任务和代码用到的节点，多半是从 next 里漏掉了。sources 是任务和代码的内容。"""
    used = {n for node in nodes.values() for n in linked(node)}
    used |= {n for node in nodes.values() for key in ('all_of', 'any_of') for group in walk(node, key) for n in group if isinstance(n, str)}
    # 代码里的 LetterLevel{n} 这样的名字只有前半部分
    named = set(re.findall(r'[\'"](\w+)', sources))
    for name in nodes:
        if name not in used and not {name, name.rstrip('0123456789')} & named:
            problems.append(f'{where[name]}: 没有地方用到 {name}')


def check_spending(nodes, where, problems):
    """只有 PAYS 里的节点能花东西，用户没有选直接购买、铸造或解锁时它们是关着的。商店里按空格等于点「购买」，所以不能按键。"""
    checked = {part for parts, _ in PAYS.values() for part in parts}
    for name, (parts, loop) in PAYS.items():
        if nodes[name].get('enabled') is not False:
            problems.append(f'{name} 要默认关闭')
        if tuple(next(walk(nodes[name], 'all_of'), ())) != parts:
            problems.append(f'{name} 要依次核对 {"、".join(parts)}')
        for other, node in nodes.items():
            if other != loop and name in linked(node):
                problems.append(f'{where[other]}: {other} 不能直接走到 {name}')
            if other != name and any(part in group for group in walk(node, 'all_of') for part in parts):
                problems.append(f'{where[other]}: {other} 不能使用 {name} 核对的内容')
    for loop in sorted({loop for _, loop in PAYS.values()}):
        for name in linked(nodes[loop]):
            node = nodes.get(name, {})
            if name in PAYS or name.startswith('Popup') or not is_input(node):
                continue
            if type_of(node, 'recognition') != 'Custom':
                problems.append(f'{where[name]}: {name} 在 {loop} 中点击，要由 agent 识别')
            if type_of(node, 'action') in KEYS and list(walk(node['action'], 'key')) != [27]:
                problems.append(f'{where[name]}: {name} 在 {loop} 中只能按 Esc')
    for part in checked:
        if set(nodes[part]) - {'desc', 'recognition'}:
            problems.append(f'{where[part]}: {part} 只能用来识别')
    if any(re.search(word, '第七根源') for texts in walk(nodes['__SourcePayTitle'], 'expected') for word in texts):
        problems.append('__SourcePayTitle 不能识别第七根源')
    for name, node in nodes.items():
        used = set(linked(node))
        used |= {n for group in walk(node, 'any_of') for n in group if isinstance(n, str)}
        problems += [f'{where[name]}: {name} 不能使用 {part}' for part in sorted(used & checked)]
        spends = any(SPENDING.search(word) for texts in walk(node, 'expected') for word in texts)
        asks = PAY_STEPS & {step for step in walk(node, 'is') if isinstance(step, str)}
        if (spends or asks) and name not in checked:
            problems.append(f'{where[name]}: {name} 识别的是会花费东西的按钮')
        if where[name] in ('Letters.json', 'Shop.json') and name.startswith(('Letter', 'Inventory', '__Shop')):
            if type_of(node, 'action') in KEYS:
                problems.append(f'{where[name]}: {name} 在商店里按键')


def check_giving(nodes, where, problems):
    """惠赠会交出物品，只能在「惠赠」界面提交，并且只能经过 GIVE_ENTRY 走到那里。"""
    if nodes[GIVE_ENTRY].get('enabled') is not False:
        problems.append(f'{GIVE_ENTRY} 要默认关闭')
    left, seen = [GIVE], {GIVE_ENTRY}
    while left:
        target = left.pop()
        if target in seen:
            continue
        seen.add(target)
        for name, node in nodes.items():
            if target not in linked(node):
                continue
            if name == GIVE_PAGE if target == GIVE else name.startswith(GIVE_ENTRY):
                left.append(name)
            else:
                problems.append(f'{where[name]}: {name} 不能直接走到 {target}')


def check_inputs(options, nodes, problems):
    """界面不拦截填错的内容。int 会原样拼进 JSON，05 让整组选项失效，清空变成 0，所以只留给框架自己读的 max_hit。

    其他数字用 string 传给 agent 检查，清空时 agent 用节点里的默认值，要和界面上显示的一样。
    """
    for name, option in options.items():
        for field in option.get('inputs', []):
            where, default, whole = f'选项 {name} 的 {field["name"]}', field.get('default', ''), field['pipeline_type'] == 'int'
            accepted = [text for text in (default, '05', '') if re.search(field['verify'], text)]
            # 默认是空的，表示必须由用户填写
            if default and default not in accepted:
                problems.append(f'{where} 的默认值不符合 verify')
            if whole and accepted != [default]:
                problems.append(f'{where} 是 int，verify 不能接受 05 和空的内容')
            for node, changes in option['pipeline_override'].items():
                kept = nodes.get(node, {}).get('attach', {})
                for key, value in changes.get('attach', {}).items():
                    if value == f'{{{field["name"]}}}' and (whole or str(kept.get(key)) != default):
                        problems.append(f'{where} 由 agent 读取，要用 string，默认值要和 {node} 的「{key}」一样')


def spending_choices(task, options):
    """任务的哪些选项会打开消耗物品的节点。"""
    left, found = list(task.get('option') or []), []
    while left:
        name = left.pop()
        for case in options.get(name, {}).get('cases', []):
            left += case.get('option', [])
            changed = case.get('pipeline_override', {})
            if any(changed.get(node, {}).get('enabled') for node in PAYS):
                found.append((name, case['name']))
    return found


def reached_actions(nodes, entry):
    """从 entry 开始可能运行的自定义动作。"""
    left, seen = [entry], set()
    while left:
        name = left.pop()
        if name in nodes and name not in seen:
            seen.add(name)
            left += linked(nodes[name])
    return {action for name in seen for action in walk(nodes[name], 'custom_action')}


def check_interface(nodes, problems):
    whole = json.loads((ASSETS / 'interface.json').read_text('utf-8'))
    files = [whole] + [json.loads((ASSETS / f).read_text('utf-8')) for f in whole['import']]
    options = {k: v for f in files for k, v in f.get('option', {}).items()}
    tasks = {t['name'] for f in files for t in f.get('task', [])}
    for f in files:
        for task in f.get('task', []):
            if task['entry'] not in nodes:
                problems.append(f'任务 {task["name"]} 的入口 {task["entry"]} 不存在')
            elif nodes[task['entry']]['desc'] != task['label']:
                problems.append(f'入口 {task["entry"]} 的 desc 要和任务名「{task["label"]}」一样，运行记录用它命名')
            if nodes.get(task['entry']) and not {'action', 'next'} & set(nodes[task['entry']]):
                problems.append(f'任务 {task["name"]} 的入口 {task["entry"]} 什么都不做，却会显示已完成')
        for preset in f.get('preset', []):
            problems += [f'预设 {preset["name"]} 引用了不存在的任务 {t["name"]}' for t in preset['task'] if t['name'] not in tasks]
        problems += [
            f'预设 {preset["name"]} 含有只属于某台电脑的内容' for preset in f.get('preset', []) if PERSONAL.search(json.dumps(preset))
        ]
        # setting 分区和任务一样用 option 列出名字，option 本身的定义是字典
        for used in [*walk(f, 'option'), *walk(f, 'global_option')]:
            if isinstance(used, list):
                problems += [f'引用了不存在的选项 {o}' for o in used if o not in options]
        for override in walk(f, 'pipeline_override'):
            problems += [f'选项覆盖了不存在的节点 {n}' for n in override if n not in nodes]
            problems += [
                f'选项不能修改 {n} 的 {k}' for n, changes in override.items() for k in changes.keys() - {'enabled', 'max_hit', 'attach'}
            ]
    opens = [o for f in files for o in walk(f, 'pipeline_override') if o.keys() & {GIVE, GIVE_PAGE, GIVE_ENTRY}]
    if opens != [c['pipeline_override'] for c in options['ClaimPages']['cases'] if c['name'] == GIVE_ENTRY]:
        problems.append(f'只有「声名」选项能修改 {GIVE_ENTRY} 和提交惠赠物品的节点')
    cases = {name: [c['name'] for c in option.get('cases', [])] for name, option in options.items()}
    # 单选没有写默认值时，界面选中第一项
    first = {name: [] if option.get('type') == 'checkbox' else cases[name][:1] for name, option in options.items()}
    chosen = {(name, case) for name, option in options.items() for case in many(option.get('default_case') or first[name])}
    problems += [f'选项 {name} 的默认值 {case} 不存在' for name, case in sorted(chosen) if case not in cases[name]]
    presets = [t for f in files for preset in f.get('preset', []) for t in preset['task']]
    chosen |= {(name, case) for t in presets for name, picked in t.get('option', {}).items() for case in many(picked)}
    jobs = JOBS.read_text('utf-8')
    modes = re.findall(r"'([^']+)'", re.search(r'\bMODES = \[(.*?)\]', jobs, re.S)[1])
    listed = job_entries(jobs)
    for task in (t for f in files for t in f.get('task', [])):
        entry = listed.get(task['name'], '')
        if bool(ENTERS & reached_actions(nodes, task['entry'])) != ('leaves: true' in entry):
            problems.append(f'{task["name"]} 是否会进入关卡，check.py 的 ENTERS 和 jobs.ts 的 leaves 不一致')
        for option, case in spending_choices(task, options):
            if option not in modes:
                problems.append(f'{task["name"]} 的「{case}」会消耗物品，要把 {option} 写进 jobs.ts 的 MODES，导入工作流时才会改回默认值')
            if f"'{option}'" not in entry or f"'{case}'" not in entry:
                problems.append(f'{task["name"]} 的「{case}」会消耗物品，要在 jobs.ts 的 uses 中写明')
            if not re.search(rf"\babortable: [^,]*'{option}'", entry):
                problems.append(f'{task["name"]} 的「{case}」会消耗物品，要在 jobs.ts 的 abortable 中按 {option} 判断')
            if (option, case) in chosen:
                problems.append(f'{task["name"]} 的「{case}」会消耗物品，不能是默认值，也不能写在预设中')
    # 界面代码中直接写出的任务名和选项内容
    mxu = JOBS.parent.parent
    sources = [*JOBS.parent.glob('*.ts*'), *(mxu / 'new/src').rglob('*.ts*'), *mxu.glob('*.patch')]
    code = '\n'.join(f.read_text('utf-8') for f in sources)
    for option, case in re.findall(r"([A-Z]\w*)(?:'\)|\.caseName)(?: [!=]== |\.includes\()'([^']+)'", code):
        if case not in cases.get(option, []):
            problems.append(f'界面代码中的选项 {option} 没有「{case}」')
    endless = re.findall(r"'([^']+)'", re.search(r'\bENDLESS = \[(.*?)\]', jobs, re.S)[1])
    problems += [f'jobs.ts 的 ENDLESS 中的「{case}」不是选项的内容' for case in endless if not any(case in c for c in cases.values())]
    named = re.findall(r"(?:\brunTool\(|\btaskName [!=]== |\{ name: (?='\w+', about:))'(\w+)'", code)
    problems += [f'界面代码中的 {name} 不是任务' for name in sorted({*listed, *named} - tasks)]
    check_inputs(options, nodes, problems)


def job_entries(text):
    """jobs.ts 里每个任务的那一段，写成一行或几行都可以。"""
    return dict(re.findall(r'^  (\w+): (\{[^\n]*\}|\{.*?\n  \}),$', text.split('JOBS', 1)[1].split('\n};')[0], re.M | re.S))


def reported_results(code):
    """代码里 result(context, 名称) 用到的名称，条件表达式的每一支都算。名称不是直接写出来的算作 None。"""

    def strings(value):
        if isinstance(value, ast.IfExp):
            return strings(value.body) | strings(value.orelse)
        return {value.value if isinstance(value, ast.Constant) and isinstance(value.value, str) else None}

    calls = [n for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'result']
    return set().union(*(strings(call.args[1]) for call in calls if len(call.args) == 2))


def check_results(sources, jobs, problems):
    """agent 报告的结果和 jobs.ts 声明的要一样，否则步骤的条件永远不成立，或者界面显示不出中文。sources 是 {文件名: 代码}。"""
    told = {}
    for name, code in sources.items():
        # 不从 message.py 引入的同名函数不算
        if not re.search(r'^from custom\.message import .*\bresult\b', code, re.M):
            continue
        found = reported_results(code)
        if name not in REPORTERS:
            problems.append(f'{name}.py 报告了结果，要在 check.py 的 REPORTERS 中写明属于哪个任务')
        elif None in found:
            problems.append(f'{name}.py 报告的结果要直接写出名称')
        else:
            told[REPORTERS[name]] = found
    declared = {}
    for task, entry in job_entries(jobs).items():
        if listed := re.search(r'\bresults: \{(.*?)\}', entry, re.S):
            declared[task] = set(re.findall(r"(\w+): '", listed[1]))
    for task in sorted(told.keys() | declared.keys()):
        agent, front = told.get(task, set()), declared.get(task, set())
        problems += [f'{task} 的结果 {name} 没有写在 jobs.ts 的 results 中' for name in sorted(agent - front)]
        problems += [f'jobs.ts 中 {task} 的结果 {name}，agent 不会报告' for name in sorted(front - agent)]
        problems += [f'{task} 的结果不能叫 {name}' for name in sorted((agent | front) & OUTCOMES)]


def check_schema(tools, problems):
    from jsonschema import Draft7Validator
    from referencing import Registry, Resource

    schemas = {p.name: json.loads(p.read_text('utf-8')) for p in tools.glob('*.schema.json')}
    registry = Registry().with_resources([(ref, Resource.from_contents(s)) for name, s in schemas.items() for ref in (name, f'./{name}')])
    wanted = [(f, 'pipeline.schema.json') for f in (BASE / 'pipeline').rglob('*.json')]
    wanted += [(ASSETS / 'interface.json', 'interface.schema.json')]
    wanted += [(f, 'interface_import.schema.json') for f in (ASSETS / 'tasks').glob('*.json')]
    for file, schema in wanted:
        for error in Draft7Validator(schemas[schema], registry=registry).iter_errors(json.loads(file.read_text('utf-8'))):
            problems.append(f'{file.name}: {"/".join(map(str, error.path))}: {error.message[:200]}')


def read_sources():
    root = ASSETS.parent
    files = [*(ASSETS / 'tasks').glob('*.json'), *(f for d in ('agent', 'src') for f in (root / d).rglob('*.py'))]
    return '\n'.join(f.read_text('utf-8') for f in files)


def main():
    problems = []
    nodes, where = load(problems)
    check_nodes(nodes, where, problems)
    check_guard(nodes, where, problems)
    check_limits(nodes, where, problems)
    check_reached(nodes, where, read_sources(), problems)
    check_spending(nodes, where, problems)
    check_giving(nodes, where, problems)
    check_interface(nodes, problems)
    check_results({f.stem: f.read_text('utf-8') for f in REGISTER.parent.glob('*.py')}, JOBS.read_text('utf-8'), problems)
    if len(sys.argv) > 1:
        check_schema(Path(sys.argv[1]), problems)
    print('\n'.join(problems) or f'{len(nodes)} 个节点，没有问题')
    return bool(problems)


if __name__ == '__main__':
    sys.exit(main())
