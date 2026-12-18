# X Follow Check（X 回关检查）

一个 Chrome 扩展（Manifest V3）：一键找出你在 X（Twitter）上关注的人里——

- **谁没有回关你**
- **谁关注过你、后来又取关了你**（靠两次扫描对比）
- **谁不是蓝 V**
- **谁超过 5 天没动态**（发帖总数连续 5 天没变）
- **谁给你回帖最多 / 最少**（近 7、30、90 天回帖排名，可切换从高到低、从低到高）

然后可以：

- 点名字跳到对方主页，高亮「正在关注」按钮，由你自己点击取关；
- 点每一行的「一键取关」，确认后由扩展替你点 X 主页上的「正在关注 → 取消关注」；
- 点顶部的「一键取关」，按名单顺序**一次最多取关 20 人，每人间隔随机 10–15 秒**，可随时停止。

扩展不会自动关注任何人。

对「取关了我」名单里的人，还可以逐个「一键清理」：确认后，扩展会在对方主页依次点 X 自带菜单里的「从列表中添加/移除」（取消全部勾选）、「屏蔽」、「举报 → 垃圾信息」。

[English](#english)

## 安装

1. 下载 [`dist/x-follow-check-v1.6.0.zip`](dist/x-follow-check-v1.6.0.zip)（进去后点右上角的下载按钮）。
2. 打开 `chrome://extensions`，打开右上角「开发者模式」。
3. 把 zip 拖进页面；如果不行，就先解压，再点「加载已解压的扩展程序」，选中含 `manifest.json` 的文件夹（这个文件夹之后不要删，也不要移动）。

## 使用

1. 登录 x.com，点工具栏上的扩展图标，页面里会弹出面板。第一次打开会自动扫描。
2. 在面板里切换「没回关 / 取关了我 / 非蓝V / 5天没动态 / 回帖排名」五个标签。
3. 点名字会跳到对方主页并高亮「正在关注」按钮。你自己点了取关之后，会自动标成已处理；再点「下一个」继续。
4. 「没回关」「非蓝V」「5天没动态」名单的每一行都有红色的「一键取关」：确认后，扩展会打开对方主页，替你点「正在关注 → 取消关注」，看到按钮变回「关注」才标成已处理。
5. 面板顶部的「一键取关」会按当前名单（包括搜索结果）从上往下取关，一次最多 20 人，每人间隔随机 10–15 秒，开始前会确认。出现以下情况会自动停下，那个人也不会被标成已处理：
   - X 提示操作太频繁或稍后再试；
   - 页面跳到验证或登录页；
   - 点了取关但按钮没变；
   - 取关后按钮又变回「正在关注」（X 限流时常见）。
   随时可以点「停止」。
6. 在「取关了我」名单里点红色的「一键清理」，确认后会自动完成三步：把对方从你的列表中移除、屏蔽、举报为垃圾信息。一次只处理一个人；哪一步在页面上找不到按钮，就停在那一步，用红框标出来，由你手动完成，这个人也不会被标成已处理。
7. 「回帖排名」：选好时间范围（近 7、30、90 天），点「统计回帖」，会列出你关注的每个人在这段时间里回复了你多少条，没回过的记 0 条；点「从高到低 ↓ / 从低到高 ↑」切换排序，条数相同的名次并列。点名字或「去主页」会打开对方主页。
8. 名单可以导出为 CSV。

「取关了我」需要扫描两次以上才有数据：第一次扫描会记下谁关注了你，之后再扫，发现不再关注你的人就会列出来。

「5天没动态」也要多扫几次：每次扫描会顺便记下每个人的发帖总数（含回复、转帖；X 的接口本来就会返回，不额外发请求）。某人的发帖数从某次扫描起一直没变、并且已经超过 5 天，就会列出来，按没动态的时间从长到短排。第一次扫描只是开始记录，5 天后再扫一次才有结果。对方删了旧帖也会让数字变化，可能被当成「有动态」而漏掉；滚动方式扫描拿不到发帖数，会沿用上次的记录。

「回帖排名」的数据来自 X 搜索 `to:你的用户名`（最新），所以：
- 别人回复你在其他人帖子下的留言，也算「回复你」；
- X 搜索只能翻到最近一段时间，太早的回帖可能查不到；
- 每 20 条回帖读一次，几百条回帖大约十几次请求。搜索接口读不了时，会自动打开搜索页滚动读取，慢一些，读完回到原来的页面。

## 工作原理与隐私

- 扫描时调用 X 网页版自己的「正在关注」接口（回帖排名用「搜索」接口，只读），用的是你当前登录的会话，与在浏览器里正常浏览相同。接口出错时，会自动改成滚动页面读取列表。
- 扫描结果只存在本机的 `chrome.storage.local` 里，**不会上传到任何服务器**。
- 只访问 `x.com`、`twitter.com` 和 `abs.twimg.com`（用来读取 X 网页脚本里的公开参数）。代码里的 bearer 是 X 网页版所有访客共用的公开常量，不是个人凭据。
- 权限只有 `storage`，外加以上三个域名。

## 注意

- 本扩展依赖 X 网页版的内部接口和页面结构，X 改版后可能失效。
- **风险提示：X 的规则不允许批量、激进地关注或取关。** 批量取关虽然已经限量、限速，取关太多仍可能被限流或临时锁号，后果由使用者自负。建议每天少量分批，被自动停下后隔几个小时再继续。
- 「一键取关」和「一键清理」只点 X 页面上现成的按钮，不调用未公开的写接口。「一键清理」一次只处理一个人。滥用举报违反 X 规则，请只用在确实是垃圾号的账号上。
- 「一键清理」依赖 X 页面上的菜单和弹窗结构，X 改版后可能需要你手动补完某一步。
- 如果频繁扫描触发了 X 的频率限制，面板会显示倒计时，到时间后再扫即可。

## 开发与测试

`test/e2e.py` 用 Playwright 在真实 Chromium 里加载扩展，把 `x.com` 换成合成的单页应用和合成接口，不访问真实 X。测试覆盖以下场景：接口正常、接口 404 时退回滚动、侧栏推荐不算进名单、取关检测和跳转定位，一键清理（三步全部成功、举报窗口里没有「垃圾信息」时停下交给用户、确认框点取消时什么都不做），一键取关，以及回帖排名（接口翻页计数、陌生人和自己不计入、并列名次、两种排序、7/30 天切换、刷新后记住设置、接口不可用时改用搜索页滚动且结果一致）。一键取关的测试包括：
- 单个取关，以及确认框点取消时什么都不做；
- 批量按顺序取关，一次最多 20 人；
- 出现「稍后再试」提示时停下；
- 取关后按钮被 X 退回时停下；
- 中途点「停止」后不再继续。

```bash
pip install playwright && playwright install chromium
python test/e2e.py
```

## License

MIT

---

## English

A Manifest V3 Chrome extension that lists, among the accounts you follow on X:
who doesn't follow you back, who followed you and later unfollowed (detected by
comparing two scans), and who isn't blue-verified. It then jumps to that profile
and highlights the "Following" button so you can unfollow yourself, or you can use
**One-click unfollow**:

- **Per row:** after confirmation, it clicks X's own "Following → Unfollow" for you.
- **Batch (top button):** it unfollows at most **20 accounts per run**, spaced
  10–15 s apart at random, and you can stop it at any time. It stops automatically
  on a rate-limit or "try again later" notice, a verification or login page, or an
  unfollow that doesn't stick.

It never follows anyone. **X's rules forbid bulk or aggressive unfollowing, so even
with these limits, heavy use can get your account rate-limited or locked. Use it
sparingly and at your own risk.**

For accounts in the "unfollowed me" list, a per-account **Clean up** button (after
confirmation) uses X's own profile menu to remove the account from your Lists, block
it, and report it as spam. It handles one account at a time and stops for manual
completion if any step's button can't be found. Abusive reporting breaks X's rules,
so use it only on genuine spam accounts.

A **5 days inactive** list shows accounts whose total post count (incl. replies and reposts,
already returned by the Following API, so no extra requests) has not changed for 5+ days.
It needs a first scan to start tracking and another scan after 5 days.

A **Reply ranking** tab counts how many times each account you follow replied to you in
the last 7, 30 or 90 days (read-only, via X search `to:you`, latest), including accounts
with 0 replies, sortable high-to-low or low-to-high. Replies to your replies under other
people's posts also count, and X search only reaches back a limited time. If the search
API fails, it falls back to scrolling the search page.

**Install:** download `dist/x-follow-check-v1.6.0.zip`, open `chrome://extensions`, enable
Developer mode, and drag the zip in (or unzip it and use "Load unpacked").

**Privacy:** results stay in `chrome.storage.local`, and nothing is uploaded. The
extension only talks to `x.com`, `twitter.com` and `abs.twimg.com`, using your
existing logged-in session. The bearer token in the code is X's public web-client
constant, not a personal credential.

**Caveats:** it relies on X's undocumented web endpoints and DOM, so it may break
when X changes. Use it in accordance with X's Terms.

**Tests:** `python test/e2e.py` (Playwright and Chromium, using a synthetic X page and
API, with no real X traffic).
