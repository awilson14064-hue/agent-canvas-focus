"""Observe Codex lifecycle events without sending prompts or guessing from CPU.

Only session IDs explicitly named by a process, an exact unique window title,
or an explicit PID-bound association are used. Other programs remain unknown.
"""
from __future__ import annotations
import datetime
import json
from pathlib import Path
import re
import sqlite3
import time

UUID=re.compile(r'^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$')
MAX_TAIL=2*1024*1024


def process_started(pid):
    import os
    import sys
    if sys.platform=='darwin':
        import psutil
        try:return psutil.Process(pid).create_time()
        except psutil.Error as exc:raise ValueError('Process unavailable') from exc
    fields=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
    ticks=int(fields[19])/os.sysconf('SC_CLK_TCK')
    uptime=float(Path('/proc/uptime').read_text().split()[0])
    return time.time()-uptime+ticks


class EventTail:
    def __init__(self,path,started=0.):
        self.path=Path(path);self.started=started;self.offset=0;self.remainder=b''
        self.state='idle';self.event=None;self.event_time=None;self.identity=None

    def consume(self,row):
        if row.get('type')!='event_msg':return
        p=row.get('payload') or {};kind=p.get('type')
        if kind=='task_started':
            try:ts=datetime.datetime.fromisoformat(row.get('timestamp','').replace('Z','+00:00')).timestamp()
            except ValueError:ts=0.
            self.state='working' if ts>=self.started-2 else 'idle'
        elif kind=='task_complete':self.state='attention' if p.get('error') else 'complete'
        elif kind in ('turn_aborted','task_cancelled','error','stream_error'):self.state='attention'
        else:return
        self.event=kind;self.event_time=row.get('timestamp')

    def seed_prefix(self,stop):
        """Recover lifecycle state before a bounded tail without loading huge records."""
        with self.path.open('rb') as source:
            # poll discards through the first newline at or after the cut.
            # Include that record here, even if it starts exactly at the cut.
            while source.tell()<=stop:
                line=source.readline(MAX_TAIL+1)
                if not line:break
                if len(line)>MAX_TAIL or not line.endswith(b'\n'):
                    # Skip the remainder of one oversized non-lifecycle record.
                    while line and not line.endswith(b'\n') and source.tell()<=stop:
                        line=source.readline(MAX_TAIL+1)
                    continue
                try:self.consume(json.loads(line))
                except (ValueError,TypeError,AttributeError):continue

    def poll(self):
        stat=self.path.stat();identity=(stat.st_dev,stat.st_ino)
        reset=self.identity!=identity or stat.st_size<self.offset or stat.st_size-self.offset>MAX_TAIL
        if reset:
            self.offset=max(0,stat.st_size-MAX_TAIL);self.remainder=b'';self.state='idle'
            self.event=self.event_time=None
            if self.offset:self.seed_prefix(self.offset)
        with self.path.open('rb') as source:
            source.seek(self.offset);data=source.read(MAX_TAIL);self.offset=source.tell()
        if reset and stat.st_size>MAX_TAIL:data=data.partition(b'\n')[2]
        lines=(self.remainder+data).split(b'\n');self.remainder=lines.pop()
        for line in lines:
            try:self.consume(json.loads(line))
            except (ValueError,TypeError,AttributeError):continue
        self.identity=identity
        return dict(state=self.state,event=self.event,eventTime=self.event_time)


class AgentActivity:
    def __init__(self,home=None,bindings=None):
        self.home=Path(home or Path.home()/'.codex');self.bindings=Path(bindings) if bindings else None
        self.tails={}

    def poll(self,windows,remote,packet):
        results={}
        try:
            paths=list(self.home.glob('state_*.sqlite'))
            if not paths:return {w['id']:dict(state='unknown') for w in windows}
            db=max(paths,key=lambda p:p.stat().st_mtime)
            connection=sqlite3.connect(f'file:{db}?mode=ro',uri=True,timeout=.2)
        except (OSError,sqlite3.Error):return results
        try:
            try:bindings=json.loads(self.bindings.read_text()) if self.bindings else {}
            except (OSError,ValueError):bindings={}
            for w in windows:
                value=dict(state='unknown',session=None)
                try:
                    rows=json.loads(remote(Path(w['folder'])/'kitty.sock',packet('ls')))
                    panes=[p for o in rows for t in o.get('tabs',[]) for p in t.get('windows',[])]
                    # Controls are a separate dock; only the shell owner's PID matches.
                    owner=next((p for p in panes if p.get('id')==1),None)
                    if not owner:results[w['id']]=value;continue
                    fg=owner.get('foreground_processes',[])
                    proc=next((p for p in fg if Path((p.get('cmdline') or [''])[0]).name=='codex'),None)
                    if not proc:
                        value['state']='idle' if fg and all(Path((p.get('cmdline') or [''])[0]).name in ('bash','zsh','fish') for p in fg) else 'unknown'
                        results[w['id']]=value;continue
                    pid=proc['pid'];args=proc['cmdline'];session=None
                    title=owner.get('title','').split(' | ')[0]
                    matches=connection.execute('select id from threads where (name=? or title=?) and archived=0',(title,title)).fetchall()
                    if len(matches)==1:session=matches[0][0]
                    if not session and 'resume' in args:
                        session=next((a for a in args[args.index('resume')+1:] if UUID.fullmatch(a)),None)
                    if not session:
                        binding=bindings.get(w['id'],{})
                        if binding.get('pid')==pid:session=binding.get('session')
                    if not session or not UUID.fullmatch(session):results[w['id']]=value;continue
                    row=connection.execute('select rollout_path from threads where id=?',(session,)).fetchone()
                    if not row:results[w['id']]=value;continue
                    key=(w['id'],pid,session)
                    if key not in self.tails:self.tails[key]=EventTail(row[0],process_started(pid))
                    value.update(self.tails[key].poll(),session=session,pid=pid)
                except (OSError,ValueError,RuntimeError,sqlite3.Error):pass
                results[w['id']]=value
            active={w['id'] for w in windows}
            self.tails={key:tail for key,tail in self.tails.items() if key[0] in active}
        finally:connection.close()
        return results
