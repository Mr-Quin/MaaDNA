"""中止步骤后立即离开关卡，不等到不损失奖励的时候。已经获得的奖励，游戏在退出时照常结算。"""

from src.dna_ui.Defs import COORD
from src.nav import NavError, World
from src.nav import screens as S
from src.run.mission import LETTER_REWARD_DEFAULT, LETTER_REWARD_WAIT_USER, MissionStuck

TRIES = 5
# 放弃或撤离后，加载到下一个界面最多等这么久
LEAVE_WAIT = 45
REWARD = '密函奖励偏好'


def quit_run(nav, mission):
    """mission 的设置里不能有委托手册，否则关闭两轮之间的弹窗时会用掉一本。"""
    if mission.settings.get(REWARD) == LETTER_REWARD_WAIT_USER:
        mission.settings[REWARD] = LETTER_REWARD_DEFAULT
    why = '请在游戏中手动退出'
    for _ in range(TRIES):
        try:
            if not step(nav, mission):
                return nav.go(World())
        except MissionStuck as e:
            # 结算弹窗几秒后会自己关闭，重新识别画面再试
            why = e
    raise NavError(f'未能退出关卡：{why}')


def step(nav, mission):
    """处理当前画面。已经不在关卡中，或者是交给导航退出的界面时返回 False。"""
    # 这个窗口上的「确认选择」和开始界面的一样，只能靠图标区分
    if mission.letter_reward_popup():
        reward(mission)
        return True
    state = nav.where()
    screen, info = state.screen, state.info
    if screen in S.POPUPS and info.get('before_run') or screen == 'result':
        return False
    if screen == 'letter_popup':
        mission.confirm_letter(-1, True)
    elif screen == 'manual_popup':
        # 可能刚选中了一本，还没有确认
        mission.tap(*COORD.MANUAL_NOT_USE)
        mission.drop_rate(between_rounds=True)
    elif screen == 'exit_confirm' and info['confirm']:
        confirm = info['confirm']
        press = lambda: nav.tap(confirm['x'], confirm['y'])
        mission.must(lambda: nav.where().screen != 'exit_confirm', '结束挑战确认弹窗未关闭', act=press)
        gone(nav, mission)
    elif screen == 'round_dialog':
        mission.retreat()
        gone(nav, mission)
    elif screen in ('dungeon', 'dungeon_menu'):
        mission.give_up()
        gone(nav, mission)
    else:
        return state.in_run
    return True


def reward(mission):
    try:
        mission.letter_reward()
    except MissionStuck:
        if mission.settings.get(REWARD, LETTER_REWARD_DEFAULT) == LETTER_REWARD_DEFAULT:
            raise
        mission.log('未能按偏好选择密函奖励，改用默认选择')
        mission.settings[REWARD] = LETTER_REWARD_DEFAULT


def gone(nav, mission):
    def left():
        state = nav.where()
        return state.screen == 'result' or state.screen != 'unknown' and not state.in_run

    # 每次都识别整个画面，连着读会占满一个核
    mission.until(left, LEAVE_WAIT, act=lambda: mission.dev.sleep(0.5))
