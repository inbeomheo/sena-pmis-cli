from __future__ import annotations

import json
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import websocket


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return int(port)


class ChromeCDP:
    def __init__(self, chrome_bin: str = "google-chrome", headless: bool = True, timeout: float = 30) -> None:
        self.chrome_bin = chrome_bin
        self.headless = headless
        self.timeout = timeout
        self.port = _free_port()
        self.user_data_dir = tempfile.mkdtemp(prefix="sena-pmis-chrome-")
        self.proc: subprocess.Popen[str] | None = None
        self.ws: websocket.WebSocket | None = None
        self._id = 0

    def __enter__(self) -> "ChromeCDP":
        args = [
            self.chrome_bin,
            f"--remote-debugging-port={self.port}",
            f"--user-data-dir={self.user_data_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-gpu",
            "--no-sandbox",
            "--remote-allow-origins=*",
            "about:blank",
        ]
        if self.headless:
            args.insert(1, "--headless=new")
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
        deadline = time.time() + self.timeout
        ws_url = None
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list", timeout=1) as r:
                    pages = json.loads(r.read().decode("utf-8"))
                page = next((p for p in pages if p.get("type") == "page"), pages[0] if pages else None)
                if page and page.get("webSocketDebuggerUrl"):
                    ws_url = page["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.1)
        if not ws_url:
            raise RuntimeError("Chrome page DevTools endpoint did not start")
        self.ws = websocket.create_connection(ws_url, timeout=self.timeout)
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.call("Input.setIgnoreInputEvents", {"ignore": False})
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        try:
            if self.ws:
                self.ws.close()
        finally:
            if self.proc:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            time.sleep(0.2)
            shutil.rmtree(self.user_data_dir, ignore_errors=True)

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.ws:
            raise RuntimeError("CDP websocket not connected")
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        self.ws.send(json.dumps(msg))
        while True:
            raw = self.ws.recv()
            data = json.loads(raw)
            if data.get("id") == self._id:
                if "error" in data:
                    raise RuntimeError(f"CDP {method} error: {data['error']}")
                return data.get("result", {})

    def navigate(self, url: str, wait_seconds: float = 1.5) -> None:
        self.call("Page.navigate", {"url": url})
        time.sleep(wait_seconds)

    def eval(self, expression: str, await_promise: bool = True, timeout: float | None = None) -> Any:
        old_timeout = None
        if timeout is not None and self.ws:
            old_timeout = self.ws.gettimeout()
            self.ws.settimeout(timeout)
        try:
            result = self.call("Runtime.evaluate", {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": True,
                "userGesture": True,
                "timeout": int((timeout or self.timeout) * 1000),
            })
        finally:
            if old_timeout is not None and self.ws:
                self.ws.settimeout(old_timeout)
        obj = result.get("result", {})
        if obj.get("subtype") == "error":
            raise RuntimeError(obj.get("description") or obj.get("value") or "Runtime error")
        if "exceptionDetails" in result:
            raise RuntimeError(str(result["exceptionDetails"]))
        return obj.get("value")

    def ctrl_a_insert_text_tab(self, text: str) -> None:
        self.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Control", "code": "ControlLeft", "windowsVirtualKeyCode": 17})
        self.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "a", "code": "KeyA", "windowsVirtualKeyCode": 65, "modifiers": 2})
        self.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": "a", "code": "KeyA", "windowsVirtualKeyCode": 65, "modifiers": 2})
        self.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Control", "code": "ControlLeft", "windowsVirtualKeyCode": 17})
        self.call("Input.insertText", {"text": text})
        self.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
        self.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})


def collect_inout_with_browser(username: str, password: str, work_date: str, expected_project: str | None = None, chrome_bin: str = "google-chrome", headless: bool = True) -> dict[str, Any]:
    login_submit_js = """
(()=>{
  document.querySelector('#txtUserID').value = USERNAME;
  document.querySelector('#txtPassword').value = PASSWORD;
  setTimeout(()=>document.querySelector('#btnSignIn').click(), 0);
  return {submitted:true};
})()
""".replace("USERNAME", json.dumps(username)).replace("PASSWORD", json.dumps(password))

    login_check_js = """
(()=>{
  const html=document.body.innerText||'';
  return {ok:(html.includes('로그인 하셨습니다') || html.includes('님 로그인')) && !document.querySelector('#txtPassword'), text:html.slice(0,500)};
})()
"""

    menu_js = """
(async()=>{
 const wait=ms=>new Promise(r=>setTimeout(r,ms));
 function clickText(text){
   const els=[...document.querySelectorAll('a, span, div')];
   const el=els.find(e=>e.textContent.trim()===text && e.offsetParent!==null);
   if(!el) return false;
   el.click(); return true;
 }
 const clicked=[];
 for (const t of ['인력관리','일일 출역현황','일일 출역현황 상세']) { clicked.push([t, clickText(t)]); await wait(t==='일일 출역현황 상세'?3500:1000); }
 return {clicked, iframe:!!document.querySelector('iframe')};
})()
"""

    focus_date_js = r"""
(()=>{
 const ifr=document.querySelector('iframe'); if(!ifr) return {ok:false,error:'no iframe'};
 const d=ifr.contentDocument||ifr.contentWindow.document;
 const inp=d.querySelector('input.igte_EditInContainer[mkr="3"]') || d.querySelector('input.igte_EditInContainer') || [...d.querySelectorAll('input')].find(i=>/^\d{4}-\d{2}-\d{2}$/.test(i.value||''));
 if(!inp) return {ok:false,error:'date input not found'};
 inp.focus(); return {ok:true,value:inp.value};
})()
"""

    submit_date_js = """
(async()=>{
 const wait=ms=>new Promise(r=>setTimeout(r,ms));
 const ifr=document.querySelector('iframe'); if(!ifr) return {ok:false,error:'no iframe'};
 const d=ifr.contentDocument||ifr.contentWindow.document;
 const btn=d.querySelector('#btnRetrieve'); if(!btn) return {ok:false,error:'btnRetrieve not found'};
 btn.click(); await wait(4000);
 const inp=d.querySelector('input.igte_EditInContainer[mkr="3"]') || d.querySelector('input.igte_EditInContainer');
 return {ok:true,date:inp&&inp.value};
})()
"""

    collect_js = fr"""
(async()=>{{
 const workDate={json.dumps(work_date)};
 const expectedProject={json.dumps(expected_project)};
 const wait=ms=>new Promise(r=>setTimeout(r,ms));
 const ifr=document.querySelector('iframe'); if(!ifr) return {{error:'no iframe'}};
 let d0=ifr.contentDocument||ifr.contentWindow.document, w=ifr.contentWindow;
 function getPjtCd(){{
   if(typeof w.popupTimebook==='function'){{ const m=w.popupTimebook.toString().match(/pjt_cd=([A-Z0-9]+)/); if(m) return m[1]; }}
   return expectedProject || '';
 }}
 const pjtCd=getPjtCd();
 const parser=new DOMParser(); const seen=new Set(); const items=[];
 function extract(doc){{
   let added=0;
   [...doc.querySelectorAll('[onclick^="popupTimebook"]')].forEach(el=>{{
     const args=((el.getAttribute('onclick')||'').match(/'([^']*)'/g)||[]).map(s=>s.slice(1,-1));
     if(!args[0]||!args[1]) return; const key=args[0]+'|'+args[1]; if(seen.has(key)) return; seen.add(key);
     const tr=el.closest('tr'); const tds=tr?[...tr.querySelectorAll('td')].map(c=>c.textContent.trim().replace(/\s+/g,' ')):[];
     items.push({{mpw_idx:args[0], mpw_chk_idx:args[1], mpw_type:args[2]||'S', tds:tds.slice(0,20)}}); added++;
   }}); return added;
 }}
 let doc=d0; const per=[]; per.push({{page:1,added:extract(doc)}});
 let totalPages=1;
 try {{ const grid=w.$find&&w.$find('WebDataGrid1'); const paging=grid&&grid.get_behaviors().get_paging(); totalPages=paging?paging.get_pageCount():1; }} catch(e) {{ totalPages=1; }}
 const action=doc.forms[0] && doc.forms[0].action;
 for(let p=2;p<=totalPages;p++){{
   const fd=new FormData(doc.forms[0]); fd.set('__EVENTTARGET','WebDataGrid1$ctl01$ucPagerControl$btnNext'); fd.set('__EVENTARGUMENT','');
   const r=await fetch(action,{{method:'POST',credentials:'include',body:fd}}); const txt=await r.text();
   if(!r.ok || txt.length<1000 || txt.includes('<title>로그인') || txt.includes('Login.aspx')) return {{error:'bad page fetch',page:p,status:r.status,len:txt.length,per,collected:items.length}};
   doc=parser.parseFromString(txt,'text/html'); per.push({{page:p,added:extract(doc),len:txt.length}}); await wait(250);
 }}
 function parseEvents(html,item){{
   const doc=parser.parseFromString(html,'text/html'); const rows=[];
   [...doc.querySelectorAll('tr')].forEach(tr=>{{
     const tds=[...tr.querySelectorAll('td')].map(c=>c.textContent.trim().replace(/\s+/g,' '));
     if(tds.length<5) return; const kind=tds[2]; if(kind!=='IN'&&kind!=='OUT') return; if(!tds[1].startsWith(workDate)) return;
     const full=tds[4]||tds[1]; const time=(full.split(' ')[1]||tds[1].split(' ')[1]||'');
     rows.push([expectedProject||pjtCd, item.tds[2]||'', tds[0]||'', item.tds[3]||'', item.tds[5]||'', item.tds[6]||'', item.tds[7]||'', workDate, time.length===5?time+':00':time, kind, tds[3]||'', item.tds[17]||'']);
   }}); return rows;
 }}
 const base='https://sena.doallpmis.com/Manpower/ManpowerStatus/InOut_List.aspx';
 const rows=[]; let ok=0, redirect=0, empty=0;
 for(let i=0;i<items.length;i++){{
   const it=items[i]; const url=base+'?pjt_cd='+encodeURIComponent(pjtCd)+'&mnu_cd=L3_DailyStatusSearch&internal_type=N&group_type=L3_ManpowerList&mpw_idx='+it.mpw_idx+'&mpw_chk_idx='+it.mpw_chk_idx+'&mpw_type='+(it.mpw_type||'S')+'&work_date='+workDate;
   const r=await fetch(url,{{credentials:'include'}}); const txt=await r.text();
   if(txt.length<1000 || txt.includes('<title>로그인') || txt.includes('Login.aspx')){{ redirect++; if(redirect>=3) return {{error:'session expired or wrong pjt_cd',ok,redirect,at:i,items:items.length}}; continue; }}
   const ev=parseEvents(txt,it); if(ev.length){{ ok++; rows.push(...ev); }} else empty++;
   await wait(150);
 }}
 return {{pjtCd,totalPages,per,workers:items.length,workersWithEvents:ok,workersWithoutEvents:empty,events:rows.length,inEvents:rows.filter(r=>r[9]==='IN').length,outEvents:rows.filter(r=>r[9]==='OUT').length,rows}};
}})()
"""

    with ChromeCDP(chrome_bin=chrome_bin, headless=headless, timeout=60) as c:
        c.navigate("https://sena.doallpmis.com/", wait_seconds=2)
        c.eval(login_submit_js, await_promise=False, timeout=10)
        login = {"ok": False, "text": ""}
        for _ in range(60):
            time.sleep(0.5)
            try:
                login = c.eval(login_check_js, timeout=5)
            except Exception:
                continue
            if login and login.get("ok"):
                break
        if not login or not login.get("ok"):
            return {"error": "login failed", "login": login}
        menu = c.eval(menu_js, timeout=30)
        focus = {"ok": False, "error": "not checked"}
        for _ in range(30):
            time.sleep(1)
            focus = c.eval(focus_date_js, timeout=10)
            if focus and focus.get("ok"):
                break
        if not focus or not focus.get("ok"):
            return {"error": "date focus failed", "login": login, "menu": menu, "focus": focus}
        c.ctrl_a_insert_text_tab(work_date)
        submit = c.eval(submit_date_js, timeout=20)
        if not submit or not submit.get("ok"):
            return {"error": "date submit failed", "login": login, "menu": menu, "submit": submit}
        result = c.eval(collect_js, timeout=300)
        if isinstance(result, dict):
            result.setdefault("login", login)
            result.setdefault("menu", menu)
            result.setdefault("dateSubmit", submit)
        return result
