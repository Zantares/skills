"""Run with python -B test_history_audit.py on the Windows client."""
import json
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import history_audit as audit
import transcript_remote as remote


def test_index():
    db = sqlite3.connect(":memory:")
    db.execute("create table cursorDiskKV(key text primary key,value text)")
    db.execute("create table composerHeaders(composerId,workspaceId,value,isArchived,isSubagent,recency)")
    def put(k,v):
        db.execute("insert into cursorDiskKV values (?,?)",(k,json.dumps(v)))
    sequence = [{"type":2,"bubbleId":"x:y:z"}]
    put("bubbleId:a:x:y:z",{"text":"example"})
    put("composerConvHeaders:a:000000",sequence)
    for d in ({"fullConversationHeadersOnly":sequence},{"headerLog":{"chunkCount":1,"count":1}}):
        assert audit.messages(db,"a",d)==([("assistant","example")],0,1)
    for cid,host,metadata in (("gone","ws",{}),("named","ws",{"name":"retained"}),
                               ("dated","ws",{"archivedAt":None}),("other","second",{}),
                               ("body","ws",{})):
        value=dict(metadata,composerId=cid,isArchived=True,workspaceIdentifier={"id":host})
        db.execute("insert into composerHeaders values (?,?,?,1,0,1)",(cid,host,json.dumps(value)))
    put("bubbleId:body:1",{"text":"retained"})
    items={i+".jsonl":("hash",1) for i in ("gone","named","dated","other","body","unknown")}
    candidates,records=audit.collect(db,"demo",{"ws":"demo","second":"other"},items)
    assert candidates=={"gone.jsonl":"hash"} and records["unknown"]["kind"]=="unknown"


def test_files():
    with TemporaryDirectory() as tmp:
        base=Path(tmp).resolve()
        with patch.object(remote,"root",base/"projects"),patch.object(remote,"vault",base/"backup"):
            cid="12345678-1234-1234-1234-123456789abc"
            f=remote.root/"demo/agent-transcripts"/cid/(cid+".jsonl")
            f.parent.mkdir(parents=True)
            f.write_bytes(b"test")
            batch="20260101-000000"
            req={str(f.relative_to(remote.root)):remote.digest(f)}
            assert remote.move(batch,req,False)==1 and not f.exists()
            assert remote.move(batch,{},True)==1 and f.read_bytes()==b"test"
            assert remote.move(batch,{},True)==0
            f.write_bytes(b"changed")
            try:
                remote.move("20260101-000001",req,False)
            except ValueError:
                return
            raise AssertionError("Changed file must not move")


if __name__=="__main__":
    test_index()
    test_files()
    print("OK")
