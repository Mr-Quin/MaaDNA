"""打关卡：从任意界面走进关卡、打完若干局。整件事由 src 里的 RunLoop 管，局数只在那里数。"""

import functools
import json
import os
import time
import traceback

from maa.custom_action import CustomAction
from steps import trace

from custom.message import progress, result, say
from custom.screen import failed, halt
from custom.settings import attach, names_in
from device import ContextDevice, Stopped
from src.device.anticheat import AntiCheat
from src.device.maa import DeviceError, code
from src.inventory.catalog import letter_among
from src.inventory.needs import rank
from src.inventory.store import Store
from src.nav import Nav, NavError, World
from src.nav import text_zh as T
from src.run.bindings import keys_from_game
from src.run.job import ANY_COLUMN, Failed, Played, job_from, play
from src.run.leave import REWARD, quit_run
from src.run.loop import RunLoop
from src.run.mission import MissionControl
from src.run.observe import Observer
from src.run.skills import Skills

# 界面在这个节点的 attach 里写全局设置
SETTINGS = 'AgentSettings'
# 委托密函里没有要找的委托时怎么办，第三种是「一直等待」
END, ONCE = '结束任务', '等到下次刷新'
# 委托密函里先用哪种密函，第三种是「游戏内顺序」
UNFINISHED, NAMED, ONLY = '未满级优先', '指定名称优先', '仅使用指定名称'


def reported(run):
    """出错时在界面上说明原因并让节点失败。异常传回框架只会变成一条没有说明的失败。"""

    @functools.wraps(run)
    def wrapped(self, context, argv):
        try:
            return run(self, context, argv)
        except Stopped:
            return False
        except AntiCheat:
            halt.now(context)
        except (Failed, NavError, DeviceError) as e:
            trace.log(traceback.format_exc())
            failed(context, f'{e}')
        except Exception:
            trace.log(traceback.format_exc())
            failed(context, '程序内部错误，任务已停止。请将运行记录反馈给开发者，分享前先遮挡个人信息')
        return False

    return wrapped


class CheckSettings(CustomAction):
    """开始前检查 nodes 里各节点的设置，免得进了关卡、用掉门票才发现填错。

    goal 是 {节点: 单位}，目标写在哪个节点里，用来显示进度。
    """

    @reported
    def run(self, context, argv):
        want = json.loads(argv.custom_action_param)
        checked = {node: attach(context, node) for node in want['nodes']}
        for node, unit in want.get('goal', {}).items():
            progress(context, [(0, checked[node][unit + '数'] or None, unit)])
        return True


class LeaveRun(CustomAction):
    """还在一局里时，等到不损失奖励的时候离开，回到大世界。"""

    def __init__(self, data):
        super().__init__()
        self.data = data

    @reported
    def run(self, context, argv):
        navigator(context, ContextDevice(context, trace.log), self.data).go(World())
        return True


class QuitRun(LeaveRun):
    """立即离开当前关卡，回到大世界。用在中止步骤以后。"""

    @reported
    def run(self, context, argv):
        dev = ContextDevice(context, trace.log)
        settings = {REWARD: attach(context, SETTINGS).get(REWARD)}
        # 不允许使用任何密函，这样关闭窗口前会确认选中的是「不使用」
        control = MissionControl(dev, settings, only=lambda name: False, log=dev.log)
        quit_run(navigator(context, dev, self.data), control)
        return True


def navigator(context, dev, data):
    folder = os.path.join(data, 'config')
    os.makedirs(folder, exist_ok=True)
    return Nav(
        dev,
        log=dev.log,
        cache_path=os.path.join(folder, 'nav_cache.json'),
        tell=lambda text: say(context, text),
        sign_in=lambda: sign_in(context, dev),
    )


def sign_in(context, dev):
    """提醒用户登录并等到进入大世界，由流水线完成。"""
    ended = context.run_task('SceneAnyEnterWorld')
    # 用户停止任务时 run_task 也会正常返回
    dev.check_running()
    if not (ended and ended.status.succeeded):
        raise NavError('未能进入游戏，请手动登录后重新运行任务')


class PlayMission(CustomAction):
    """打若干局。设置写在节点的 attach 里，名字见 src/run/job.py。跳过也算成功。"""

    def __init__(self, data):
        super().__init__()
        self.data = data

    @reported
    def run(self, context, argv):
        try:
            session, settings = Session(context, self.data), attach(context, argv.node_name)
            return self.play(session, settings)
        finally:
            context.tasker.clear_cache()

    def play(self, session, settings):
        result = session.call(settings)
        say(session.context, result.note)
        return True


class PlayLetters(PlayMission):
    """一局一局地打委托密函，直到打够局数或者密函用完。

    没有要找的委托时可以等到整点刷新再看，见「没有委托时」。
    """

    def play(self, session, settings):
        most, patience = settings.pop('最多局数'), settings.pop('没有委托时')
        session.most = most
        use, names = settings.pop('使用密函'), names_in(settings.pop('名称'))
        session.letter_rank = self.order(session, use, names)
        columns = [settings.get('密函')]
        if use == ONLY:
            session.letter_only = only(names)
            # 有合适委托的那一栏里不一定有指定的密函，要逐栏看
            columns = list(T.LETTER_COLUMNS) if columns == [ANY_COLUMN] else columns
        done, waited = 0, False
        # 下面每局都会报一次总数
        session.quiet = ('run1-done',)
        while done < most:
            played = self.first(session, settings, columns, done)
            if not played.skipped:
                done, waited = done + max(1, played.spent), False
                say(session.context, f'委托密函：已挑战 {done}/{most} 局，本局 {played.rounds} 轮')
                progress(session.context, [(done, most, '局')])
                continue
            if not played.letters_left or patience == END or (patience == ONCE and waited):
                say(session.context, f'{played.note}。任务结束，共挑战 {done} 局')
                result(session.context, 'no_mission' if played.letters_left else 'no_letters')
                return True
            wait_for_refresh(session, played.note, done, most)
            waited = True
        return True

    def first(self, session, settings, columns, done):
        """依次在各栏里打一局，打成一局就停。没有密函可用的栏从 columns 里去掉，以后不再看。"""
        tried = []
        for column in list(columns):
            tried.append(played := session.call({**settings, '密函': column, '刷几次': 1}, before=done))
            if not played.skipped:
                return played
            if not played.letters_left:
                columns.remove(column)
        return Played('。'.join(r.note for r in tried), skipped=True, letters_left=any(r.letters_left for r in tried))

    def order(self, session, use, names):
        """给 MissionControl 排密函先后的函数，按游戏里的顺序时为 None。"""
        if use in (NAMED, ONLY):
            if not names:
                raise Failed('请先展开「使用密函」，在「名称」中填写角色或武器的名称')

            def place(name):
                found = letter_among(name, names)
                return len(names) if found in (None, -1) else found

            return place
        if use == UNFINISHED:
            store = Store(os.path.join(self.data, 'inventory', 'inventory.json'))
            items = store.items('characters') | store.items('weapons')
            if items:
                return lambda name: rank(name, items)
            say(session.context, '还没有持有清单，本次按游戏内顺序使用密函。请先运行「更新密函清单」')
        return None


def only(names):
    """只能用这些密函。认不出是哪一种的返回 None。"""
    return lambda name: None if (n := letter_among(name, names)) is None else n >= 0


def until_refresh(now=None):
    """到下一次整点刷新还有多少秒。多等一分钟，避开刚刷新时的提示。"""
    return 3660 - (time.time() if now is None else now) % 3600


def wait_for_refresh(session, note, done, most):
    until = time.time() + until_refresh()
    say(session.context, f'{note}。将在 {time.strftime("%H:%M", time.localtime(until))} 再次检查')
    session.nav.go(World())
    progress(session.context, [(done, most, '局')], until)
    session.dev.sleep(until - time.time())
    progress(session.context, [(done, most, '局')])


class Session:
    """一次任务里打关卡要用的东西，几局之间共用。"""

    def __init__(self, context, data):
        self.context, self.common = context, attach(context, SETTINGS)
        # 这些检查点只写进运行记录
        self.quiet = ()
        self.letter_rank, self.letters, self.letter_only = None, [], None
        # 分几次打时，一共要打几局
        self.most = None
        self.dev = ContextDevice(context, trace.log)
        self.nav = navigator(context, self.dev, data)
        self.keys = keys_from_game(self.dev.window.exe_path())
        for key in self.keys.values():
            try:
                code(key)
            except ValueError:
                raise Failed(f'不支持游戏中设置的按键「{key}」，请在游戏设置中改为键盘按键') from None

    def call(self, settings, before=0):
        """before 是前面分几次已经打完的局数，记录里接着往下数。"""
        chosen = {**self.common, **settings}
        job = job_from(chosen)
        self.dev.log(f'导航到 {job.target}')
        return play(self.loop(job, chosen, before))

    def ask(self, text):
        say(self.context, text, display=['log', 'notification'])

    def checkpoint(self, slug, text):
        if slug in self.quiet:
            self.dev.log(text)
        else:
            say(self.context, text)
        # 每次读文字框架都留一份结果，打很多局时会一直涨
        self.context.tasker.clear_cache()

    def loop(self, job, chosen, before=0):
        most = self.most or job.runs or None

        def tell(runs, rounds, whole):
            now = [] if runs == most else [(rounds, whole, '轮')]
            progress(self.context, [(runs, most, '局'), *now])

        dev, common, keys = self.dev, self.common, self.keys
        return RunLoop(
            self.nav,
            job,
            observer=Observer(dev),
            mission=MissionControl(
                dev,
                common,
                log=dev.log,
                ask=self.ask,
                tell=lambda text: say(self.context, text),
                letter_rank=self.letter_rank,
                letters=self.letters,
                only=self.letter_only,
            ),
            skills=Skills(dev, common, keys, time.time),
            keys=keys,
            stops=(Stopped,),
            settings=chosen,
            checkpoint=self.checkpoint,
            progress=tell,
            before=before,
        )
