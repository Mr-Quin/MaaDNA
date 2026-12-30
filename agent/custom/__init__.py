import functools
import traceback

from steps import trace

from custom import assist, claim, collect, farm, forge, goal, inventory, mission, notify, play, report, screen, session, teleport, unlock


def caught(call, otherwise):
    """回调里的异常只会被 ctypes 打印出来，框架拿到的返回值是随机的，多半算作识别到或成功。"""

    @functools.wraps(call)
    def run(context, argv):
        try:
            return call(context, argv)
        except Exception:
            trace.log(traceback.format_exc())
            return otherwise

    return run


class Safe:
    """登记到 server 之前，先接住每个识别和动作的异常。"""

    def __init__(self, server):
        self.server = server

    def register_custom_recognition(self, name, one):
        one.analyze = caught(one.analyze, None)
        self.server.register_custom_recognition(name, one)

    def register_custom_action(self, name, one):
        one.run = caught(one.run, False)
        self.server.register_custom_action(name, one)


def register(server, data):
    """server 是 AgentServer，或者测试里直接用的 Resource。"""
    server = Safe(server)
    screen.halt.set_up(data)
    server.register_custom_recognition('StuckOn', screen.StuckOn())
    server.register_custom_recognition('Screen', screen.ScreenIs())
    server.register_custom_action('StopEverything', screen.StopEverything())
    server.register_custom_action('Fail', screen.Fail())
    server.register_custom_action('LiftStop', screen.LiftStop())
    server.register_custom_action('StopQueue', screen.StopQueue())
    server.register_custom_action('TestNotice', notify.TestNotice())
    server.register_custom_action('AskLogin', notify.AskLogin())
    server.register_custom_action('ServeAgent', session.ServeAgent(data))
    server.register_custom_recognition('RedDot', claim.RedDot())
    server.register_custom_action('Forget', claim.Forget())
    server.register_custom_action('TapDot', claim.TapDot())
    server.register_custom_action('PageMissed', claim.PageMissed())
    server.register_custom_action('ClaimDone', claim.ClaimDone())
    server.register_custom_action('CheckSettings', mission.CheckSettings())
    server.register_custom_action('LeaveRun', mission.LeaveRun(data))
    server.register_custom_action('QuitRun', mission.QuitRun(data))
    server.register_custom_action('PlayMission', mission.PlayMission(data))
    server.register_custom_action('PlayLetters', mission.PlayLetters(data))
    server.register_custom_action('CheckFarm', farm.CheckFarm())
    server.register_custom_action('StartFarm', farm.StartFarm(data))
    server.register_custom_recognition('NoWedgeList', farm.NoWedgeList(data))
    server.register_custom_recognition('FarmStep', farm.FarmStep())
    server.register_custom_action('StartFarmCheck', farm.StartFarmCheck())
    server.register_custom_action('PlayFarm', farm.PlayFarm(data))
    server.register_custom_action('FarmDone', farm.FarmDone())
    server.register_custom_action('CheckGoal', goal.CheckGoal())
    server.register_custom_recognition('LettersUnlisted', goal.LettersUnlisted(data))
    server.register_custom_action('StartGoal', goal.StartGoal(data))
    server.register_custom_recognition('GoalStep', goal.GoalStep())
    server.register_custom_action('StartGoalForge', goal.StartGoalForge())
    server.register_custom_action('StartGoalLoadout', goal.StartGoalLoadout())
    server.register_custom_action('StartGoalBuy', goal.StartGoalBuy())
    server.register_custom_action('PlayGoal', goal.PlayGoal(data))
    server.register_custom_action('WaitGoal', goal.WaitGoal(data))
    server.register_custom_action('GoalDone', goal.GoalDone())
    server.register_custom_recognition('Mark', play.Mark())
    server.register_custom_recognition('TheatreResult', play.TheatreResult())
    server.register_custom_recognition('Enough', play.Enough())
    server.register_custom_recognition('FishBar', play.FishBar())
    server.register_custom_action('CountRun', play.CountRun())
    server.register_custom_action('PlayTheatre', play.PlayTheatre(data))
    server.register_custom_action('PlayMoonHunter', play.PlayMoonHunter(data))
    server.register_custom_action('ReelIn', play.ReelIn())
    server.register_custom_action('Assist', assist.Assist())
    server.register_custom_recognition('LetterStep', collect.ScanStep(inventory.desk))
    server.register_custom_action('StartLetters', inventory.StartLetters(data))
    server.register_custom_action('LettersRead', inventory.LettersRead())
    server.register_custom_action('LetterBought', inventory.LetterBought())
    server.register_custom_action('LettersDone', inventory.LettersDone())
    server.register_custom_recognition('ForgeStep', collect.ScanStep(forge.bench))
    server.register_custom_action('StartForge', forge.StartForge(data))
    server.register_custom_action('ForgeRead', forge.ForgeRead())
    server.register_custom_action('ForgeDone', forge.ForgeDone())
    server.register_custom_action('StartMaking', forge.StartMaking(data))
    server.register_custom_action('MaterialsRead', forge.MaterialsRead())
    server.register_custom_action('WeaponMade', forge.WeaponMade())
    server.register_custom_action('MakingDone', forge.MakingDone())
    server.register_custom_recognition('UnlockStep', collect.ScanStep(unlock.DESK))
    server.register_custom_action('StartUnlock', unlock.StartUnlock(data))
    server.register_custom_action('Unlocked', unlock.Unlocked())
    server.register_custom_action('UnlockDone', unlock.UnlockDone())
    server.register_custom_recognition('TeleportStep', collect.ScanStep(teleport.ROUTE))
    server.register_custom_recognition('TeleportLoading', teleport.TeleportLoading())
    server.register_custom_action('StartTeleport', teleport.StartTeleport())
    server.register_custom_action('Teleported', teleport.Teleported())
    server.register_custom_action('TeleportStop', teleport.TeleportStop())
    server.register_custom_action('Advise', report.Advise(data))
    server.register_custom_recognition('WedgeStep', collect.ScanStep(collect.WEDGES))
    server.register_custom_action('StartWedges', collect.StartScan(collect.WEDGES, data))
    server.register_custom_action('WedgesRead', collect.ScanRead(collect.WEDGES))
    server.register_custom_action('WedgesDone', collect.ScanDone(collect.WEDGES))
    server.register_custom_recognition('RankStep', collect.ScanStep(collect.RANKS))
    server.register_custom_action('StartRanks', collect.StartRanks(data))
    server.register_custom_action('RanksDone', collect.RanksDone())
    server.register_custom_recognition('RosterStep', collect.ScanStep(collect.ROSTER))
    server.register_custom_action('StartRoster', collect.StartScan(collect.ROSTER, data))
    server.register_custom_action('RosterRead', collect.ScanRead(collect.ROSTER))
    server.register_custom_action('RosterDone', collect.ScanDone(collect.ROSTER))
