"""界面判据与点击坐标的唯一出处，坐标以 1600x900 为基准。

判据只回答"我在哪个界面"，命中后点哪里一律用 COORD 里的固定坐标。
"""

REF_WIDTH = 1600
REF_HEIGHT = 900


class Ui:
    """界面判据 label 名。"""

    START_SCREEN_START = 'start_screen_start_btn'
    START_SCREEN_START_2 = 'start_screen_start_btn2'
    MANUAL_SELECT_NOT_USE = 'manual_select_not_use'
    ACTION_DIALOG_RETREAT = 'action_dialog_retreat'
    ACTION_DIALOG_CONTINUE = 'action_dialog_continue'
    ACTION_DIALOG_CONTINUE_2 = 'action_dialog_continue2'
    LETTER_SELECT_NOT_USE = 'letter_select_not_use'
    LETTER_REWARD_CONFIRM = 'letter_reward_confirm'
    ESC_MENU_SETTINGS = 'esc_menu_settings'
    RESET_CONFIRM_OK = 'reset_confirm_ok'
    RESULT_AGAIN_BTN = 'result_again_btn'


# label -> (搜索框 (x0,y0,x1,y1), 判据界面名, 说明)
# 搜索框覆盖该判据在所有应命中截图上的实测位置（含内容多一行导致的整体位移）。
DISCRIMINATORS = {
    Ui.START_SCREEN_START: (
        (1262, 780, 1322, 850),
        'start_screen',
        '开始/选择密函 按钮左侧 ◯ 图标 -> 开始界面（6 个入口共用，含"多一行内容"的 10px 下移）',
    ),
    Ui.START_SCREEN_START_2: (
        (948, 781, 996, 837),
        'start_screen',
        '另一套开始界面布局的 ◯ 图标（x963,y796）-> 开始界面；图标与 START_SCREEN_START 同一个，只是位置不同',
    ),
    Ui.MANUAL_SELECT_NOT_USE: (
        (497, 362, 590, 456),
        'manual_select',
        '委托手册弹窗第 1 槽 ⊘ 图标 -> 委托手册弹窗（双按钮/单按钮两套布局都有）',
    ),
    Ui.ACTION_DIALOG_RETREAT: ((486, 592, 560, 645), 'action_dialog', '「撤离」绿色门形图标 -> 行动抉择弹窗（3 个模式共用同一布局）'),
    Ui.ACTION_DIALOG_CONTINUE: (
        (998, 594, 1075, 650),
        'action_dialog',
        '「继续挑战」金色 ◯ 图标 -> 行动抉择弹窗（常规布局：探险 / 扼守 / 密函）',
    ),
    Ui.ACTION_DIALOG_CONTINUE_2: (
        (999, 535, 1073, 588),
        'action_dialog',
        '「继续挑战」金色 ◯ 图标 -> 行动抉择弹窗（灾厄模式那套，比常规布局上移 59px；单独一条标注方便版本更新后核对 UI 变化）',
    ),
    Ui.LETTER_SELECT_NOT_USE: ((720, 340, 810, 465), 'letter_select', '卡牌矩阵第 1 格 ⊘ 图标 -> 密函选择（两套布局位置相同，是主判据）'),
    Ui.LETTER_REWARD_CONFIRM: ((665, 720, 730, 775), 'letter_reward', '「确认选择」按钮左侧 ◯ 图标 -> 密函奖励'),
    Ui.ESC_MENU_SETTINGS: ((1129, 780, 1215, 850), 'esc_menu', '「设置」齿轮图标 -> 局内 ESC 菜单（右下 4 按钮之一）'),
    Ui.RESET_CONFIRM_OK: ((815, 495, 875, 560), 'reset_confirm', '「确定」按钮左侧金色 ◯ 图标 -> 重置位置二次确认弹窗'),
    Ui.RESULT_AGAIN_BTN: ((1027, 769, 1099, 835), 'result', '「再次进行」按钮左侧金色环形图标 -> 任务结算（5 张结算界面位置一致）'),
}


class SCREEN_BOX:
    """非判据用途的搜索框：(原始宽, 原始高, x0, y0, x1, y1, hcenter)。

    hcenter 为 True 时右侧的元素从右边缘量边距，只在画面不是 16:9 时有区别。
    """

    SERUM_ICON = (1600, 900, 18, 322, 68, 394, True)
    ULTIMATE_KEY_ICON = (1600, 900, 1404, 810, 1474, 858, True)
    # 左上角目标栏的菱形，金色是未开战，红色是已开战
    SYR_HUD_MARKER = (1600, 900, 45, 273, 51, 286, True)
    HEALTH_BAR = (2560, 1440, 91, 498, 303, 525, True)
    MAZE_MECH_RETRY_A = (2560, 1440, 2287, 1006, 2414, 1132, True)
    MAZE_MECH_RETRY_B = (3840, 2160, 3367, 1632, 3548, 1811, True)
    ROGUE_DIALOG = (2560, 1440, 1504, 854, 1555, 1224, True)
    ROGUE_SPACE_TEXT = (2560, 1440, 2092, 1380, 2183, 1418, True)
    ROULETTE_SPACE_TEXT = (2560, 1440, 1878, 736, 1963, 769, True)


# 密函奖励的两组区域（1600x900 基准），下标顺序都对应第 1/2/3 个奖励：
#   REWARD_COUNT_BOX    「持有数：N」的 OCR 区域
#   REWARD_SELECTED_BOX 「选中指示器 ✔」的搜索区域（判断点击有没有生效）
# 点击位置不在这里，仍是 COORD.LETTER_REWARD_CARD_*。
REWARD_COUNT_BOX = (
    (512, 580, 636, 606),
    (743, 579, 864, 607),
    (971, 579, 1096, 606),
)

REWARD_SELECTED_BOX = (
    (542, 610, 610, 651),
    (779, 606, 833, 652),
    (1005, 607, 1065, 653),
)


class COORD:
    """点击坐标（1600x900 基准）。判据负责"认界面"，这里负责"点哪里"。"""

    START_SCREEN_BTN = (1291, 820)

    # ---- 委托手册弹窗 ----
    MANUAL_NOT_USE = (544, 394)
    MANUAL_ITEM = {
        '100%': (674, 394),
        '200%': (804, 394),
        '800%': (934, 394),
        '2000%': (1064, 394),
    }
    MANUAL_CONFIRM = (925, 609)  # 双按钮版 [Space] 开始挑战
    MANUAL_CONFIRM_NEXT = (759, 611)  # 单按钮版 [Space] 确认选择（局内继续轮次）

    ACTION_RETREAT = (515, 619)
    RESULT_AGAIN = (1122, 796)
    ESC_SETTINGS = (1170, 814)

    # ---- 密函选择 ----
    # 第 1 格固定是「不使用」，第一个可选的密函在第 2 格
    LETTER_FIRST = (825, 365, 880, 418)
    # 有的密函排在前面，张数写在卡片底部的黑条上；没有的没有黑条
    LETTER_STEP, LETTERS_IN_ROW = 93, 8
    LETTER_COUNT = (820, 424, 885, 442)
    # 左边转盘中间写着选中的「密函：伊薇」
    LETTER_NAME = (270, 505, 490, 565)
    LETTER_CONFIRM = (1292, 583)
    LETTER_INGAME_CONFIRM = (1108, 580)

    # 选奖励要点 REWARD_COUNT_BOX；点卡片中间的图案只会弹出物品详情
    LETTER_REWARD_CONFIRM = (808, 755)
