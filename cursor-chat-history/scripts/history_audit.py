"""Audit Cursor history. Defaults to a read-only local and SSH inventory."""
import argparse
import tempfile
import hashlib
from contextlib import closing
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import gzip
import html
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from urllib.parse import unquote, urlsplit

home = Path.home()
base = Path(os.environ["APPDATA"]) / "Cursor/User"
out = home / "Cursor-History"
helper = Path(__file__).with_name("transcript_remote.py").read_text(encoding="utf8")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def remote(host, action="scan", batch="", entries=None):
    check(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]*", host), "Invalid SSH alias")
    cmd = ["ssh.exe", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes", "-o", "ConnectTimeout=10",
           host, "python3 -"]
    program = helper + "\nrun(" + repr(action) + "," + repr(batch) + "," + repr(entries) + ")\n"
    result = subprocess.run(cmd, input=program.encode(), capture_output=True, timeout=150)
    if result.returncode:
        raise RuntimeError(host + ": " + result.stderr.decode(errors="replace")[-350:])
    return json.loads(gzip.decompress(result.stdout) if action in ("scan","read") else result.stdout)


def workspace_map(hosts):
    result = {}
    for file in (base / "workspaceStorage").glob("*/workspace.json"):
        uri = urlsplit(json.loads(file.read_text(encoding="utf-8-sig")).get("folder", ""))
        auth = unquote(uri.netloc)
        if not auth.startswith("ssh-remote+"):
            continue
        name = auth.split("+", 1)[1]
        try:
            name = json.loads(bytes.fromhex(name))["hostName"]
        except (ValueError, KeyError):
            pass
        for host in hosts:
            if host.lower() == name.lower():
                result[file.parent.name] = host
    check(set(result.values()) == set(hosts), "Unmapped workspace")
    return result


def get(db, key):
    row = db.execute("SELECT value FROM cursorDiskKV WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else {}


def messages(db, cid, d):
    seq = d.get("fullConversationHeadersOnly") or []
    log = d.get("headerLog")
    if log and not seq:
        for n in range(log["chunkCount"]):
            chunk = get(db, f"composerConvHeaders:{cid}:{n:06d}")
            check(isinstance(chunk, list), "Absent chunk: " + cid)
            seq.extend(chunk)
        check(len(seq) == log["count"], "Index size mismatch: " + cid)
    texts = []
    gaps = 0
    for e in seq:
        # Some assistant bubble IDs contain additional colons.
        msg = get(db, "bubbleId:" + cid + ":" + e["bubbleId"])
        if not msg:
            gaps += 1
            continue
        text = msg.get("text")
        if isinstance(text, str) and text.strip() and e.get("type") in (1, 2):
            texts.append(("user" if e["type"] == 1 else "assistant", text))
    return texts, gaps, len(seq)


def collect(db, host, mapping, inventory, verbose=True):
    heads = {i:(w,json.loads(v),a,s,t) for i,w,v,a,s,t in db.execute(
        "SELECT composerId,workspaceId,value,isArchived,isSubagent,recency FROM composerHeaders")}
    stats = Counter(files=len(inventory))
    candidates = {}
    reports = {}
    for cid,(wid,h,a,sub,t) in heads.items():
        if mapping.get(wid) != host or sub:
            continue
        deleted = a and h.get("isArchived") is True and not h.get("name") and "archivedAt" not in h
        if deleted:
            continue
        d = get(db, "composerData:" + cid)
        texts, gaps, count = messages(db, cid, d)
        if not count:
            stats["draft" if d.get("isDraft") else "empty"] += 1
            continue
        stats["withIndex"] += 1
        stats["chunks"] += int(bool(d.get("headerLog")) and not d.get("fullConversationHeadersOnly"))
        stats["refs"] += count
        stats["missing"] += gaps
        stats["messages"] += int(bool(texts))
        stats["wrongId"] += int(any((o.get("workspaceIdentifier") or {}).get("id",wid)!=wid for o in (h,d)))
        reports[cid] = dict(name=h.get("name") or d.get("name"), kind="archived" if a else "main",
                            time=t, texts=texts, gaps=gaps, count=count, files={},workspace=wid,
                            repairable=(not d.get("isDraft") and not h.get("isDraft")
                            and h.get("composerId")==cid and d.get("composerId",cid)==cid
                            and (h.get("workspaceIdentifier") or {}).get("id")==wid
                            and (d.get("workspaceIdentifier") or {}).get("id",wid)==wid))
    for rel,(sha,t) in inventory.items():
        cid = Path(rel).stem
        if cid not in heads:
            stats["unknown"] += 1
            reports.setdefault(cid, dict(name="",kind="unknown",time=t,texts=[],gaps=0,count=0,files={}))
        else:
            wid,h,a,sub,_ = heads[cid]
            if wid not in mapping and not a and not sub and str(wid).isdigit():
                stats["unknown"] += 1
                reports[cid] = dict(name="",kind="unknown",time=t,texts=[],gaps=0,count=0,files={rel:sha})
                continue
            if mapping.get(wid) != host or sub:
                stats["otherOrSub"] += 1
                continue
            if (a and h.get("isArchived") is True and not h.get("name") and "archivedAt" not in h
                    and h.get("composerId")==cid and (h.get("workspaceIdentifier") or {}).get("id")==wid):
                if db.execute("SELECT 1 FROM cursorDiskKV WHERE key GLOB ? LIMIT 1",
                              ("bubbleId:"+cid+":*",)).fetchone() is None:
                    candidates[rel]=sha
                    continue
                stats["retainedWithBody"] += 1
                continue
            if cid not in reports:
                stats["unmatched"] += 1
                continue
        reports[cid]["files"][rel] = sha
    stats["quarantine"] = len(candidates)
    stats["noTranscript"] = sum(not x["files"] for x in reports.values())
    if verbose:
        print(host,dict(stats),flush=True)
    return candidates,reports


def scan(hosts, verbose=True):
    mapping = workspace_map(hosts)
    with ThreadPoolExecutor(4) as pool:
        inventories = dict(zip(hosts,pool.map(remote,hosts)))
    db = sqlite3.connect((base/"globalStorage/state.vscdb").as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("BEGIN")
        return {h:collect(db,h,mapping,inventories[h],verbose) for h in hosts}
    finally:
        db.close()


def clean(value):
    value = value.replace("\r\n","\n").replace("\r","\n").replace("\0","").strip()
    value = re.sub(r"(?is)<(system_reminder|attached_files|environment_details|tool_result|think)>.*?</\1>", "",value)
    value = re.sub(r"(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----","[REDACTED]",value)
    value = re.sub(r"""(?i)(\b(?:password|passwd|api[_-]?key|secret|access[_-]?token|authorization|token)\s*["']?\s*[:=]\s*["']?(?:Bearer\s+)?)[^\s"']+""",r"\1[REDACTED]",value)
    return re.sub(r"\b(?:sk-[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})","[REDACTED]",value).strip()


def readable(pairs):
    result = []
    for role,value in pairs:
        if role == "user":
            query = re.findall(r"<user_query>(.*?)</user_query>",value,re.S)
            if query:
                value = "\n".join(query)
        value = clean(value)
        if value:
            result.append((role,value))
    return result


def label(text):
    return re.sub(r"[\[\]<>|*#$!\\\x60]"," ",re.sub(r"\s+"," ",text)).strip()[:90]



def signature(content):
    return hashlib.sha256(content).hexdigest()


def safe(path):
    check(out.resolve() == out and path.resolve()==path and out in path.parents,
          "Unexpected archive path: "+str(path))
    return path


def replace(path, content):
    safe(path)
    if path.is_file() and path.read_bytes()==content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged=Path(tmp)/"new"
        staged.write_bytes(content)
        staged.replace(path)
    return True


def read_json(path, default):
    safe(path)
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default


def remember(path, host, cid):
    safe(path)
    if path.is_file():
        original=path.read_bytes()
        version=out/".metadata"/"versions"/host/cid/(signature(original)+".txt")
        replace(version,original)


def render(host,cid,title,date,source,pairs):
    text=f"{host}   {date}   {title}\nID: {cid}    Source: {source}\n"
    return (text+"".join(f"\n=== {r.upper()} ===\n\n{t}\n" for r,t in pairs)).encode()


def catalog_page(catalog):
    lines=["# Cursor 对话历史","","按 Ctrl+Shift+V 预览。单独运行深度校验可查看双向正文差异。",""]
    for host,items in sorted(catalog.items()):
        lines.extend([f"## {host} · {len(items)}",""])
        for date,title,kind,path,cid,n,source in sorted(items,reverse=True):
            if not path:
                continue
            safe(out/path)
            status={"main":"普通","archived":"已归档","unknown":"未核实"}[kind]
            lines.append(f"- {date} · {status} · [{html.escape(label(title))}](./{path}) · {source} · {n}")
        lines.append("")
    return "\n".join(lines).encode()


def export(results, deleted):
    out.mkdir(exist_ok=True)
    for guard in [".gitignore",".cursorignore",".cursorindexingignore"]:
        if not safe(out/guard).exists():
            replace(out/guard,b"*\n")
    meta=out/".metadata"
    catalog=read_json(out/"catalog.json",{})
    state=read_json(meta/"state.json",{})
    for host,(_,reports) in results.items():
        prior={row[4]:row for row in catalog.get(host,[])}
        current=prior.copy()
        cache=state.setdefault(host,{})
        stats=Counter(added=0,updated=0,unchanged=0,unlisted=0,issues=0)
        for cid in deleted[host]:
            if current.pop(cid,None) is not None:
                stats["unlisted"]+=1
            cache.pop(cid,None)
        changed={}
        requests={}
        for cid,x in reports.items():
            check(valid_id(cid),"Invalid session ID")
            if cid in deleted[host]:
                continue
            prev=cache.get(cid,{})
            path=safe(out/host/(cid+".txt"))
            fingerprint=signature(json.dumps(x,sort_keys=True,ensure_ascii=False).encode())
            unchanged=(cid in prior and prev.get("input")==fingerprint and path.is_file()
                       and signature(path.read_bytes())==prev.get("output"))
            if unchanged and all(safe(out/p).is_file() and signature((out/p).read_bytes())==s
                                 for p,s in prev.get("remote",{}).items()):
                stats["unchanged"]+=1
                continue
            if x["gaps"]:
                stats["issues"]+=1
                continue
            changed[cid]=fingerprint
            requests.update({p:v for p,v in x["files"].items()})
        remote_text=remote(host,"read",entries=requests) if requests else {}
        check(set(remote_text)==set(requests),"Remote inventory changed; rerun")
        for cid,fp in changed.items():
            x=reports[cid]
            local=readable(x["texts"])
            versions=[readable(remote_text[k]) for k in x["files"]]
            chosen=local or max(versions,key=len,default=[])
            if not chosen or (not local and prior.get(cid,[None]*7)[6]=="Cursor"):
                stats["issues"]+=1
                continue
            title=label(clean(x["name"] or "")) or label(next((t for r,t in chosen if r=="user"),"")) or cid
            date=datetime.fromtimestamp(x["time"]/1000).strftime("%Y-%m-%d %H:%M")
            source="Cursor" if local else "SSH"
            path=safe(out/host/(cid+".txt"))
            body=render(host,cid,title,date,source,chosen)
            if path.is_file() and path.read_bytes()!=body:
                remember(path,host,cid)
            replace(path,body)
            alt={}
            for messages_in_file in versions:
                if not messages_in_file or messages_in_file==chosen:
                    continue
                side=render(host,cid,title,date,"SSH",messages_in_file)
                sha=signature(side)
                dest=meta/"versions"/host/cid/(sha+".txt")
                replace(dest,side)
                alt[dest.relative_to(out).as_posix()]=sha
            cache[cid]={"input":fp,"output":signature(body),"remote":alt}
            current[cid]=[date,title,x["kind"],path.relative_to(out).as_posix(),cid,len(chosen),source]
            stats["updated" if cid in prior else "added"]+=1
        stats["issues"]+=len(set(current)-set(reports))
        catalog[host]=sorted(current.values(),reverse=True)
        print(host,dict(stats))
    for rows in catalog.values():
        for row in rows:
            if row[3]:
                check(safe(out/row[3]).is_file(),"Missing export: "+row[4])
    for file,body in [(out/"catalog.json",json.dumps(catalog,ensure_ascii=False).encode()),
                      (out/"README.md",catalog_page(catalog)),
                      (meta/"state.json",json.dumps(state,sort_keys=True).encode())]:
        replace(file,body)


def validate(results, maps):
    paths=[]
    for pair in maps:
        left,sep,right=pair.partition("=")
        check(sep and left and right,"Use --path-map OLD=NEW")
        paths.append((left.rstrip("/"),right.rstrip("/")))
    def norm(s):
        for old,new in paths:
            s=re.sub(re.escape(old)+r"(?![\w.-])",lambda m:new,s)
        return "".join(s.split())
    def diff(one,two,fn):
        blob="".join(fn(t) for r,t in two if r=="assistant")
        return sum(fn(t) not in blob for r,t in one if r=="assistant" and len(t)>=50)
    lines=["# 对话校验","","长回复按 50 字符起算，忽略空白。未命中可能来自工具、分支或格式差异。",""]
    for host,(_,reports) in results.items():
        req={k:v for x in reports.values() for k,v in x["files"].items()}
        data=remote(host,"read",entries=req) if req else {}
        check(set(data)==set(req),"Remote inventory changed")
        lines.extend(["## "+host,"","| 会话 | 状态 | 正文 | 本机未命中 | 远端未命中 |","|---|---|---|---:|---:|"])
        counts=Counter()
        for cid,x in sorted(reports.items()):
            a=readable(x["texts"])
            b=max((readable(data[k]) for k in x["files"]),key=len,default=[])
            left=right="—"
            if a and b:
                left,right=diff(a,b,norm),diff(b,a,norm)
                kind="仍有差异" if left else "路径归一匹配" if diff(a,b,lambda t:"".join(t.split())) else "本机长回复未见差异"
            else:
                kind="仅本机" if a else "仅远端来源" if b else "无可读正文"
            if x["gaps"]:
                kind+=" / 存在索引缺口"
            counts[kind]+=1
            lines.append(f"| {cid} | {x['kind']} | {kind} | {left} | {right} |")
        lines.append("")
        print(host,dict(counts))
    replace(out/".metadata"/"validation.md","\n".join(lines).encode())

def valid_id(cid):
    return re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",cid)


def deleted_ids(hosts):
    mapping=workspace_map(hosts)
    result={h:[] for h in hosts}
    with closing(sqlite3.connect((base/"globalStorage/state.vscdb").as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("BEGIN")
        for cid,wid,raw in db.execute("SELECT composerId,workspaceId,value FROM composerHeaders WHERE isArchived=1 AND isSubagent=0"):
            if wid not in mapping or not valid_id(cid):
                continue
            h=json.loads(raw)
            if (h.get("composerId")==cid and h.get("isArchived") is True and not h.get("name")
                and "archivedAt" not in h and (h.get("workspaceIdentifier") or {}).get("id")==wid
                and db.execute("SELECT 1 FROM cursorDiskKV WHERE key GLOB ? LIMIT 1",
                               ("bubbleId:"+cid+":*",)).fetchone() is None):
                result[mapping[wid]].append(cid)
    return result


def rebuild(host, reports, cid, project, apply):
    check(valid_id(cid) and cid in reports,"Expected a current session UUID")
    x=reports[cid]
    check(x["kind"]=="main" and not x["files"] and not x["gaps"] and x["repairable"],
          "Not an eligible missing transcript")
    peers=[k for k,f in reports.items() if f.get("workspace")==x["workspace"]
           and any(rel.startswith(project+"/agent-transcripts/") for rel in f["files"])]
    check(peers,"Project has no known peers in the same workspace")
    pairs=readable(x["texts"])
    check({r for r,_ in pairs}=={"user","assistant"},"Need a readable exchange")
    request={"project":project,"id":cid,"peers":peers,"messages":pairs}
    result=remote(host,"rebuild" if apply else "preview-rebuild",entries=request)
    if apply:
        rel=f"{project}/agent-transcripts/{cid}/{cid}.jsonl"
        check(remote(host).get(rel,[None])[0]==result["sha256"],"Remote verification failed")
        check(readable(remote(host,"read",entries={rel:result["sha256"]})[rel])==pairs,
              "Readback mismatch")
    print(host,result)


def cleanup(host, deleted, apply):
    catalog=read_json(out/"catalog.json",{})
    indexed={e[4] for items in catalog.values() for e in items}
    files=[]
    for cid in deleted:
        if cid in indexed:
            continue
        for path in [out/host/(cid+".txt"),*out.glob("review-*/"+host+"/"+cid+".txt"),
                     *(out/".metadata"/"versions"/host/cid).glob("*.txt")]:
            if safe(path).is_file():
                files.append(path)
    print(host, "confirmed unlisted files",len(files), "bytes",sum(f.stat().st_size for f in files))
    for path in files:
        print(path.relative_to(out))
    if apply:
        for path in files:
            safe(path).unlink()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("hosts",nargs="*",help="SSH aliases selected for this invocation")
    action=p.add_mutually_exclusive_group()
    for flag in ("export","validate","quarantine","clean-local","space"):
        action.add_argument("--"+flag,action="store_true")
    action.add_argument("--restore",metavar="BATCH")
    action.add_argument("--purge",metavar="BATCH")
    action.add_argument("--rebuild",metavar="UUID")
    p.add_argument("--project",help="Exact directory name under remote .cursor/projects")
    p.add_argument("--apply",action="store_true",help="Execute explicit repair, cleanup or restore")
    p.add_argument("--path-map",action="append",default=[],metavar="OLD=NEW")
    args=p.parse_args()
    hosts=args.hosts
    if not hosts and sys.stdin.isatty():
        hosts=input("SSH aliases (space separated): ").split()
    if not hosts:
        p.error("Specify the target SSH alias(es); no automatic host selection")
    if len(set(h.casefold() for h in hosts))!=len(hosts) or not all(
        re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*(?:[.][a-zA-Z0-9_-]+)*",h)
        and not Path(h).is_reserved() for h in hosts):
        p.error("Invalid or duplicate alias")
    if args.path_map and not args.validate:
        p.error("Path mapping is only for --validate")
    if args.apply and not (args.clean_local or args.purge or args.restore or args.rebuild or args.quarantine):
        p.error("Choose a repair or cleanup action")
    if args.rebuild and (len(hosts)!=1 or not args.project):
        p.error("--rebuild requires one alias and --project")
    if args.restore:
        for h in hosts:
            print(h,remote(h,"restore" if args.apply else "preview-restore",args.restore))
        return
    if args.space:
        db=base/"globalStorage/state.vscdb"
        with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as c:
            print("Global DB bytes",db.stat().st_size,"reusable bytes",
                  c.execute("pragma freelist_count").fetchone()[0]*c.execute("pragma page_size").fetchone()[0])
        for folder in (out,Path(os.environ["LOCALAPPDATA"])/"Cursor-History-Backups"):
            print(folder.name,sum(f.stat().st_size for f in folder.rglob("*") if f.is_file() and f.resolve()==f))
        for h in hosts:
            print(h,remote(h,"usage"))
        return
    if args.purge or args.clean_local:
        deleted=deleted_ids(hosts)
        for h in hosts:
            if args.purge:
                print(h,remote(h,"purge" if args.apply else "preview-purge",args.purge,deleted[h]))
            else:
                cleanup(h,deleted[h],args.apply)
        return
    results=scan(hosts,verbose=not args.export)
    if args.export:
        export(results,deleted_ids(hosts))
    elif args.validate:
        validate(results,args.path_map)
    elif args.rebuild:
        rebuild(hosts[0],results[hosts[0]][1],args.rebuild,args.project,args.apply)
    elif args.quarantine:
        deleted=deleted_ids(hosts)
        batch=datetime.now().strftime("%Y%m%d-%H%M%S")
        for h,(files,_) in results.items():
            check(all(Path(rel).stem in deleted[h] for rel in files),"Deletion status changed")
            if files and args.apply:
                print(h,batch,remote(h,"quarantine",batch,files))
                check(not set(remote(h)).intersection(files),"Quarantine verification failed")
            else:
                print(h,"candidates",len(files))


if __name__=="__main__":
    main()
