"""按界面上的设置决定打哪个关卡，打完后说清楚结果。"""

from dataclasses import dataclass

from src.nav import Letter, Mission, NavError, Nightbook, NoLetters, NoSuchEntry, NotOffered
from src.nav import screens as S
from src.nav import text_zh as T
from src.run.loop import Job, JobStopped, RunLost, UnsupportedMission, outcome_text

HOLD, EXPLORE, LETTERS = "委托 扼守", "委托 探险", "委托密函"
MODE = '扼守/无尽'
MISSIONS = {HOLD: MODE, EXPLORE: '探险/无尽'}
KEEP = '不改'
ANY_COLUMN = '任意'
LETTER_MODES = {'任意': T.ENDLESS, '扼守': MODE, '探险': '探险/无尽'}


class Failed(Exception):
    """这件事没做成，原因直接给用户看。"""


class Unplayable(Failed):
    """这个关卡不存在或者还不会打，一局都没开始。why 是原因，不带怎么办。"""

    def __init__(self, why, advice):
        super().__init__(f'{why}。{advice}')
        self.why = why


class Lost(Failed):
    """打输了一局。"""


@dataclass
class Played:
    note: str = ''
    # 当前没有要打的委托，或者密函用完了，一局都没打
    skipped: bool = False
    letters_left: bool = True
    # 打过至少一轮的局数，中途放弃的也算，每一轮都要用掉密函
    spent: int = 1
    rounds: int = 0


def job_from(settings):
    level = int(str(settings.get("等级", S.LEVELS[1])).replace("Lv.", ""))
    source = settings.get("来源")
    element = None
    if source in MISSIONS:
        target = Mission(MISSIONS[source], lv=level)
        element = settings.get("敌人属性", KEEP)
        element = None if element == KEEP else element
    elif source == LETTERS:
        column = settings.get("密函", T.LETTER_COLUMNS[0])
        target = Letter(LETTER_MODES.get(settings.get("密函委托"), T.ENDLESS), column=None if column == ANY_COLUMN else column)
    else:
        target = Nightbook(level, settings.get("关卡") or settings.get("第几个", 1) - 1)
    return Job(target, rounds=settings.get("每局轮次", 3), runs=settings.get("刷几次", 0), element=element)


def not_offered(e):
    """要找什么、现在有什么。offered 只看一栏时是委托名的列表，看所有栏时是 {栏: 委托名的列表}，没有密函的栏是 None。"""
    kind = "扼守或探险委托" if e.mode == T.ENDLESS else f"「{e.mode.removesuffix(T.ENDLESS)}」委托"
    listed = lambda names: '、'.join(names) or '未识别到委托'
    offered, note = e.offered, ''
    if isinstance(offered, dict):
        empty = [column for column, names in offered.items() if names is None]
        offered = [f"{column}（{listed(names)}）" for column, names in offered.items() if names is not None]
        note = f"。未持有{'、'.join(empty)}密函" if empty else ''
    where = f"「{e.column}」密函中" if e.column else ''
    return f"{where}没有找到{kind}。当前提供：{listed(offered)}{note}"


def play(loop):
    """跑完 loop，返回 Played；打不下去时抛 Failed。"""
    where = f'{loop.job.target}'
    try:
        loop.run()
    except NotOffered as e:
        return Played(not_offered(e), skipped=True)
    except NoLetters as e:
        if not any(rounds for _, rounds in loop.runs):
            return Played(f'{e}', skipped=True, letters_left=False)
    except (NoSuchEntry, UnsupportedMission) as e:
        if loop.runs:
            # 已经打过几局，换别的关卡会从头数局数
            reason = "没有找到该关卡" if isinstance(e, NoSuchEntry) else "无法识别委托类型"
            raise Failed(f"{where}：{outcome_text(loop.runs)}。下一局未能开始，{reason}") from e
        if isinstance(e, NoSuchEntry):
            raise Unplayable(f"{e}", "请修改「关卡序号」") from e
        why = f"{where}{f'是「{e.mode}」' if e.mode else '的类型未知'}，暂不支持"
        raise Unplayable(why, "请修改「关卡序号」，选择扼守、驱离、驱逐、避险或探险关卡") from e
    except RunLost as e:
        raise Lost(f"{where}：{e}") from e
    except JobStopped as e:
        raise Failed(f"{where}：{e}") from e
    except NavError as e:
        raise Failed(f"{e}") from e
    fought = [rounds for _, rounds in loop.runs if rounds]
    return Played(outcome_text(loop.runs), spent=len(fought), rounds=sum(fought))
