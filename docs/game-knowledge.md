# Game knowledge

What the game does and where things live in its UI, gathered by playing it through the automation. It is the reference for features that read or act on account state (inventory, shops, events). Coordinates are client pixels at 2560×1440.

## Signing in

When the game is not signed in, it stops at a title screen with 「登录」 at the bottom centre (0.499, 0.903) where 「点击进入游戏」 normally is. Seen on the global server:

- The form (email and one-time code, password, or another account) is a window of its own, `PcUsdkexe.exe` with class `OverseasLoginWnd`. A capture of the game window never shows it, only the 「登录」 behind it.
- The background is a moving film, so the version number at the bottom left is unreadable in about half the frames, and 「登录」 is now and then read as two words or not at all. One frame without it does not mean the player has signed in.

Guessed: other servers may draw the form inside the game, with 验证码, 邮箱 or 密码 on it.

## Currencies

| Currency | Kind | Buys |
|---|---|---|
| 月石晶胚 | paid | 华彩沙漏 (limited banner pull), 160 each |
| 月石 | earned | 纯白沙漏 (standard banner pull), 160 each |
| 委托密函线索 (clues) | earned | 委托密函 letters in 商店 → 委托密函, 10 clues each |
| 剧目票根 | event | the 观剧纪念 shop; earned in 沉浸式戏剧 |
| 星耀硬币 | event | 星耀商店 (星耀纪念 event) |

Two hourglasses pull on the limited banner: 华彩沙漏 and 华彩沙漏·限时. The 限时 one comes from banner pull-count rewards and expires on a fixed date. Each banner keeps its own pull count, and its pity and reward tiers count only its own pulls.

The 流光形象 cosmetic banner has a 90 pull pity. Its pull-count rewards are 5 限时 hourglasses at 20, 40, 60 and 80 pulls and 10 at 100. A duplicate gold becomes 虹色棱镜, which the 棱镜 shop exchanges for the outfit at 25.

## Cash shop

The 礼箱 and 月石晶胚 tabs sell for real money. Space is bound to 购买, so an automation in the shop must never send Space and never click 购买, 签约订单, 前往购买 or 寻觅.

Cheapest 晶胚 per dollar, best first: 周礼箱 ($0.49, weekly), the first-purchase-doubled 晶胚 tiers, the 万华礼箱 and 装饰礼箱 packs, then plain 晶胚 tiers.

## 委托密函 letters

A letter is the entry ticket to one run of a character or weapon commission. A run's tier I reward is the gold drop: 10 character fragments (思绪片段), or the weapon's blueprint. It drops 10% of the time for character and weapon letters. For 魔之楔 letters it is 4%, and 2% for 海妖.

At 10%, 20 letters (200 clues) give about an 88% chance of at least one gold.

Shop: 商店 → 委托密函, with 角色 / 武器 / 魔之楔 tabs. Each tab has filters at the bottom right:

- 只显示未达到最终溯源的角色 / 只显示未达到五级熔炼的武器: hides maxed characters and weapons.
- 只显示未拥有: hides letters you already hold. It says nothing about owning the character or weapon.

A character you do not own can still have a letter in the shop (苏乙 did).

Buy dialog:

| Control | Client coordinates |
|---|---|
| +10 | (1850, 868) |
| − | (835, 868) |
| 取消 | (1018, 1048) |
| 购买 | (1538, 1048) |

The dialog shows the letter name, 持有数 and 兑换数量 n/max. Next to 持有数 it shows the name and current 溯源 or 熔炼 level, and nothing there means it is not owned. The name there can be longer than the letter's: 耶尔 shows as 耶尔与奥利弗. The dialog fades in over about half a second. Quantity starts at 1, so +10 twice and − once gives 20. A click on the slider track jumps to that fraction of the budget. Read the name and quantity before pressing 购买. The result screen closes on a click in empty space, such as (1280, 1300).

The 委托密函 task spends them: each hour it enters an open endless 委托密函 commission and uses one letter per round. The popup lists the letters held first, with their count under them, and names the selected one in the wheel on the left (「密函：伊薇」). The task takes the first one, or the best by the player's choice: named ones first, those not maxed in the inventory first, or named ones only.

With automatic rounds on, the popup also shows between rounds and confirms itself after about 5 seconds. The game keeps the kind chosen at the start while any of it is held, even when another kind is listed before it. When it runs out, the game selects another held kind by itself. The round dialog before the popup stays for only 1 to 2 seconds, too short to rely on for leaving. So a run that may use named letters only is planned for no more rounds than the chosen kind lasts, and an unnamed kind that is still selected is swapped for 「不使用」. With 「不使用」 selected, the wheel reads 「不使用」 and 「无法获得密函奖励」 where the letter's name was.

## Inventory workflow

- **Characters:** 整备 → character roster. A locked portrait is a character not owned. An owned character's 溯源 page shows nodes I–VI. Characters with a seventh node (第七根源) are maxed only at VII.
- **Weapons:** 整备 → 替换武器, with melee and ranged tabs. Owned weapons show Lv and a refine pip; locked ones show a padlock. Clicking a locked cell puts its name in the title bar as 替换武器/NAME, which is the cheapest way to read it. Sorting by 等级 puts the owned weapons first.
- **Matching:** match the weapon tab's names against the 武器 letter list in the shop. A weapon with a letter can be farmed. A character can be farmed only once it is owned.

## 第七根源 (VII)

煜明's VII node needs:

| Material | Amount | Source |
|---|---|---|
| 凝合思绪·<character> | 1 | 观剧纪念 shop (剧目票根), limit 1, while the event runs |
| 思绪片段·<character> | 30 | that character's 密函, or 商店 |
| 暮夜的履迹 | 2 | skill upgrade material |
| 秽兽聚合物 | 5 | 铸造 |
| 瓶中闪电 | 20 | 铸造, 5 金羊毛 + 300 铜币 each |

金羊毛 is a 雷 breakthrough material. It drops from 委托 → 探险/无尽 with the enemy element set to 雷 (3 per round at Lv.70), and is also forged or sold in 蛋皎的印象商店. The commission page's enemy element picker decides which element's materials drop. The last two rows are element specific, so other characters need their own element's materials.

A material's tooltip lists its 获取途径, and each row links to the place it names. That makes the tooltips the way to trace any material.

## Events

活动 is the big tile next to 商店 on the main menu. A red badge with a white ! on the tile, on an event's list entry or on a button inside an event means something there is waiting. The list on the left scrolls: nine entries show at once, and there were 15 on 2026-12-26. One notch moves it about 21 px at 720p. The open entry is taller than the rest, and opening one can move the list back by most of a row, so the one below it may no longer be in view. The toggle under the list switches between 限时 (timed) and 常驻 (permanent) events. A badge on the toggle's hourglass means a timed event still has one.

| Event | What it is | What clears its ! |
|---|---|---|
| 启行指南 | permanent goal list | 前往 rows link to the goal; rewards are claimed where the goal lives |
| 步入梦乡 | mode event: 螺旋迷境, 委托, 梦魇迷境; needs Lv55; its gear is event-only | the ! sits on 升华天赋 while talent keys are unspent. Unlocking a node costs one key and picks a branch of the tree, so it is a build choice, not a claim |
| 铸音回廊, 糖果梦工厂 | cosmetic weave pools | the ! shows when a weave ticket arrives and clears on viewing the event. 编织一次 spends the ticket on a cosmetic pull |
| 恶作剧行动 | banner promotion | 前往试玩 for trial rewards |
| 愚人的喜剧 | 7-day login, days 6 and 7 give 华彩沙漏 | tap each unclaimed day's card. Missed days stay claimable, so several can be waiting. A claimed card opens an item tooltip whose 获取途径 row links to the shop; tap an empty spot to close it. The list entry turns into a check mark when all 7 are claimed |
| 华彩图记 | appearance points track | tiers include hourglasses |
| 汽笛为谁而鸣 | story chapters | play the chapters |
| 星耀巡游 | co-op online minutes, up to 180 a day | 全部领取 button at the bottom (no Space hint) |
| 联袂演绎 / 沉浸式戏剧 | event character and 剧目票根 | spend tickets in 观剧纪念 |
| 星耀纪念 | 星耀赠礼 gifts and 星耀硬币 | two gifts arrive a day and pile up to 24. 开启星耀赠礼 opens all of them at 3 星耀硬币 each; coins come from commissions and also buy from 星耀商店 |
| 寻珍演练 | locked behind 世界纪游·巨阙惊锋 | |
| 文明博弈 | goals for points, in two tabs: 常规博弈 and 挑战博弈, which gets new goals every few days | finished goals wait for 领取; Space is 全部领取 on each tab. The points of a day turn into rewards on the next one, collected with 领取奖励 at the bottom left of 常规博弈. Until then the entry shows a red dot beside the points, such as 190/100 |
| 奉香群英试, 夜莺飞往彩色的梦 | permanent (常驻 tab) | |

The daily reward task (日常领奖) handles the 活动 option: 全部领取, badged buttons, and the login cards. It never taps 升华天赋, 编织, 前往, 购买 or 解锁.

## 吟游诗集

Points wait under 转述见闻, rewards under 见闻报酬; Space claims all in either tab. Claiming points can raise the level: a 「吟游诗集等级提升」 banner then dims the whole page for a moment, red dots included, and 见闻报酬 has a new reward.

## 声名 (reputation)

Each activated region has its own 声名 page; Q and E switch region. The page holds 庶务, 惠赠 and 扬名, plus a gift icon at the bottom left for 声名 level rewards. A ! on that gift means a level reward is waiting: the gift opens 回馈, whose 全部领取 button has no Space hint. 惠赠 shows three and a half commission cards, so the fourth card's 提交物品 button and its ! are cut off until the cards are scrolled right. Sub-pages are titled 扬名 or 回馈, the region page 声名.

## 铸造 (crafting)

- The main-menu tile gets a red ! when a craft finishes. Each tab across the top (全部 and the categories) also shows a ! for its own finished crafts.
- A finished row reads 「铸造完成（2/2）」 with a 领取 button. The bottom bar shows "Space 全部领取" only while something is finished; Space claims every finished craft at once, and a 获得物品 popup closes on a tap on blank space. Afterwards the hint and every tab mark are gone.
- Rows still in progress show the time left, an X that cancels the craft, and 加速铸造, which spends speed-up items. A claimed repeatable recipe (∞, such as 利刃药剂) goes back to 开始铸造, which costs coins and materials. The daily claim task taps none of these.
- Tabs, as fractions of the width at y 0.027: 全部 .142, 武器 .184, 魔之楔 .226, 材料 .268, 装饰 .309, 待铸造 .350 (all that can be crafted now), 铸造中 .392. They are icons; the name shows under the selected one. Q and E switch tabs, A and D the sub-tabs. About 75 weapons, 60 materials, more than 65 魔之楔. 魔之楔 names repeat (several 重压), so a name alone does not identify one.
- A row is .102 of the height: name (×10 for a batch), hammer icon with the number of 设计稿 held (∞ is unlimited, a red 0 is none), 已拥有, up to four materials as held/needed (red when short, 161.9k when large), coins, time, button. 开始铸造 starts the craft; 铸造路径 opens a read-only tree instead when something is missing. Rows that can be crafted come first.
- A click on a material icon opens a note with its name, 持有数 and 获取途径. A click on the empty strip under the list, or a scroll, closes it. Esc closes the whole page.
- A weapon takes one each of its own parts and 2 of a shared material, 爆弹 or 利刃药剂. The 设计稿 (hammer mark) and the parts are both among the rewards listed in that weapon's 密函 purchase window; the shared materials are crafted. So many weapons can show 开始铸造 while there is enough for only one of them. Three (棘刺绝响, 血染织羽, 权火将熄) take 50 and 5 of event materials instead.
- 开始铸造 opens 铸造确认, 「确定要铸造X×1吗？」, with 取消 at (.397, .579) and 确定 at (.601, .578). A weapon has no quantity to choose. After 确定 the row keeps its place, shows the time left where the third and fourth material were, and its 设计稿 count drops by one. A weapon takes 3 hours and 280,000 铜币. Other rows that needed the same shared material turn to 铸造路径 at once.
- A weapon is listed only while at least one of its 设计稿, parts or shared material is held. When the last 爆弹 and 利刃药剂 were used, the list went from 73 weapons to 52: the 21 gone had 0 of everything.
- 爆弹 and 利刃药剂 are crafted under 材料, for 50,000 铜币 each and 金砂, 排斥结晶, 固定支架 and 冷却液, which are crafted there too (10,000 铜币, 10 minutes a run; 固定支架 and 冷却液 come out two at a time). `catalog.json` holds these recipes; all 112 that the game listed matched.
- 开始铸造 on a material opens a taller 铸造确认 window. It has the title at (.275, .280), 「爆弹x3」 at (.330, .362) with the number that will be made in all, 「铸造数量：3/7」 at (.499, .443), − and + at (.323, .489) and (.677, .489), a slider between x .348 and .652 where a click sets the value, the materials in red when short, 取消 at (.398, .697) and 开始铸造 at (.600, .695). The most that can be chosen depends on the materials and stops at 999; coins are not part of it.
- A batch takes all its materials at once and makes its items one after another (爆弹 and 利刃药剂 15 minutes each), while different materials run side by side. Its row shows the time left and 「(1/2)」 for made and ordered. 已拥有 stays the same until the whole batch is done and claimed, and the same recipe cannot be started again before that.
- Opening the page or a tab puts the rows in production first. A tab keeps its order while it stays open.
- The mouse cursor is part of the captured frame and hides the number under it. The scan scrolls at x .27, between 已拥有 and the first material.
- Material counts are read here rather than in 背包, which shows names only after a click and also sells.

## 魔之匣 (which 魔之楔 exist, and how many are held)

Seen on every category unless marked otherwise.

- Main menu → 魔之匣 opens on 魔之楔图鉴. The other tab, 魔之楔任务, has collection stages with rewards. Q and E switch the two, A and D the five categories at y .204: 角色 x .204, 近战武器 .351, 远程武器 .499, 近战同律武器 .646, 远程同律武器 .795. 此分类已收集 N/M at (.62, .78) is the game's own count.
- The grid has 10 columns, x = .1318 + .0583 per column, rows .135 apart, labels at y .359 for the first row. Collected ones come first, the rest are dimmed; each group runs gold, purple, blue, green, white. Once collected it stays collected, so one can be collected and have 持有数 0.
- The grid shows short names that repeat many times. A click fills the panel on the right: full name in its rarity color, 持有数, the largest level (+5, white and green +3), stats, 适用类型, 获取途径. A full name can still repeat: category, name, color, 适用类型 and first stat together identify one.
- **The rows under 获取途径 are links.** 命运纺锤 opens a purchase window at once, 夜航手册 and 铸造 leave the page. The scan clicks the grid only.
- 获取途径 as worded there: 铸造（可铸造：n）; 密函：… 持有数：n; 夜航手册 Lv.n (any stage of that level); an enemy with a level, such as 浴血 精锐士官 Lv.70 (the night book stage of that name; see 夜航手册 below for the page it is on); 委托：…; 命运纺锤 (a shop); 重铸回收器概率获取 (by chance when recycling). White and event ones may list none.
- One notch moves the grid about .219 of a row. Scroll by a distance that is not close to whole rows: with names repeating, that is the only way to tell a scroll that did nothing. The cursor hides the label under it, so the scan scrolls with the cursor between two columns.
- 收集奖励, the gift at the bottom left of 魔之楔图鉴, opens 收集进度: rewards for the number collected, one list per category, with Space 全部领取. A ! on the main menu's 魔之匣 can come from here. It is the same window 陈列室 opens, and 日常领奖 claims both. It does not claim the stage rewards of 魔之楔任务: no unclaimed one has been seen yet.
- 魔之匣 never shows how far a gold one has been raised past +5. That is on the equip page, see 整备 below.

## 整备 (what characters wear, and the 增幅 of gold 魔之楔)

`src/inventory/ranks.py` reads the 增幅 here. All of this was seen in the game unless it says otherwise.

- A gold 魔之楔 has five diamonds. Each 增幅 fills one and raises the highest level by one, so +6 is one diamond and +10 is all five. Purple ones and below have no diamonds and stop at +5.
- Every copy has its own level: the same one can be held at +10, at +6 and at +0 at once. Up to +5 takes no copies. The five steps after that use up copies, ten in all counting the one being raised. From guides, not checked: 1, 1, 2, 2 and 3 for each step.
- Main menu → 整备 opens on 角色, with the character of the team. 「魔之楔」 at (.772, .753) opens the equip page. Its title is 魔之楔/NAME.
- The left strip of the equip page has up to four portraits with LV. under them: the character, the melee weapon, the ranged weapon and the 同律武器. Characters outside the team show only themselves. The 同律武器 page is reachable only here. No character with a 近战同律武器 was seen.
- The list at the bottom holds every copy this character or weapon can use, also those others wear, but not those it wears itself. Order: rarity, level, cost. Gold weapon ones fit every weapon of their class. Gold character ones fit all characters or one element, so one character per element, a melee, a ranged and a 同律 weapon cover everything.
- Left click only selects and opens the description on the right. **Right click equips and V is 增幅.** The buttons under the description (卸下, 快捷装配, 增幅) and 自动装配 and 调整槽位趋向 change the player's gear.
- The same gold one can be worn twice, so two slots can look exactly alike.
- Some names have a small icon in front of them that OCR reads as a character: 「永羽蛇之决断」.
- At (.772, .753), where 整备 has its 「魔之楔」 button, the equip page shows nothing to click. What a click there does was not tried.
- Not known: what a click on an empty place in the list does. A list without any 魔之楔 below +5 therefore ends as not read.
- 「隐藏冲突魔之楔」 at (.985, .76) hides part of the list when ticked.
- The round button under the portraits of 整备, (.042, .847), opens 替换角色/NAME with element filters down the left. Clicking a character only looks at it. **出战 at (.85, .84) puts it in the team.** Esc goes back one page at a time.

### Unlocking characters (追忆) and 溯源

`src/inventory/unlock.py` does this. All of it was seen in the game.

- The strip on the left is one column of every character, .1 apart. A small ! at the upper right of a portrait means its 思绪片段 are enough for 追忆 or for the next 根源. Clicking a portrait only selects it. The selected one has a white ring; the bright band behind it is no proof, because hovering shows the same band.
- The tabs are 属性 (y .209), 技能, 溯源 (.356), 武器精通, 外观 and 资料. 溯源 shows the level reached as a numeral, with a ! when the next one is affordable. The ! on 属性 means 追忆 for a character that is not owned and levelling for one that is.
- 属性 of a character that is not owned has a yellow 追忆 button at (.927, .84) with n/30 beside it. Owned ones have 出战 there. **追忆 acts at once.** A full screen portrait with the name follows; Esc closes it and the character is owned, at Lv.1.
- 溯源 shows seven nodes. A click opens a panel on the right with 第N根源, the cost n/30 and 解锁. **解锁 acts at once.** The button then reads 已解锁 and Esc closes the panel. While the panel is open the nodes sit .26 further left.
- The text detector splits 第一根源 into 第 and 根源, since 一 is so thin. Read the title as a single line (`only_rec`).
- The seventh node also needs the materials listed under 第七根源 and character level 80.

## 陈列室 (which characters and weapons exist)

- Main menu → 陈列室: frames for 角色, 近战武器, 远程武器, 物件, 敌人 and 读物. Each opens a gallery with N/M at the bottom left. Esc goes back one step.
- The character and weapon galleries have 9 columns, x = .100 + .0985 per column, rows .3045 apart, names at y .389 for the first row. Owned ones come first, in color. The diamond above the name holds the 溯源 or 熔炼 level as a Roman numeral, light on dark, and turns gold at the largest level (seen on characters only).
- 物件 lists items with a description but no count.

## 背包 (bag)

Only 消耗品 has been opened; the other tab names are guessed from their icons.

- Tabs are icons at y .028: materials x .142, 魔之楔 .184, 近战武器 .226, 远程武器 .267, fish .309, task items .351, books .392, 消耗品 .434 (seen), 设计稿 .476.
- The grid has 11 columns, x = .089 + .0583 per column, rows .135 apart, the count under each icon at y .312 for the first row. A name shows only after a click.
- **出售 at (.656, .812) sells the selected item.** The agent session refuses coordinate clicks here because of it, so a scan has to be fixed nodes that can only hit the grid and the tab icons.

## Rounds and enemy scaling

Enemies in 委托 missions, letter runs included, get stronger every round. How many rounds a team survives depends on its strength, so the round count is a setting (每局轮次). Night book (夜航手册) missions do not scale, so long runs there are safe. Ending a run from the in-run menu (放弃挑战, then 确定) still settles the rewards earned so far.

## 地图 (map and teleporting)

- Seen: 主菜单 → 地图 opens 区域地图, which shows the area the character is in, centred on them. The other tab is 世界地图. The two tabs answer to Q and E.
- Seen: the area name at the bottom right opens 「选择区域」, a list of six regions. Clicking a region unfolds its areas and folds the others; clicking the unfolded one folds it. The selected area has a white row that OCR cannot read. With 冰湖城周边 unfolded, the last regions are pushed off the screen. The list stays open after a choice, Esc closes it. 净界岛, 龙莎要塞, 烟津渡, 皓京 and 阿尔卡诺山 are the name of a region and of an area in it.
- Seen: the slider on the left zooms, the wheel does too. The map remembers the zoom.
- Seen: a teleport point is a blue tower. Points not unlocked yet are pale; their panel says 「尚未记录当前地点」 and offers 「追踪」 instead of 「传送」. A small arrow beside it means another floor; clicking it switches the floor. The character's own arrow hides the point they stand on.
- Seen: clicking a tower opens its name and 「传送」, and the map moves so that the tower is in the middle, or as far as the edge of the map allows. Esc closes it and the map stays there. A quest icon (「前往附近」) opens the same kind of panel, but the map does not move.
- Seen: where icons overlap, a click opens a small list of them instead, and the map does not move. Clicking empty map opens 「标记」; only 「确认标记」 saves a marker, Esc drops it.
- Seen: 「传送」 asks nothing. The world shows again for a moment, at the old place, before the loading page comes. It shows even inside the same area, for 3 to 40 seconds; 皓京 takes the longest. There is no loading page when the character already stands near the point (seen at 由来巷). The percentage under the small character is often too small for OCR.
- Seen: 冰湖城外围广场 in 冰湖城东区 is a shared area. Arriving there shows 「已进入联机区域」, and the map lists the channel and how full it is. Guessed: this is the place for the benefits of idling in the city. No screen that states them was found.

## 探险 maps

探险 has three maps, told apart by where the device marker sits on screen at spawn (fractions of width and height):

| Map | Marker box | Spawn distance | Notes |
|---|---|---|---|
| 平地 | 0.44–0.49, 0.28–0.34 | about 49 m | Following the marker reaches the device; the last metres may need jumps |
| 高台 | 0.29–0.34, 0.54–0.62 | about 42 m | Spawn is on a broken upper floor and the device is below. A broken railing lies on the direct line, and turning too early falls through the gap: walk straight ahead for about 6.5 seconds, turn on the spot, then follow the marker |
| 电梯 | 0.50–0.56, 0.69–0.77 | not seen yet | |

The device is operated once per run. After that, with auto rounds on, the game handles the rounds itself.

## 夜航手册 (night book)

- 历练 → 委托 → 夜航手册. Levels 20 to 80 down the left, several stages per level, each named after its enemy. The icons on a row (击杀可能获得) drop only there; those under 当前等级可能的委托报酬 can come from any stage of the level. Icons of 魔之楔 never collected are dimmed.
- The result screen shows drops as icons without names, and many 魔之楔 share one icon. To know which one dropped, read its 持有数 in 魔之匣.
- A stage that drops a 魔之楔 can also drop what crafting it needs: after two rounds of 侵蚀芳烬秽兽 Lv.75 the 持有数 was still 0, but 可铸造 had gone from 0 to 1.
- The start screen has a small element icon right after the mission type; OCR reads it as a letter such as V.
- 今日剩余加成次数 n/6: during the event 收获日 the first six runs a day give +300% rewards. The event runs twice per version for seven days; the count does not carry over to the next day.
- The page is not always the level of the enemy: Lv.10 enemies are on page 20, and enemies of Lv.75 and Lv.80 are mixed over pages 75 and 80 (`PAGES` in `src/inventory/goals.py` has the lists, read from the game on every page). Page 20 has 6 stages, 30 has 4, 40 has 5, 50 has 8, 55 has 6, 60 has 19, 65 has 11, 70 has 6, 75 has 12, 80 has 13.
- Stage names match the ones 魔之匣 lists as sources, except that the game's font makes Ⅱ read as II, ⅡI or IⅡI.

## 梦魇残声 (weekly bosses)

Seen up to the start button. The fight, its end and the reward screens have not been seen yet.

- Route: 历练 → 梦魇残声 → pick a boss in the row at the bottom → 前往挑战 → the map opens with the boss marked → 前往. The game loads straight into the boss's arena.
- Five bosses: 西比尔, 嗜晶者, 羽化者, 炼火的典狱长, 雪国的野兽. The last one is cut off at the right until the row is scrolled.
- 本周奖励次数 n/5 is one count shared by all of them. 首次通关不消耗奖励次数 stands under some bosses: the first clear does not use the count. Entering shows no price.
- In the arena, a column of blue light starts the fight. It is ahead of the arrival point and slightly to the left, about four seconds of walking. The prompt 「F 开启挑战」 appears only right beside it. OCR reads the gear icon of the prompt as G, and G opens 教学.
- The panel after F: levels Lv.30 to Lv.80 on the left, the highest one already picked, then 完成挑战可获得, the weekly count, 开始匹配 (with other players) and 开始挑战 (alone). `screens.classify` calls it `start`, the same as the start page of a mission.
- 炼火的典狱长 at Lv.80 lists 10,000 铜币, 3 of a purple material and 3 to 5 of a weapon item for one win. Only the icons were seen, so which items they are is a guess until one is opened.
- In the texts of the game, OCR reads 梦魇 as 梦魔. `text_zh.py` holds the misread form on purpose.

## 沉浸式戏剧

Route: 历练 → 歧路足音 → tile 沉浸式戏剧 → 前往 → 经典剧目 or 热映剧目 → 第N幕 → lineup page.

- 经典剧目 has seven acts and keeps the teams used last time (「阵容已锁定」), so replaying one costs nothing. 热映剧目 resets every few weeks, starts with empty teams, and opens an act after the one before it. 不朽剧目 can be locked.
- Each act has two sides, 勇者征程 and 勇者归途, with five stars each.
- The first trial starts at a device: 「F 操作」 starts the fight at once, with no puzzle. In 不朽剧目 the character spawns beside it. 经典剧目 第3幕 uses the 探险 map 「高台」: the device is 42 m away on the floor below, and walking straight at the marker falls off the ledge. Trials two to four start by themselves.
- The task bar calls the fifth trial 「最终试炼」 and shows a red bird there instead of the red diamond.
- The result page says 「挑战完成」 for a win and for a loss. Only the stars differ. The button to the next floor appears after a win that has one; otherwise the buttons are 再次挑战 and 返回, as after a loss.
- The Esc menu has 继续游戏, 设置, 重新开始 and 退出并结算, and no 放弃挑战. 重新开始 asks 「重启当前试炼」 with 取消 and 确定.
- 退出并结算 asks 「是否结束当前任务」 in a dialog that fades in for about a second, and 确定 leads to the result page. Esc does nothing on that page and the arrow at the top left opens 战斗数据统计, so 返回 is the only way out. It leads to the lineup page after a loading screen of up to 20 seconds. Seen on 2026-12-28.
- Seen in screenshots: inside a trial, and inside a 狩月人 run, the screen reads as 大世界 (`world`), because a level with neither 「当前轮次」 nor a countdown looks the same. Only Esc tells them apart: it opens the menu above here and the main menu in the world.

## 狩月人之阶

A limited event with its own shop and ranking, not listed under 活动 on 2026-12-23. Everything known about it comes from screenshots of October 2026: a lineup page with difficulties I to IV (each run costs 5 tickets), a gold marker 45 m up the stairs, and a result page with 重新开始 and 退出. Check the task against the real screens when it returns. Guessed: its Esc menu has the exit button in the same corner as 退出并结算, and leaving asks for 确定.

## 钓鱼 (fishing)

Fishing spots are fish icons on the area map, visible only when zoomed in. 净界岛钓鱼点 is at the end of the Y-shaped dock south-east of the island, and 传送 lands a few steps from it. Standing at the spot shows 「F 钓鱼」, sometimes with 观察 below it (the list is centred on y=360 at 1280×720, so 钓鱼 is at 339 with 观察 and at 359 alone); the page it opens lists the fish, the rod and the bait left, and 开始钓鱼 leads to the casting view. Guessed, not seen: without a rod or bait selected the button does nothing.

One round, seen on 2026-12-23:

| Stage | Round icon at the bottom right | Hint in the bottom bar |
|---|---|---|
| ready to cast | rod and hook | Space 抛竿 |
| waiting, 4 to 5 seconds | rod with a fish | Space 收竿 |
| bite, about 2 seconds | rod and hook in a pulsing ring | Space 收竿 |
| reeling, bar at the right | rod with a fish | |

Each cast uses one bait, caught or not. Missing the bite shows a red 鱼溜了…… and losing the bar shows 钓鱼失败. The banner comes half a second after the 抛竿 hint is back, 2.7 seconds after the bar is gone, and stays three seconds. The thin line beside the bar is the progress; it starts about a fifth full and the fish is lost when it empties.
