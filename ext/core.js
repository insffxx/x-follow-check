/* X 回关检查 · 纯逻辑（不碰存储和网络，便于测试） */
(function (root) {
  'use strict';
  const USER_RE = /^[A-Za-z0-9_]{1,15}$/;
  const FOLLOWS_YOU_RE = /^(Follows you|关注了你|关注你|正在关注你|フォローされています|Te sigue|Vous suit|Folgt dir|Segue você)$/i;

  function followingOwner(pathname) {
    const m = String(pathname || '').match(/^\/([A-Za-z0-9_]{1,15})\/following\/?$/);
    return m ? m[1] : null;
  }

  function extractAccount(cell, origin) {
    const nameArea = cell.querySelector('[data-testid="User-Name"]') || cell;
    const candidates = [...nameArea.querySelectorAll('a[href]')].map((a) => {
      let path;
      try { path = new URL(a.getAttribute('href'), origin).pathname; } catch { return null; }
      const m = path.match(/^\/([A-Za-z0-9_]{1,15})\/?$/);
      if (!m || !USER_RE.test(m[1])) return null;
      return { username: m[1], text: (a.innerText || a.textContent || '').trim(), anchor: a };
    }).filter(Boolean);
    const account = candidates.find((c) => c.text.replace(/\s/g, '').includes('@' + c.username))
      || candidates.find((c) => c.anchor.matches('[tabindex="-1"]'))
      || (nameArea !== cell ? candidates[0] : null);
    if (!account) return null;
    const display = candidates.find((c) => c.username.toLowerCase() === account.username.toLowerCase()
      && c.text && !c.text.startsWith('@'));
    let name = (display && display.text || '').split('\n')[0].trim();
    if (!name || name === '@' + account.username) {
      const raw = (nameArea.innerText || nameArea.textContent || '').split('\n').map((s) => s.trim());
      name = raw.find((s) => s && s !== '@' + account.username && !FOLLOWS_YOU_RE.test(s)) || account.username;
    }
    const verified = !!nameArea.querySelector('[data-testid="icon-verified"], svg[aria-label="认证账号"], svg[aria-label="Verified account"]');
    return { key: account.username.toLowerCase(), name, handle: '@' + account.username, url: 'https://x.com/' + account.username, verified };
  }

  function followsYou(cell) {
    if (cell.querySelector('[data-testid="userFollowIndicator"]')) return true;
    return [...cell.querySelectorAll('span')].some((el) => FOLLOWS_YOU_RE.test((el.innerText || el.textContent || '').trim()));
  }

  /**
   * 合并一次扫描结果。
   * prev: 上次保存的数据 {users:{key:{name,handle,url,followsYou,firstFollowedBackAt?}}, unfollowEvents:[...]}
   * scanned: 本次看到的 Map/对象 key -> {name,handle,url,followsYou}
   * complete: 本次是否扫到底。扫完整才删除列表里已经没有的人（说明你已经取关了对方）。
   * 返回 {data, newUnfollowers}
   */
  function mergeScan(prev, scanned, complete, now) {
    const prevUsers = (prev && prev.users) || {};
    const events = ((prev && prev.unfollowEvents) || []).map((e) => Object.assign({}, e));
    const done = Object.assign({}, (prev && prev.done) || {});
    const users = complete ? {} : Object.assign({}, prevUsers);
    const newUnfollowers = [];
    const entries = scanned instanceof Map ? [...scanned.entries()] : Object.entries(scanned || {});
    for (const [key, u] of entries) {
      const old = prevUsers[key];
      if (old && old.followsYou === true && u.followsYou === false) {
        const ev = { key, name: u.name, handle: u.handle, url: u.url, at: now };
        events.push(ev); newUnfollowers.push(ev);
        delete done['unf:' + key];
      }
      if (u.followsYou) delete done['nfb:' + key];
      if (u.verified) delete done['nbv:' + key];
      users[key] = { name: u.name, handle: u.handle, url: u.url, followsYou: !!u.followsYou, verified: !!u.verified };
      // 发帖总数（含回复、转帖）：数字没变就沿用「从何时起没变」，变了就从现在重新算。滚动方式拿不到这个数，沿用旧记录。
      if (typeof u.posts === 'number') {
        const same = old && old.posts === u.posts && old.postsSince;
        users[key].posts = u.posts;
        users[key].postsSince = same ? old.postsSince : now;
        if (!same) delete done['idl:' + key];
      } else if (old && typeof old.posts === 'number') {
        users[key].posts = old.posts; users[key].postsSince = old.postsSince;
      }
    }
    // 已不在关注列表里的人：取关事件保留，但标记为“你已取关”。
    for (const ev of events) {
      ev.stillFollowing = Object.prototype.hasOwnProperty.call(users, ev.key);
      ev.followsAgain = !!(users[ev.key] && users[ev.key].followsYou);
    }
    return {
      data: { users, unfollowEvents: events.slice(-500), done, lastScanAt: now, lastScanComplete: !!complete, lastScanCount: entries.length },
      newUnfollowers,
    };
  }

  function nonVerified(data) {
    return Object.entries((data && data.users) || {})
      .filter(([, u]) => u.verified === false)
      .map(([key, u]) => Object.assign({ key }, u))
      .sort((a, b) => a.handle.localeCompare(b.handle));
  }

  const IDLE_DAYS = 5;
  /** 发帖数连续 ≥ days 天没变的人（没动态时间最长的排前面）。 */
  function inactive(data, now, days) {
    const lim = (days || IDLE_DAYS) * 864e5;
    return Object.entries((data && data.users) || {})
      .filter(([, u]) => typeof u.posts === 'number' && u.postsSince && now - u.postsSince >= lim)
      .map(([key, u]) => Object.assign({ key, idleDays: Math.floor((now - u.postsSince) / 864e5) }, u))
      .sort((a, b) => a.postsSince - b.postsSince || a.handle.localeCompare(b.handle));
  }
  /** 最早开始记录发帖数的时间（没记录过返回 0）。 */
  function postsTrackedSince(data) {
    let t = 0;
    for (const u of Object.values((data && data.users) || {})) if (typeof u.posts === 'number' && u.postsSince && (!t || u.postsSince < t)) t = u.postsSince;
    return t;
  }

  function nonFollowers(data) {
    return Object.entries((data && data.users) || {})
      .filter(([, u]) => !u.followsYou)
      .map(([key, u]) => Object.assign({ key }, u))
      .sort((a, b) => a.handle.localeCompare(b.handle));
  }

  /**
   * 解析 X 网页版「Following」接口的一页结果（兼容新旧两种字段位置）。
   * 返回 {users:[{key,name,handle,url,followsYou,known}], bottom:游标或null}
   */
  function parseFollowingPage(json) {
    const out = { users: [], bottom: null };
    const tl = json && json.data && json.data.user && json.data.user.result &&
      (json.data.user.result.timeline && json.data.user.result.timeline.timeline || json.data.user.result.timeline_v2 && json.data.user.result.timeline_v2.timeline);
    const instructions = (tl && tl.instructions) || [];
    const entries = [];
    for (const ins of instructions) {
      if (Array.isArray(ins.entries)) entries.push(...ins.entries);
      if (ins.entry) entries.push(ins.entry);
    }
    for (const e of entries) {
      const c = e && e.content || {};
      if (c.cursorType === 'Bottom' || /^cursor-bottom/.test(e.entryId || '')) { out.bottom = c.value || null; continue; }
      let r = c.itemContent && c.itemContent.user_results && c.itemContent.user_results.result;
      if (r && r.__typename === 'UserWithVisibilityResults' && r.user) r = r.user;
      if (!r || r.__typename === 'UserUnavailable') continue;
      const legacy = r.legacy || {};
      const core = r.core || {};
      const sn = core.screen_name || legacy.screen_name;
      if (!sn || !USER_RE.test(sn)) continue;
      const rp = r.relationship_perspectives || {};
      const verified = r.is_blue_verified === true || legacy.verified === true || !!(r.verification && r.verification.verified);
      const posts = typeof legacy.statuses_count === 'number' ? legacy.statuses_count : undefined;
      let fy = legacy.followed_by;
      if (typeof fy !== 'boolean') fy = rp.followed_by;
      out.users.push({
        key: sn.toLowerCase(), name: core.name || legacy.name || sn, handle: '@' + sn,
        url: 'https://x.com/' + sn, followsYou: fy === true, known: typeof fy === 'boolean', verified, posts,
      });
    }
    return out;
  }

  /** 从 X 的前端脚本里找某个接口的 queryId 与网页版公开 bearer。 */
  function findQueryId(jsText, op) {
    const re = new RegExp('queryId:"([A-Za-z0-9_-]{10,40})",operationName:"' + op + '"');
    const m = String(jsText).match(re);
    return m ? m[1] : null;
  }
  function findBearer(jsText) {
    const m = String(jsText).match(/"(AAAAAAAAAAAAAAAAAAAAA[A-Za-z0-9%]{40,140})"/);
    return m ? m[1] : null;
  }
  function missingFeatures(errText) {
    const m = String(errText || '').match(/features cannot be null:\s*([A-Za-z0-9_,\s]+)/i);
    return m ? m[1].split(',').map((s) => s.trim()).filter(Boolean) : [];
  }

  function csv(rows, cols) {
    const q = (v) => {
      let s = String(v == null ? '' : v);
      if (/^[\s]*[=+\-@\t\r]/.test(s)) s = "'" + s;
      return '"' + s.replace(/"/g, '""') + '"';
    };
    return '\uFEFF' + [cols.map((c) => q(c[0])).join(','), ...rows.map((r) => cols.map((c) => q(r[c[1]])).join(','))].join('\r\n');
  }

  // ---------- 回帖排名 ----------
  /** X 搜索的 since: 用 UTC 日期（含当天），取 sinceTs 所在那天。 */
  function sinceDate(ts) { return new Date(ts).toISOString().slice(0, 10); }

  function tweetAuthor(r) {
    let u = r && r.core && r.core.user_results && r.core.user_results.result;
    if (u && u.__typename === 'UserWithVisibilityResults' && u.user) u = u.user;
    if (!u) return null;
    const sn = (u.core && u.core.screen_name) || (u.legacy && u.legacy.screen_name);
    if (!sn || !USER_RE.test(sn)) return null;
    return { key: sn.toLowerCase(), handle: '@' + sn, name: (u.core && u.core.name) || (u.legacy && u.legacy.name) || sn };
  }
  /**
   * 解析 X 网页版「SearchTimeline」接口的一页（最新）。
   * 返回 {ok:是否认出时间线结构, tweets:[{id,key,handle,name,at}], bottom:下一页游标或null}
   */
  function parseSearchPage(json) {
    const out = { ok: false, tweets: [], bottom: null };
    const tl = json && json.data && json.data.search_by_raw_query && json.data.search_by_raw_query.search_timeline &&
      json.data.search_by_raw_query.search_timeline.timeline;
    const instructions = (tl && tl.instructions) || null;
    if (!Array.isArray(instructions)) return out;
    out.ok = true;
    const entries = [];
    for (const ins of instructions) {
      if (Array.isArray(ins.entries)) entries.push(...ins.entries);
      if (ins.entry) entries.push(ins.entry);
    }
    const take = (ic) => {
      let r = ic && ic.tweet_results && ic.tweet_results.result;
      if (r && r.__typename === 'TweetWithVisibilityResults' && r.tweet) r = r.tweet;
      if (!r || !(r.legacy || r.rest_id)) return;
      const a = tweetAuthor(r);
      if (!a) return;
      const id = String(r.rest_id || (r.legacy && r.legacy.id_str) || '');
      const at = Date.parse((r.legacy && r.legacy.created_at) || '') || 0;
      if (id) out.tweets.push(Object.assign({ id, at }, a));
    };
    for (const e of entries) {
      const c = (e && e.content) || {};
      if (c.cursorType === 'Bottom' || /^cursor-bottom/.test(e.entryId || '')) { out.bottom = c.value || null; continue; }
      if (c.itemContent) take(c.itemContent);
      if (Array.isArray(c.items)) for (const it of c.items) take(it && it.item && it.item.itemContent);
    }
    return out;
  }

  /** 页面上一条帖子（article[data-testid=tweet]）→ {id,key,handle,name,at}；滚动后备方式用。 */
  function tweetFromArticle(article, origin) {
    const a = extractAccount(article, origin);
    const tm = article.querySelector('time[datetime]');
    const link = tm && tm.closest('a[href*="/status/"]');
    const m = link && (link.getAttribute('href') || '').match(/\/status\/(\d+)/);
    if (!a || !m) return null;
    return { id: m[1], key: a.key, handle: a.handle, name: a.name, at: Date.parse(tm.getAttribute('datetime')) || 0 };
  }

  /** 回帖按作者计数：tweets → {key:{n,last,name,handle}} */
  function countReplies(tweets) {
    const counts = {};
    for (const t of tweets) {
      const c = counts[t.key] || (counts[t.key] = { n: 0, last: 0, name: t.name, handle: t.handle });
      c.n++; if (t.at > c.last) c.last = t.at;
    }
    return counts;
  }

  /**
   * 你关注的人的回帖排名（没回过的记 0 条）。
   * rank：按条数从高到低的并列名次（条数相同名次相同）。order: 'desc' 从高到低 / 'asc' 从低到高。
   */
  function replyRanking(data, rep, order) {
    const counts = (rep && rep.counts) || {};
    const list = Object.entries((data && data.users) || {}).map(([key, u]) => {
      const c = counts[key];
      return Object.assign({ key }, u, { replies: c ? c.n : 0, lastReply: c ? c.last : 0 });
    });
    list.sort((a, b) => b.replies - a.replies || b.lastReply - a.lastReply || a.handle.localeCompare(b.handle));
    let rank = 0;
    list.forEach((r, i) => { if (i === 0 || r.replies !== list[i - 1].replies) rank = i + 1; r.rank = rank; });
    if (order === 'asc') list.sort((a, b) => a.replies - b.replies || a.lastReply - b.lastReply || a.handle.localeCompare(b.handle));
    return list;
  }

  root.XFC = { followingOwner, extractAccount, followsYou, mergeScan, nonFollowers, nonVerified, inactive, postsTrackedSince, IDLE_DAYS, csv, parseFollowingPage, findQueryId, findBearer, missingFeatures,
    sinceDate, parseSearchPage, tweetFromArticle, countReplies, replyRanking };
})(typeof window !== 'undefined' ? window : globalThis);
