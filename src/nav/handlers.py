"""无论在路线的哪一步出现都要单独处理的界面：局内、开始界面、委托页的过渡状态。

局内的规则保证路上遇到正在进行的一局时，在第一个不损失奖励的时机离开：轮次弹窗撤离、
结算界面退出，或者在本局还没有任何奖励时放弃。放弃要等局内菜单上看到「无奖励」才确认。
"""

from src.nav import graph
from src.nav import screens as S
from src.nav import text_zh as T
from src.nav.graph import NavError, NotOffered, WrongMission

# 局内一直等不到弹窗或结算时，最多等这么多次（每次约 0.4 秒加一次识别）
MAX_RUN_WAITS = 400
TELL_AFTER = 5
# 启动时停在登录这一步超过这么多次，多半是要手动输入账号
MAX_LOGIN_WAITS = 150
# 开始界面左侧条目的点击位置
TIER_X = 0.08
SPLASH_CLOSE = (0.844, 0.24)
NOTICE_CLOSE = (0.973, 0.037)
MENU_BACK = (0.02, 0.025)
LETTER_ENTRY_X = 0.05


def start_matches(info, goal):
    """开始界面是否就是目标。等级不对但界面上有目标等级可选时返回 None。"""
    if goal['via'] and info['via'] and goal['via'] != info['via']:
        return False
    if goal['mode'] and not (info['mode'] and goal['mode'] in info['mode']):
        return False
    if goal['lv'] and info['lv'] != goal['lv']:
        return None if any(t['lv'] == goal['lv'] for t in info['tiers']) else False
    return True


def wait_in_run(nav):
    nav.state['run_waits'] = nav.state.get('run_waits', 0) + 1
    nav.state['playing'] = nav.state.get('playing', 0) + 1
    if nav.state['playing'] == TELL_AFTER:
        nav.tell('仍在关卡中，将在本轮或本局结束后退出，以保留奖励。如不需要奖励，可手动退出')
    if nav.state['run_waits'] < MAX_RUN_WAITS:
        return None
    raise NavError('等待轮次弹窗或结算界面超时，未自动放弃本局。请手动结束本局后重试。')


@graph.handler('round_dialog')
def on_round_dialog(nav, scr, info):
    nav.state['playing'] = 0
    nav.log('  撤离（自动轮次：%d/%d）' % info['auto'] if info['auto'] else '  撤离')
    nav.click(info['retreat'])
    return False


@graph.handler('result')
def on_result(nav, scr, info):
    nav.log('  退出结算界面')
    nav.state['loading'] = True
    nav.b.key('esc')
    return False


@graph.handler('challenge_result')
def on_challenge_result(nav, scr, info):
    if not info['back']:
        return None
    nav.log('  退出挑战结算页')
    nav.click(info['back'])
    return False


@graph.handler('exit_confirm')
def on_exit_confirm(nav, scr, info):
    if nav.state.get('giving_up') and nav.state.get('no_reward_seen') and info['confirm']:
        nav.log('  本局尚未获得奖励，确认结束挑战')
        nav.click(info['confirm'])
        nav.state.update(giving_up=False, no_reward_seen=False, loading=True)
        return False
    nav.log('  取消退出，继续挑战')
    if info['cancel']:
        nav.click(info['cancel'])
    else:
        nav.b.key('esc')
    return False


@graph.handler('dungeon_menu')
def on_dungeon_menu(nav, scr, info):
    if nav.state.get('giving_up') and info['nothing_earned']:
        nav.log('  本局尚未获得奖励，选择「放弃挑战」')
        nav.state['no_reward_seen'] = True
        nav.click(info['give_up'])
        return False
    if nav.state.get('giving_up'):
        nav.log('  本局已获得奖励，等待本轮结束')
    nav.state['giving_up'] = False
    nav.log('  选择「继续游戏」')
    nav.click(info['resume'])
    return False


@graph.handler('dungeon')
def on_dungeon(nav, scr, info):
    # 还在走向目标点说明第一波没开始，放弃不损失什么；局内菜单的「无奖励」会再确认一次
    if info.get('to_objective'):
        nav.log('  战斗尚未开始，打开局内菜单（当前轮次：%s）' % (info['round'] if info.get('round') is not None else '未知'))
        nav.state['giving_up'] = True
        nav.b.key('esc')
        return False
    if info.get('mode') and not nav.state.get('menu_checked'):
        # 驱离这类关卡看不出打到哪了，打开局内菜单看一眼：「无奖励」就离开，否则等它打完
        nav.log('  「%s」：在局内菜单中查看本局奖励' % info['mode'])
        nav.state.update(giving_up=True, menu_checked=True)
        nav.b.key('esc')
        return False
    return wait_in_run(nav)


@graph.handler('blank_close')
def on_blank_close(nav, scr, info):
    nav.log('  点击空白处关闭领奖弹窗')
    nav.b.click(*S.BLANK_SPOT)
    return False


@graph.handler('splash')
def on_splash(nav, scr, info):
    # 不点「前往」，那会进活动页；Esc 没关掉就点右上角的叉
    nav.state['splash_tries'] = nav.state.get('splash_tries', 0) + 1
    if nav.state['splash_tries'] % 2:
        nav.log('  关闭登录后的活动轮播')
        nav.b.key('esc')
    else:
        nav.b.click(*SPLASH_CLOSE)
    return False


@graph.handler('notice')
def on_notice(nav, scr, info):
    nav.state['notice_tries'] = nav.state.get('notice_tries', 0) + 1
    if nav.state['notice_tries'] % 2:
        nav.log('  关闭登录公告')
        nav.b.key('esc')
    else:
        nav.b.click(*NOTICE_CLOSE)
    return False


@graph.handler('manual_popup')
@graph.handler('letter_popup')
def on_manual_popup(nav, scr, info):
    if info.get('before_run'):
        nav.log('  关闭挑战开始前的选择弹窗')
        nav.b.key('esc')
        return False
    return wait_in_run(nav)


@graph.handler('unknown')
def on_unknown(nav, scr, info):
    if nav.state.get('loading') and nav.state.get('run_waits', 0) < MAX_RUN_WAITS:
        # 退出副本后的加载画面只有插图和提示，认不出是正常的
        nav.state['run_waits'] = nav.state.get('run_waits', 0) + 1
        return None
    return on_other_menu(nav, scr, info)


@graph.handler('other_menu')
def on_other_menu(nav, scr, info):
    # 多半是还在淡入的界面，先等一下再退
    if nav.wait(2) is None:
        return None
    # 协会任务这类页面按 Esc 不会退，换着点左上角的返回箭头
    nav.state['menu_tries'] = nav.state.get('menu_tries', 0) + 1
    if nav.state['menu_tries'] % 2:
        nav.b.key('esc')
    else:
        nav.b.click(*MENU_BACK)
    return False


@graph.handler('boot')
def on_boot(nav, scr, info):
    # 启动画面之间的黑屏和进游戏前的加载画面都认不出，要等，不能按 Esc
    nav.state['loading'] = True
    if info['login']:
        if nav.sign_in:
            nav.sign_in()
            return False
        nav.state['login_waits'] = nav.state.get('login_waits', 0) + 1
        if nav.state['login_waits'] > MAX_LOGIN_WAITS:
            raise NavError('等待登录超时，请手动登录游戏。')
    return None


@graph.handler('title')
def on_title(nav, scr, info):
    nav.log('  点击进入游戏')
    nav.state['loading'] = True
    nav.click(info['enter'])
    return False


@graph.handler('boot_dialog')
def on_boot_dialog(nav, scr, info):
    # 启动时的弹窗（下载更新、网络错误……）不替用户做决定
    # 弹窗里可能有账号信息，内容只写进本机的运行记录
    nav.log('  启动时的弹窗：%s' % info['text'])
    raise NavError('请手动处理游戏启动时的弹窗')


@graph.handler('commission')
def on_commission(nav, scr, info):
    if info['tab'] is None:
        # 页签还在动画中，或者鼠标停在某个页签上把它变成了金色
        if nav.wait(3) is None:
            if nav.unsure == 2:
                nav.b.park()
            return None
    return NotImplemented


@graph.handler('start')
def on_start(nav, scr, info):
    if info['via'] is None and info['mode'] is None and nav.wait(4) is None:
        return None
    g = nav.goal
    if g['screen'] != 'start':
        return NotImplemented
    if g['via'] == T.TABS[2] and info['via'] == T.TABS[2]:
        return pick_letter_entry(nav, info)
    entered = nav.state.get('entered_row')
    ok = start_matches(info, g)
    if entered and g['mode'] and info['mode'] and g['mode'] not in info['mode']:
        raise WrongMission(info['mode'], g['mode'])
    if g['via'] == T.TABS[1] and entered is None:
        # 同一个副本可能出现在好几行里，只有从目标行进来的才算
        ok = False
    if ok:
        return True
    same_dungeon = (not g['via'] or info['via'] == g['via']) and (not g['mode'] or (info['mode'] and g['mode'] in info['mode']))
    if same_dungeon and g['lv'] and len(info['tiers']) > 1 and not any(t['lv'] == g['lv'] for t in info['tiers']):
        raise NavError(
            '「%s」不支持 Lv.%d，请选择以下等级：%s'
            % (info['mode'] or '当前关卡', g['lv'], '、'.join('Lv.%d' % t['lv'] for t in info['tiers']))
        )
    if ok is None:
        t = next(t for t in info['tiers'] if t['lv'] == g['lv'])
        nav.log('  选择 Lv.%d' % g['lv'])
        nav.b.click(TIER_X, t['y'])
        return False
    nav.state['entered_row'] = None
    nav.b.key('esc')
    return False


def pick_letter_entry(nav, info):
    """委托密函的开始界面左侧列着这一栏的几个委托，选中目标那个。"""
    g = nav.goal
    if g['column'] and info['column'] and g['column'] not in info['column']:
        nav.log('  当前栏位「%s」与所选栏位不符，返回重新选择' % info['column'])
        nav.b.key('esc')
        return False
    if info['mode'] and g['mode'] in info['mode']:
        return True
    entry = next((e for e in info['entries'] if g['mode'] in e['mode']), None)
    if entry is None:
        if g['column']:
            raise NotOffered(info['column'], g['mode'], [e['mode'] for e in info['entries']])
        nav.log('  %s未找到「%s」委托' % ('「%s」栏' % info['column'] if info['column'] else '当前栏位', g['mode'].lstrip('/')))
        nav.b.key('esc')
        return False
    nav.log('  选择委托「%s」' % entry['mode'])
    nav.b.click(LETTER_ENTRY_X, entry['y'])
    return False


@graph.handler('letters_refreshed')
def on_letters_refreshed(nav, scr, info):
    if not info['confirm']:
        return None
    nav.log('  关闭委托密函刷新提示')
    nav.click(info['confirm'])
    return False
