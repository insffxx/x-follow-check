"""v1.6 端到端（新增场景 F「回帖排名」：合成 SearchTimeline 接口 + 搜索页滚动后备）。v1.5 端到端（新增场景 E「5天没动态」：按发帖总数连续 5 天没变判定）。v1.4 端到端（新增场景 D 一键取关：单个 + 限速批量 ≤20、限流/回弹/停止自动停）。v1.3 端到端（含 v1.1 全部场景 + 场景 C 一键清理）：真实 Chromium 加载插件，合成 x.com 单页应用 + 合成 Following 接口。不访问真实 X。
场景 A：接口可用 → 不滚动页面直接读完；第二次发现取关；「去取关」直接跳主页并高亮按钮，用户点后自动标已处理；「下一个」。
场景 B：接口 404 → 自动改用滚动列表方式。
"""
import asyncio, datetime, json, os, pathlib, re, sys, tempfile, time, urllib.parse
from playwright.async_api import async_playwright

EXT = pathlib.Path(__file__).resolve().parent.parent / 'ext'
_found = sorted(pathlib.Path.home().glob('.cache/ms-playwright/chromium-*/chrome-linux/chrome'))
CHROME = _found[-1] if _found else None  # None = Playwright's bundled Chromium
N = 260
QID = 'TESTqueryId_Following1'
BEARER = 'AAAAAAAAAAAAAAAAAAAAAtestbearer' + 'x' * 60
S = {'follows': {i for i in range(N) if i % 3 == 0}, 'unfollowed_by_me': set(), 'api_ok': True, 'api_calls': 0, 'need_feature': True, 'auth_ok': True, 'no_spam': {6}, 'acts': [], 'dialogs': [], 'unf': [], 'posts': {i: i * 10 for i in range(N)}}

QIDU = 'TESTqueryId_UserByName1'
QIDS = 'TESTqueryId_SearchTL01'
MAINJS = 'var a={queryId:"%s",operationName:"Following",operationType:"query"};var c={queryId:"%s",operationName:"UserByScreenName",operationType:"query"};var d={queryId:"%s",operationName:"SearchTimeline",operationType:"query"};var b="%s";' % (QID, QIDU, QIDS, BEARER)

# 回帖排名的合成数据：u{i} 回复了 tester 若干条，时间分布在最近 40 天（都落在半点，避开统计边界）；另有没关注的陌生人和自己回自己
T0 = time.time()
TW = []
def _mk_tweets():
    tid = 5000
    for i in range(N):
        c = 0 if i % 5 == 0 else (i * 7) % 4 + (1 if i % 9 == 0 else 0)
        for k in range(c):
            h = (i * 13 + k * 29) % (40 * 24) + 0.5
            tid += 1; TW.append({'id': str(tid), 'sn': 'u%d' % i, 'name': 'User %d' % i, 'at': T0 - h * 3600})
    for k in range(5):
        tid += 1; TW.append({'id': str(tid), 'sn': 'stranger1', 'name': 'Stranger', 'at': T0 - (k * 50 + 3.5) * 3600})
    for k in range(3):
        tid += 1; TW.append({'id': str(tid), 'sn': 'tester', 'name': 'Me', 'at': T0 - (k * 40 + 5.5) * 3600})
    TW.sort(key=lambda t: -t['at'])
_mk_tweets()
S.update({'search_ok': True, 'search_calls': 0})

def tw_since(q):
    m = re.search(r'since:(\d{4}-\d{2}-\d{2})', q); assert m and 'to:tester' in q, q
    t = datetime.datetime.strptime(m.group(1), '%Y-%m-%d').replace(tzinfo=datetime.timezone.utc).timestamp()
    return [x for x in TW if x['at'] >= t]

def expected_counts(days, keys):
    lim = time.time() - days * 86400
    c = {}
    for x in TW:
        if x['at'] >= lim and x['sn'] in keys: c[x['sn']] = c.get(x['sn'], 0) + 1
    return {k: c.get(k, 0) for k in keys}, sum(1 for x in TW if x['at'] >= lim and x['sn'] != 'tester')

def search_body(req_url):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(req_url).query)
    v = json.loads(q['variables'][0]); f = json.loads(q['features'][0])
    if S['need_feature'] and 'brand_new_feature_x' not in f:
        return 400, json.dumps({'errors': [{'message': 'The following features cannot be null: brand_new_feature_x'}]})
    assert v.get('product') == 'Latest', v
    lst = tw_since(v['rawQuery']); start = int(v.get('cursor') or 0); page = lst[start:start + v['count']]
    ents = []
    for x in page:
        i = int(x['sn'][1:]) if re.match(r'u\d+$', x['sn']) else -1
        user = {'__typename': 'User', 'rest_id': '1', 'core': {'name': x['name'], 'screen_name': x['sn']}}
        if i % 7 == 0: user = {'__typename': 'User', 'rest_id': '1', 'legacy': {'name': x['name'], 'screen_name': x['sn']}}
        created = datetime.datetime.fromtimestamp(x['at'], datetime.timezone.utc).strftime('%a %b %d %H:%M:%S +0000 %Y')
        tw = {'__typename': 'Tweet', 'rest_id': x['id'], 'core': {'user_results': {'result': user}}, 'legacy': {'created_at': created, 'in_reply_to_screen_name': 'tester', 'full_text': '@tester hi'}}
        if i % 11 == 0: tw = {'__typename': 'TweetWithVisibilityResults', 'tweet': tw}
        ents.append({'entryId': 'tweet-' + x['id'], 'content': {'entryType': 'TimelineTimelineItem', 'itemContent': {'itemType': 'TimelineTweet', 'tweet_results': {'result': tw}}}})
    bottom = {'entryId': 'cursor-bottom-' + str(start + len(page)), 'content': {'entryType': 'TimelineTimelineCursor', 'cursorType': 'Bottom', 'value': str(start + len(page))}}
    if start == 0:
        ins = [{'type': 'TimelineAddEntries', 'entries': ents + [{'entryId': 'cursor-top-0', 'content': {'cursorType': 'Top', 'value': 'top'}}, bottom]}]
    else:  # 真实 X 翻页时游标放在 TimelineReplaceEntry 里
        ins = [{'type': 'TimelineAddEntries', 'entries': ents}, {'type': 'TimelineReplaceEntry', 'entry_id_to_replace': 'cursor-bottom-x', 'entry': bottom}]
    return 200, json.dumps({'data': {'search_by_raw_query': {'search_timeline': {'timeline': {'instructions': ins}}}}})

APP = r"""<!doctype html><html><head><meta charset=utf-8><title>synthetic x</title>
<script src="https://abs.twimg.com/responsive-web/client-web/main.test123.js"></script>
<style>body{margin:0;font:15px sans-serif}.cell{height:80px;border-bottom:1px solid #eee;display:flex;align-items:center;justify-content:space-between;padding:0 16px;box-sizing:border-box;position:absolute;left:0;right:300px}</style></head>
<body><nav><a data-testid="AppTabBar_Profile_Link" href="/tester">Profile</a></nav>
<main data-testid="primaryColumn" id="main"></main>
<div data-testid="sidebarColumn" style="position:fixed;right:0;top:0;width:280px"><aside aria-label="推荐关注"><div data-testid="UserCell"><div data-testid="User-Name"><a href="/sidebar_suggest"><span>Sidebar Suggestion</span></a><a href="/sidebar_suggest" tabindex="-1"><span>@sidebar_suggest</span></a></div></div></aside></div>
<script>
const N=__N__; let FOLLOWS=new Set(__F__); const GONE=new Set(__G__);
window.__scrolls=0; addEventListener('scroll',()=>window.__scrolls++);
function route(){
  const p=location.pathname; const main=document.getElementById('main'); main.innerHTML='';
  let m=p.match(/^\/tester\/following$/); if(m) return following(main);
  m=p.match(/^\/u(\d+)$/); if(m) return profile(main,+m[1]);
  if(p==='/search') return search(main);
  main.innerHTML='<div>home</div>';
}
function following(main){
  const list=document.createElement('div'); list.style.position='relative'; main.appendChild(list); let loaded=30;
  const ids=[...Array(N).keys()].filter(i=>!GONE.has(i));
  function render(){
    if(location.pathname!=='/tester/following') return;
    list.style.height=(loaded*80+400)+'px';
    const top=scrollY-200,bot=scrollY+innerHeight+200; const want=new Set();
    for(let k=0;k<Math.min(loaded,ids.length);k++){const y=k*80; if(y+80>=top&&y<=bot) want.add(k);}
    [...list.children].forEach(c=>{if(!want.has(+c.dataset.k)) c.remove();});
    for(const k of want){ if(list.querySelector('[data-k="'+k+'"]')) continue; const i=ids[k];
      const d=document.createElement('div'); d.className='cell'; d.dataset.k=k; d.setAttribute('data-testid','UserCell'); d.style.top=(k*80)+'px';
      d.innerHTML='<div data-testid="User-Name"><a href="/u'+i+'"><span>User '+i+'</span></a>'+(i%4===0?'<svg data-testid="icon-verified"></svg>':'')+'<a href="/u'+i+'" tabindex="-1"><span>@u'+i+'</span></a>'+(FOLLOWS.has(i)?'<div data-testid="userFollowIndicator"><span>关注了你</span></div>':'')+'</div><button>正在关注</button>';
      list.appendChild(d);}
    if(scrollY+innerHeight>=loaded*80-100&&loaded<ids.length) setTimeout(()=>{loaded=Math.min(ids.length,loaded+30);render();},300);
  }
  window.onscroll=render; render();
}
const TW=__TW__;
function search(main){
  const q=new URLSearchParams(location.search).get('q')||''; const m=q.match(/since:(\d{4}-\d{2}-\d{2})/);
  const t0=m?Date.parse(m[1]+'T00:00:00Z')/1000:0; const lst=TW.filter(x=>q.includes('to:tester')&&x.at>=t0);
  if(!lst.length){ main.innerHTML='<div data-testid="emptyState">No results</div>'; return; }
  let shown=0; const box=document.createElement('div'); main.appendChild(box);
  function more(){ if(location.pathname!=='/search') return; const end=Math.min(lst.length,shown+20);
    for(;shown<end;shown++){ const x=lst[shown]; const a=document.createElement('article'); a.setAttribute('data-testid','tweet'); a.style.cssText='height:110px;border-bottom:1px solid #eee';
      const iso=new Date(x.at*1000).toISOString();
      a.innerHTML='<div data-testid="User-Name"><a href="/'+x.sn+'"><span>'+x.name+'</span></a><a href="/'+x.sn+'" tabindex="-1"><span>@'+x.sn+'</span></a><a href="/'+x.sn+'/status/'+x.id+'"><time datetime="'+iso+'">t</time></a></div><div>Replying to @tester</div>'
        +(shown%6===0?'<div role="link"><div data-testid="User-Name"><a href="/quoted_guy"><span>Q</span></a><a href="/quoted_guy" tabindex="-1"><span>@quoted_guy</span></a><a href="/quoted_guy/status/1"><time datetime="2020-01-01T00:00:00Z">q</time></a></div></div>':'');
      box.appendChild(a); } }
  window.onscroll=()=>{ if(location.pathname==='/search' && scrollY+innerHeight>=document.body.scrollHeight-150 && shown<lst.length) setTimeout(more,300); };
  more();
}
const PST={}; window.__NO_SPAM=new Set(__NOSPAM__); window.__RL=new Set(); window.__REVERT=new Set(); window.__FLICKER=new Set(); window.__STRAY=false; window.__STUCK=new Set();
function act(p){ fetch('/__act/'+p); }
function profile(main,i){
  setTimeout(()=>{ if(location.pathname!=='/u'+i) return;
    const st=PST[i]||(PST[i]={lists:i%2?['L1']:['L1','L2'],blocked:false});
    const following=!GONE.has(i)&&!st.blocked;
    const fbtn=st.blocked?'<button data-testid="'+(1000+i)+'-unblock">已屏蔽</button>':'<button id="fb" aria-label="'+(following?'正在关注':'关注')+' @u'+i+'" data-testid="'+(1000+i)+(following?'-unfollow':'-follow')+'">'+(following?'正在关注':'关注')+'</button>';
    main.innerHTML='<div style="height:500px">banner</div><div data-testid="UserName"><span>User '+i+'</span><span>@u'+i+'</span></div>'+fbtn+'<button data-testid="userActions" aria-label="更多" id="more">…</button>'+(window.__STRAY?'<div data-testid="cellInnerDiv"><div data-testid="UserCell"><button aria-label="正在关注 @someone_else" data-testid="77-unfollow">正在关注</button></div></div>':'');
    const fb=document.getElementById('fb');
    if(fb) fb.onclick=()=>{ if(!fb.getAttribute('data-testid').endsWith('-unfollow')) return;
      const sh=document.createElement('div'); sh.setAttribute('role','dialog');
      sh.innerHTML='<div>要取消关注 @u'+i+' 吗？</div><button data-testid="confirmationSheetConfirm">取消关注</button><button data-testid="confirmationSheetCancel">取消</button>';
      sh.querySelector('[data-testid=confirmationSheetCancel]').onclick=()=>sh.remove();
      sh.querySelector('[data-testid=confirmationSheetConfirm]').onclick=()=>{ sh.remove();
        if(window.__RL.has(i)){ const t=document.createElement('div'); t.setAttribute('data-testid','toast'); t.textContent='你目前无法取消关注更多账号，请稍后再试。'; document.body.appendChild(t); setTimeout(()=>t.remove(),3000); return; }
        if(window.__REVERT.has(i)) fetch('/__revert/'+i);  // 服务器根本没执行取关
        GONE.add(i); fetch('/__unfollow/'+i); if(window.__STUCK.has(i)) return; fb.setAttribute('data-testid',(1000+i)+'-follow'); fb.textContent='关注';
        if(window.__REVERT.has(i)) setTimeout(()=>{ GONE.delete(i); fb.setAttribute('data-testid',(1000+i)+'-unfollow'); fb.textContent='正在关注'; },500);
        if(window.__FLICKER.has(i)){ const html=main.innerHTML; main.innerHTML='<div style="height:500px">loading</div>'; setTimeout(()=>{ if(location.pathname==='/u'+i) profile(main,i); },2200); } };
      setTimeout(()=>document.body.appendChild(sh),200); };
    document.getElementById('more').onclick=()=>{
      const m=document.createElement('div'); m.setAttribute('role','menu'); m.style.cssText='position:fixed;top:100px;right:320px;background:#fff;border:1px solid #ccc';
      m.innerHTML='<div role="menuitem" id="mi-l">从列表中添加/移除 @u'+i+'</div><div role="menuitem" data-testid="block" id="mi-b">屏蔽 @u'+i+'</div><div role="menuitem" data-testid="report" id="mi-r">举报 @u'+i+'</div><div role="menuitem">复制链接</div>';
      document.body.appendChild(m);
      const close=()=>m.remove();
      m.querySelector('#mi-l').onclick=()=>{ close(); const dl=document.createElement('div'); dl.setAttribute('role','dialog');
        dl.innerHTML=['L1','L2','L3'].map(n=>'<div>'+n+'<div role="checkbox" aria-checked="'+st.lists.includes(n)+'" data-n="'+n+'">✓</div></div>').join('')+'<button>保存</button>';
        dl.querySelectorAll('[role=checkbox]').forEach(c=>c.onclick=()=>c.setAttribute('aria-checked',c.getAttribute('aria-checked')==='true'?'false':'true'));
        dl.querySelector('button').onclick=()=>{ st.lists=[...dl.querySelectorAll('[role=checkbox][aria-checked=true]')].map(c=>c.dataset.n); act('lists/'+i+'/'+st.lists.join(',')); dl.remove(); };
        setTimeout(()=>document.body.appendChild(dl),300); };
      m.querySelector('#mi-b').onclick=()=>{ close(); const sh=document.createElement('div'); sh.setAttribute('role','dialog');
        sh.innerHTML='<div>屏蔽 @u'+i+'?</div><button data-testid="confirmationSheetConfirm">屏蔽</button><button data-testid="confirmationSheetCancel">取消</button>';
        sh.querySelector('[data-testid=confirmationSheetConfirm]').onclick=()=>{ st.blocked=true; act('block/'+i); sh.remove(); setTimeout(()=>profile(main,i),0); };
        document.body.appendChild(sh); };
      m.querySelector('#mi-r').onclick=()=>{ close(); const dl=document.createElement('div'); dl.setAttribute('role','dialog');
        const opts=window.__NO_SPAM.has(i)?['仇恨言论','其他']:['仇恨言论','垃圾信息','其他'];
        dl.innerHTML='<h2>你为什么要举报</h2>'+opts.map(o=>'<label><input type="radio" name="r" value="'+o+'">'+o+'</label>').join('')+'<button data-testid="ChoiceSelectionNextButton" disabled>下一步</button>';
        dl.querySelectorAll('input').forEach(r=>r.onchange=()=>{dl.querySelector('button').disabled=false;});
        dl.querySelector('button').onclick=()=>{ const v=dl.querySelector('input:checked').value; dl.innerHTML='<div>感谢你的举报</div><button>完成</button>';
          dl.querySelector('button').onclick=()=>{ act('report/'+i+'/'+encodeURIComponent(v)); dl.remove(); }; };
        setTimeout(()=>document.body.appendChild(dl),400); };
    };
  },400);
}
addEventListener('popstate',route); route();
</script></body></html>"""

def app_html():
    return APP.replace('__TW__', json.dumps([{'id': x['id'], 'sn': x['sn'], 'name': x['name'], 'at': x['at']} for x in TW])).replace('__N__', str(N)).replace('__F__', json.dumps(sorted(S['follows']))).replace('__G__', json.dumps(sorted(S['unfollowed_by_me']))).replace('__NOSPAM__', json.dumps(sorted(S['no_spam'])))

def api_body(req_url):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(req_url).query)
    v = json.loads(q['variables'][0]); f = json.loads(q['features'][0])
    if S['need_feature'] and 'brand_new_feature_x' not in f:
        return 400, json.dumps({'errors': [{'message': 'The following features cannot be null: brand_new_feature_x'}]})
    ids = [i for i in range(N) if i not in S['unfollowed_by_me']]
    start = int(v.get('cursor') or 0); page = ids[start:start + v['count']]
    entries = []
    for i in page:
        r = {'__typename': 'User', 'rest_id': str(1000 + i), 'core': {'name': 'User %d' % i, 'screen_name': 'u%d' % i},
             'relationship_perspectives': {'followed_by': i in S['follows'], 'following': True}, 'legacy': {'statuses_count': S['posts'][i]}, 'is_blue_verified': i % 4 == 0}
        if i % 7 == 0:  # 旧字段位置
            r = {'__typename': 'User', 'rest_id': str(1000 + i), 'legacy': {'name': 'User %d' % i, 'screen_name': 'u%d' % i, 'followed_by': i in S['follows'], 'verified': i % 4 == 0, 'statuses_count': S['posts'][i]}}
        entries.append({'entryId': 'user-%d' % (1000 + i), 'content': {'itemContent': {'user_results': {'result': r}}}})
    nxt = start + len(page)
    entries.append({'entryId': 'cursor-bottom-x', 'content': {'cursorType': 'Bottom', 'value': str(nxt) if nxt < len(ids) else str(start)}})
    entries.append({'entryId': 'cursor-top-x', 'content': {'cursorType': 'Top', 'value': '0'}})
    return 200, json.dumps({'data': {'user': {'result': {'timeline': {'timeline': {'instructions': [{'type': 'TimelineAddEntries', 'entries': entries}]}}}}}})

def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg, flush=True)
    if not cond: raise SystemExit(1)

async def wait_idle(root, sec=240):
    for _ in range(sec * 2):
        await asyncio.sleep(0.5)
        if not await root.locator('#scan').is_disabled(): return
    raise SystemExit('FAIL 等待扫描超时')

async def wait_rep(root, sec=300):
    for _ in range(sec * 2):
        await asyncio.sleep(0.5)
        if not await root.locator('#rscan').is_disabled(): return
    raise SystemExit('FAIL 等待回帖统计超时')

async def rep_rows(root):
    out = []
    for r in await root.locator('.row').evaluate_all("els=>els.map(e=>({h:e.dataset.h, rk:e.querySelector('.rk').textContent, t:e.querySelector('.hd2 .tag').textContent}))"):
        m = re.search(r'(\d+) 条', r['t'])
        out.append((r['h'].lstrip('@'), int(m.group(1)) if m else None, int(r['rk'])))
    return out

async def scenario_f(page, root, sw, errors):
    # 场景 F：回帖排名
    keys = set(await sw.evaluate("new Promise(r=>chrome.storage.local.get('xfc:tester',v=>r(Object.keys(v['xfc:tester'].users))))"))
    await root.locator('.tab[data-t="rep"]').click()
    em = await root.locator('#list').inner_text()
    check(await root.locator('#rtools').is_visible() and not await root.locator('#bulk').is_visible() and not await root.locator('#hidel').is_visible() and '还没统计过' in em,
          '「回帖排名」标签：显示统计工具栏，隐藏批量取关和「隐藏已处理」，未统计时有提示')
    path0 = urllib.parse.urlparse(page.url).path
    S['search_calls'] = 0
    await root.locator('#rscan').click(); await asyncio.sleep(0.5); await wait_rep(root)
    exp, total = expected_counts(30, keys)
    prog = await root.locator('#prog').inner_text(); meta = await root.locator('#rmeta').inner_text(); print('  回帖1:', prog, '|', meta[:90])
    rows = await rep_rows(root)
    got = {h: n for h, n, _ in rows}
    check('读取完成' in prog and got == exp, f'近 30 天每人回帖条数与合成数据一致（{sum(exp.values())} 条，{sum(1 for v in exp.values() if v)} 人）')
    check(f'共收到 {total} 条回帖' in meta and f'你关注的人回了 {sum(exp.values())} 条' in meta, '汇总：总回帖含陌生人、不含自己回自己')
    check('stranger1' not in got and 'tester' not in got and 'quoted_guy' not in got, '没关注的人、自己不进排名')
    ns = [n for _, n, _ in rows]
    check(ns == sorted(ns, reverse=True) and ns[0] == max(exp.values()), '默认从高到低')
    ranks_ok = all(rk == 1 + sum(1 for v in ns if v > n) for _, n, rk in rows)
    check(ranks_ok, '名次按条数并列计算（条数相同名次相同）')
    check(urllib.parse.urlparse(page.url).path == path0 and S['search_calls'] <= -(-total // 20) + 3, f'接口方式不跳页面，按页读取（{S["search_calls"]} 次请求）')
    await root.locator('#rord').click(); await asyncio.sleep(0.3)
    rows2 = await rep_rows(root); ns2 = [n for _, n, _ in rows2]
    check(ns2 == sorted(ns2) and ns2[0] == 0 and '从低到高' in await root.locator('#rord').inner_text() and len(rows2) == len(keys), '切换后从低到高，0 条的排最前，人数不变')
    await root.locator('#q').fill('u1'); await asyncio.sleep(0.2)
    rq = await rep_rows(root); await root.locator('#q').fill('')
    check(rq and all('u1' in h for h, _, _ in rq), '搜索框可过滤排名')
    async with page.expect_download() as dl:
        await root.locator('#csv').click()
    body = open(await (await dl.value).path(), encoding='utf-8-sig', newline='').read()
    check('回帖排名_近30天' in (await dl.value).suggested_filename and '回帖条数' in body and body.count('\r\n') == len(keys), f'导出回帖排名表格（{body.count(chr(13)+chr(10))} 行数据）')
    # 7 天
    await root.locator('#rdays').select_option('7'); await asyncio.sleep(0.2)
    check('点「统计回帖」更新' in await root.locator('#rmeta').inner_text(), '换了时间范围会提示重新统计')
    await root.locator('#rscan').click(); await asyncio.sleep(0.5); await wait_rep(root)
    exp7, _ = expected_counts(7, keys); got7 = {h: n for h, n, _ in await rep_rows(root)}
    check(got7 == exp7 and sum(exp7.values()) < sum(exp.values()), f'近 7 天统计正确（{sum(exp7.values())} 条）')
    # 重开页面：排序和天数记住，结果还在
    await page.goto('https://x.com/home'); await page.wait_for_selector('#xfc-root', state='attached')
    await root.locator('#fab').click(); await asyncio.sleep(1.5)
    await root.locator('.tab[data-t="rep"]').click(); await asyncio.sleep(0.3)
    got7b = {h: n for h, n, _ in await rep_rows(root)}
    check(await root.locator('#rdays').input_value() == '7' and '从低到高' in await root.locator('#rord').inner_text() and got7b == exp7, '刷新后记住天数、排序，统计结果还在')
    # 搜索接口不可用 → 搜索页滚动读取
    S['search_ok'] = False
    await root.locator('#rdays').select_option('30'); await root.locator('#rord').click(); await asyncio.sleep(0.2)
    await root.locator('#rscan').click(); await asyncio.sleep(0.5); await wait_rep(root, 400)
    prog = await root.locator('#prog').inner_text(); print('  回帖2:', prog)
    exp, _ = expected_counts(30, keys); got = {h: n for h, n, _ in await rep_rows(root)}
    bad = {k: (got.get(k), v) for k, v in exp.items() if got.get(k) != v}
    check(got == exp and ('已读到搜索结果底部' in prog or '读取完成' in prog), f'接口读不了时改用搜索页滚动，结果一致（不一致 {len(bad)} 人 {list(bad.items())[:3]}）')
    check(urllib.parse.urlparse(page.url).path == '/home', '滚动读完自动回到原来的页面')
    method = await sw.evaluate("new Promise(r=>chrome.storage.local.get('xfc:rep:tester',v=>r(v['xfc:rep:tester'].method)))")
    check(method == 'scroll', '这次确实走的是搜索页滚动方式: ' + str(method))
    await root.locator('.tab[data-t="rep"]').click(); await asyncio.sleep(0.3)
    await page.screenshot(path=str(pathlib.Path(tempfile.gettempdir()) / 'xfc-rep-tab.png'))
    S['search_ok'] = True
    check(not errors, '页面无报错 ' + str(errors))
    await root.locator('.tab[data-t="nfb"]').click()

async def main():
    profile = tempfile.mkdtemp(prefix='xfc-profile-')
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(profile, executable_path=str(CHROME) if CHROME else None, headless=True,
            args=[f'--disable-extensions-except={EXT}', f'--load-extension={EXT}'], viewport={'width': 1280, 'height': 900}, accept_downloads=True)
        await ctx.add_cookies([{'name': 'ct0', 'value': 'csrf123', 'domain': '.x.com', 'path': '/', 'secure': True},
                               {'name': 'twid', 'value': 'u%3D999', 'domain': '.x.com', 'path': '/', 'secure': True}])
        bad_headers = []
        async def route(r):
            u = r.request.url
            if u.startswith('https://abs.twimg.com/responsive-web/client-web/main.test123.js'):
                return await r.fulfill(status=200, content_type='application/javascript', body=MAINJS, headers={'access-control-allow-origin': '*'})
            if u.startswith('https://x.com/i/api/graphql/') and QIDU in u:
                S['apiu_calls'] = S.get('apiu_calls', 0) + 1
                if S.get('apiu_off'): return await r.fulfill(status=404, body='')
                sn = json.loads(urllib.parse.parse_qs(urllib.parse.urlparse(u).query)['variables'][0])['screen_name']
                i = int(sn.lstrip('u')); fol = i not in S['unfollowed_by_me'] and i not in (set(S['unf']) - S.setdefault('reverted', set()))
                return await r.fulfill(status=200, content_type='application/json', body=json.dumps({'data': {'user': {'result': {'__typename': 'User', 'rest_id': str(1000 + i), 'legacy': {'screen_name': sn}, 'relationship_perspectives': {'following': fol}}}}}))
            if u.startswith('https://x.com/i/api/graphql/') and QIDS in u:
                S['search_calls'] += 1
                h = r.request.headers
                if h.get('authorization') != 'Bearer ' + BEARER or h.get('x-csrf-token') != 'csrf123': bad_headers.append(u); return await r.fulfill(status=403, body='{}')
                if not S['search_ok']: return await r.fulfill(status=404, body='')
                st, body = search_body(u)
                return await r.fulfill(status=st, content_type='application/json', body=body)
            if u.startswith('https://x.com/__revert/'):
                S.setdefault('reverted', set()).add(int(u.rsplit('/', 1)[1])); return await r.fulfill(status=200, body='ok')
            if u.startswith('https://x.com/i/api/graphql/'):
                S['api_calls'] += 1
                h = r.request.headers
                if h.get('authorization') != 'Bearer ' + BEARER or h.get('x-csrf-token') != 'csrf123': bad_headers.append(u); return await r.fulfill(status=403, body='{}')
                if not S['api_ok'] or QID not in u: return await r.fulfill(status=404, body='')
                st, body = api_body(u)
                return await r.fulfill(status=st, content_type='application/json', body=body)
            if u.startswith('https://x.com/__act/'):
                S['acts'].append(urllib.parse.unquote(u.split('/__act/', 1)[1])); return await r.fulfill(status=200, body='ok')
            if u.startswith('https://x.com/__unfollow/'):
                S['unf'].append(int(u.rsplit('/', 1)[1])); return await r.fulfill(status=200, body='ok')
            if re.match(r'https://x\.com/', u):
                return await r.fulfill(status=200, content_type='text/html', body=app_html())
            return await r.abort()
        await ctx.route('**/*', route)
        errors = []
        page = await ctx.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        def on_dialog(d):
            S['dialogs'].append(d.message)
            if S.get('reject_next'):
                S['reject_next'] = False; asyncio.ensure_future(d.dismiss())
            else:
                asyncio.ensure_future(d.accept())
        page.on('dialog', on_dialog)
        await page.goto('https://x.com/home')
        await page.wait_for_selector('#xfc-root', state='attached', timeout=15000)
        root = page.locator('#xfc-root')

        # 场景 A1：在首页点一次「回关检查」→ 自动开始读取，不滚动、不跳页面
        await root.locator('#fab').click()
        await asyncio.sleep(0.5)
        await wait_idle(root)
        prog = await root.locator('#prog').inner_text()
        print('  扫描1:', prog)
        nfb = N - len(S['follows'])
        check('读取完成' in prog and f'共关注 {N} 人' in prog and f'没回关你的 {nfb} 人' in prog, '点一次就自动扫描完成，人数正确')
        check(urllib.parse.urlparse(page.url).path == '/home', '扫描时没跳去关注列表页')
        check(await page.evaluate('window.__scrolls') == 0, '扫描过程没有滚动页面')
        check(S['api_calls'] >= 3 and not bad_headers, f'按页读取接口（{S["api_calls"]} 次），带上了登录凭据头，缺失特性自动补上重试')
        rows = await root.locator('.row .hd2').all_inner_texts()
        check(len(rows) == nfb and not any('sidebar_suggest' in r for r in rows) and '@u0' not in rows, '名单不含关注了你的人和侧栏推荐')
        check('（0）' in await root.locator('#t-unf').inner_text(), '首次扫描不误报取关')
        if os.environ.get('XFC_REP_ONLY'):
            sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
            await scenario_f(page, root, sw, errors)
            await page.screenshot(path=str(pathlib.Path(tempfile.gettempdir()) / 'xfc-rep.png'))
            await ctx.close(); print('ALL PASS (F only)'); return
        nbv = sum(1 for i in range(N) if i % 4)
        await root.locator('.tab[data-t="nbv"]').click()
        t = await root.locator('#t-nbv').inner_text(); nb_rows = await root.locator('.row .hd2').all_inner_texts()
        check(f'（{nbv}）' in t and len(nb_rows) == nbv and all(int(re.match(r'@u(\d+)', r).group(1)) % 4 for r in nb_rows), f'非蓝V {t}，新旧字段都识别，蓝V不在名单')
        await root.locator('.tab[data-t="nfb"]').click()

        # 场景 A2：去取关 → 直接跳到主页、高亮按钮；用户点按钮确认后自动标已处理
        await page.evaluate('window.__marker=42')
        await root.locator('#q').fill('u250')
        await root.locator('.row', has_text='@u250').locator('[data-a="go"]').first.click()
        for _ in range(40):
            await asyncio.sleep(0.25)
            if 'ready' in (await root.locator('#curt').inner_text()) or '已高亮' in await root.locator('#curt').inner_text(): break
        cur = await root.locator('#curt').inner_text()
        hl = await page.evaluate("()=>{const b=document.querySelector('[data-xfc-hl]'); if(!b) return null; const r=b.getBoundingClientRect(); return {id:b.dataset.testid, top:r.top, bottom:r.bottom}}")
        check(urllib.parse.urlparse(page.url).path == '/u250' and hl and hl['id'] == '1250-unfollow' and 0 <= hl['top'] and hl['bottom'] <= 900, f'直接打开 @u250 主页并高亮「正在关注」: {cur} {hl}')
        check(await page.evaluate('window.__marker') == 42, '单页内跳转，页面没有整页刷新')
        await page.click('#fb')
        await page.click('[data-testid="confirmationSheetConfirm"]')
        for _ in range(20):
            await asyncio.sleep(0.25)
            if '已取关' in await root.locator('#curt').inner_text(): break
        check('已取关' in await root.locator('#curt').inner_text(), '你点了取关后，插件自动识别并标记已处理')
        await root.locator('#q').fill('')
        rows2 = await root.locator('.row .hd2').all_inner_texts()
        # 下一个
        first_left = (await root.locator('.row:not(.done) .hd2').first.inner_text()).split('2026')[0]
        await root.locator('#next').click()
        for _ in range(40):
            await asyncio.sleep(0.25)
            if '已高亮' in await root.locator('#curt').inner_text(): break
        cur2 = await root.locator('#curt').inner_text()
        check('已高亮' in cur2 and '@u250' not in cur2, '「下一个」直接跳到下一位并高亮: ' + cur2)
        await root.locator('#stop').click()

        # 场景 A3：u3、u6 取关了你，你取关了 u250 → 再扫描
        S['follows'] -= {3, 6}; S['unfollowed_by_me'].add(250)
        await root.locator('#scan').click(); await asyncio.sleep(0.5); await wait_idle(root)
        prog2 = await root.locator('#prog').inner_text()
        print('  扫描2:', prog2)
        check('新发现 2 人取关了你' in prog2 and f'共关注 {N-1} 人' in prog2, '第二次扫描发现 2 人取关')
        unf = await root.locator('.row .hd2').all_inner_texts()
        check(len(unf) == 2 and any(x.startswith('@u3') for x in unf) and any(x.startswith('@u6') for x in unf), '取关名单是 u3/u6')


        # 场景 C：取关了我 → 一键清理（移出列表 + 屏蔽 + 举报垃圾信息）
        check(await root.locator('.row', has_text='@u3').locator('[data-a="clean"]').count() == 1, '取关名单每行有「一键清理」按钮')
        await root.locator('.tab[data-t="nfb"]').click()
        check(await root.locator('[data-a="clean"]').count() == 0, '「没回关我」名单不显示一键清理')
        await root.locator('.tab[data-t="unf"]').click()
        nd = len(S['dialogs'])
        await root.locator('.row', has_text='@u3').locator('[data-a="clean"]').click()
        for _ in range(80):
            await asyncio.sleep(0.25)
            if '已全部完成' in await root.locator('#curt').inner_text(): break
        cur = await root.locator('#curt').inner_text(); print('  清理u3:', cur)
        check(len(S['dialogs']) == nd + 1 and '屏蔽' in S['dialogs'][-1] and '举报' in S['dialogs'][-1], '动手前先弹确认框')
        check('已全部完成' in cur and '已从你的 1 个列表中移除' in cur and '已屏蔽' in cur and '已举报为垃圾信息' in cur, '三步全部完成')
        check(S['acts'][-3:] == ['lists/3/', 'block/3', 'report/3/垃圾信息'], 'X 页面收到：移出全部列表→屏蔽→举报选了垃圾信息 ' + str(S['acts']))
        check('（1）' in await root.locator('#t-unf').inner_text(), '清理完自动标记已处理，取关计数减 1')
        # C2：举报窗口里没有「垃圾信息」→ 停下交给你手动，不乱点、不标记已处理
        n_acts = len(S['acts'])
        await root.locator('.row', has_text='@u6').locator('[data-a="clean"]').click()
        for _ in range(80):
            await asyncio.sleep(0.25)
            if '手动' in await root.locator('#curt').inner_text(): break
        cur6 = await root.locator('#curt').inner_text(); print('  清理u6:', cur6)
        check('没找到「垃圾信息」' in cur6 and '手动' in cur6 and await page.locator('[data-xfc-hl]').count() >= 1, '找不到垃圾信息选项时停下并红框标出举报窗口')
        check(S['acts'][n_acts:] == ['lists/6/', 'block/6'] and not any(a.startswith('report/6') for a in S['acts']), '前两步完成、举报没有乱选 ' + str(S['acts'][n_acts:]))
        check('（1）' in await root.locator('#t-unf').inner_text(), '没做完的不标记已处理')
        # C3：确认框点取消 → 什么都不做
        S['reject_next'] = True; n_acts = len(S['acts']); nd = len(S['dialogs'])
        await root.locator('.row', has_text='@u6').locator('[data-a="clean"]').click()
        await asyncio.sleep(3)
        check(len(S['dialogs']) == nd + 1 and len(S['acts']) == n_acts, '确认框点取消就什么都不做')
        # 场景 B：接口失效 → 自动改用滚动
        S['api_ok'] = False
        await page.goto('https://x.com/home'); await page.wait_for_selector('#xfc-root', state='attached')
        await root.locator('#fab').click(); await asyncio.sleep(1)
        await root.locator('#scan').click(); await asyncio.sleep(0.5); await wait_idle(root, 400)
        prog3 = await root.locator('#prog').inner_text()
        print('  扫描3:', prog3)
        check('已扫到列表底部' in prog3 and f'共关注 {N-1} 人' in prog3 and f'没回关你的 {N-1-(len(S["follows"]))} 人' in prog3, '接口不可用时自动改用滚动方式并扫完整')
        t3 = await root.locator('#t-nbv').inner_text()
        check(f'（{sum(1 for i in range(N) if i % 4 and i not in (250, 3))}）' in t3, '滚动方式也能识别蓝V（u3 已清理计入已处理）: ' + t3)

        # 场景 E：5天没动态（发帖总数连续 5 天没变）
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
        await root.locator('.tab[data-t="idl"]').click()
        t = await root.locator('#t-idl').inner_text(); em = await root.locator('#list').inner_text()
        check('（0）' in t and '开始记录' in em and '后能看到结果' in em, f'刚开始记录时不误报，提示何时出结果: {t} / {em[:40]}')
        # 模拟过了 6 天：把记录时间往前拨 6 天；u9、u12 期间发了新帖
        await sw.evaluate("""new Promise(r=>chrome.storage.local.get('xfc:tester',v=>{const d=v['xfc:tester'];
          for(const u of Object.values(d.users)) if(u.postsSince) u.postsSince-=6*864e5; chrome.storage.local.set({'xfc:tester':d},r)}))""")
        S['posts'][9] += 1; S['posts'][12] += 1; S['api_ok'] = True
        await root.locator('#scan').click(); await asyncio.sleep(0.5); await wait_idle(root)
        await root.locator('.tab[data-t="idl"]').click()
        t = await root.locator('#t-idl').inner_text(); idl = await root.locator('.row .hd2').all_inner_texts()
        keys = [re.match(r'@u(\d+)', r).group(1) for r in idl]
        print('  5天没动态:', t, idl[:2])
        check('（256）' in t and len(idl) == 256 and '9' not in keys and '12' not in keys and '250' not in keys and '3' not in keys,
              '发了新帖的 u9/u12 不在名单，已取关的 u250、已处理的 u3 不算: ' + t)
        check(all('≥6 天没动态' in r for r in idl) and any('没回关' in r for r in idl), '每行标出至少几天没动态、是否回关')
        check(await root.locator('#bulk').is_visible() and await root.locator('.row [data-a="unf1"]').count() == 256, '「5天没动态」名单可单个/批量一键取关')
        await root.locator('.row').first.locator('[data-a="done"]').click(); await asyncio.sleep(0.3)
        check('（255）' in await root.locator('#t-idl').inner_text(), '点「已处理」计数减 1')
        async with page.expect_download() as dl:
            await root.locator('#csv').click()
        csvp = await (await dl.value).path(); body = open(csvp, encoding='utf-8-sig', newline='').read()
        check('5天没动态' in (await dl.value).suggested_filename and '发帖总数' in body and '至少几天' in body and body.count('\r\n') == 257, f'导出表格含发帖总数、没动态天数（含已处理共 257 行）: {body.count(chr(13)+chr(10))} {body[:120]!r}')
        await root.locator('.tab[data-t="nfb"]').click()

        # 场景 D：一键取关（单个 + 限速批量，最多 20 人，遇限流/回弹/停止就停）
        await sw.evaluate("new Promise(r=>chrome.storage.local.set({'xfc:e2eGapMs':[300,600]},r))")
        async def undone():
            return await root.locator('.row:not(.done)').evaluate_all("els=>els.map(e=>e.dataset.h)")
        async def cur_wait(word, n=240):
            for _ in range(n):
                await asyncio.sleep(0.25)
                t = await root.locator('#curt').inner_text()
                if word in t: return t
            return await root.locator('#curt').inner_text()
        def nid(h): return int(h.lstrip('@u'))
        check(await root.locator('#bulk').is_visible(), '「没回关我」名单显示「一键取关」按钮')
        await root.locator('.tab[data-t="unf"]').click()
        check(not await root.locator('#bulk').is_visible(), '「取关了我」名单不显示批量取关')
        await root.locator('.tab[data-t="nfb"]').click()
        # D1 单个：确认后替你点「正在关注→取消关注」，自动标已处理
        h1 = (await undone())[0]; n_unf = len(S['unf']); nd = len(S['dialogs'])
        await root.locator(f'.row[data-h="{h1}"] [data-a="unf1"]').click()
        t = await cur_wait('已标记')
        check(len(S['dialogs']) == nd + 1 and '取消关注' in S['dialogs'][-1], '单个取关先弹确认框')
        check('已取关' in t and S['unf'][n_unf:] == [nid(h1)] and h1 not in await undone(), f'单个一键取关 {h1} 完成并标记已处理: {t}')
        # D1b 确认框点取消 → 不动
        h2 = (await undone())[0]; S['reject_next'] = True; n_unf = len(S['unf'])
        await root.locator(f'.row[data-h="{h2}"] [data-a="unf1"]').click(); await asyncio.sleep(2.5)
        check(len(S['unf']) == n_unf and h2 in await undone(), '单个取关点取消就什么都不做')
        # D2 批量：第 8 个遇到 X 限流提示 → 前 7 个取关后停下，第 8 个不标记
        lst = await undone(); await page.evaluate(f"window.__RL=new Set([{nid(lst[7])}])"); n_unf = len(S['unf']); nd = len(S['dialogs'])
        await root.locator('#bulk').click()
        t = await cur_wait('已停下', 400); print('  批量1:', t)
        check(len(S['dialogs']) == nd + 1 and '20 人' in S['dialogs'][-1] and 'X 规则' in S['dialogs'][-1], '批量开始前确认框写明人数与风险')
        check(S['unf'][n_unf:] == [nid(h) for h in lst[:7]], '按名单顺序取关前 7 人 ' + str(S['unf'][n_unf:]))
        check('无法取消关注' in t and '本次已取关 7 人' in t and lst[7] in await undone(), '遇到 X 限流提示立即停下，没生效的不标记')
        await asyncio.sleep(3.2)
        # D3 取关后按钮又变回「正在关注」（软限流）→ 停下、不标记
        lst = await undone(); await page.evaluate(f"window.__RL=new Set(); window.__REVERT=new Set([{nid(lst[0])}])")
        await root.locator('#bulk').click()
        t = await cur_wait('已停下', 200); print('  批量2:', t)
        check('仍在关注他' in t and '本次已取关 0 人' in t and lst[0] in await undone(), '取关后被 X 退回（服务器核实）时停下，不标记已处理')
        # D3a 服务器接口查不了时，退回看页面：仍能识别被退回
        S['apiu_off'] = True
        await root.locator('#bulk').click()
        t = await cur_wait('已停下', 200); print('  批量2b:', t)
        check('仍显示「正在关注」' in t and '本次已取关 0 人' in t and lst[0] in await undone(), '接口不可用时靠页面核对，同样停下')
        # D3b 取关后页面短暂重绘读不到按钮、且下方有别人的「正在关注」推荐卡 → 不能误判成被退回
        await page.evaluate("window.__REVERT=new Set(); window.__STRAY=true")
        h3 = (await undone())[0]; await page.evaluate(f"window.__FLICKER=new Set([{nid(h3)}])"); n_unf = len(S['unf'])
        await root.locator(f'.row[data-h="{h3}"] [data-a="unf1"]').click()
        t = await cur_wait('已标记为已处理', 200); print('  重绘:', t)
        check('已取关' in t and '变回' not in t and S['unf'][n_unf:] == [nid(h3)] and h3 not in await undone(), '页面重绘/推荐卡不误报退回')
        await page.evaluate("window.__FLICKER=new Set(); window.__STRAY=false"); S['apiu_off'] = False
        # D3c 页面一直显示「正在关注」（如页面缓存没刷新），但 X 服务器已取关 → 以服务器为准，算成功
        h4 = (await undone())[0]; await page.evaluate(f"window.__STUCK=new Set([{nid(h4)}])"); n_unf = len(S['unf'])
        await root.locator(f'.row[data-h="{h4}"] [data-a="unf1"]').click()
        t = await cur_wait('已标记为已处理', 200); print('  页面卡住:', t)
        check('已取关' in t and S['unf'][n_unf:] == [nid(h4)] and h4 not in await undone(), '页面显示没变但服务器已取关 → 判成功')
        await page.evaluate("window.__STUCK=new Set()")
        # D4 正常跑：一次最多 20 人（上一位被 X 退回、仍显示「正在关注」→ 这次照常取关）
        await page.evaluate("window.__REVERT=new Set()")
        lst = await undone(); n_unf = len(S['unf'])
        await root.locator('#bulk').click()
        t = await cur_wait('完成', 600); print('  批量3:', t)
        left = await undone()
        check('本次已取关 20 人' in t and S['unf'][n_unf:] == [nid(h) for h in lst[:20]] and left[0] == lst[20], '一次最多处理 20 人，第 21 人留着')
        # D5 中途点停止
        n_unf = len(S['unf'])
        await root.locator('#bulk').click()
        for _ in range(200):
            await asyncio.sleep(0.1)
            if len(S['unf']) >= n_unf + 2: break
        await root.locator('#stop').click()
        t = await cur_wait('已停下', 100); await asyncio.sleep(2); print('  批量4:', t)
        check('你点了停止' in t and len(S['unf']) - n_unf in (2, 3), f'点停止后不再继续（本次 {len(S["unf"]) - n_unf} 人）')
        check(not await root.locator('#bulk').is_disabled(), '停止后可以再次开始')
        check(not errors, '页面无报错 ' + str(errors))
        await scenario_f(page, root, sw, errors)
        await page.evaluate("history.pushState({},'','/home'); dispatchEvent(new PopStateEvent('popstate'))")
        await asyncio.sleep(0.6)
        await page.screenshot(path=str(EXT.parent / 'panel-v11.png'))
        await ctx.close()
    print('ALL PASS')

asyncio.run(main())
