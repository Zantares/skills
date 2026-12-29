import json
import os
import time
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import history_audit as a
import transcript_remote as r

CID = "12345678-1234-1234-1234-123456789abc"
PEER = "abcde678-1234-1234-1234-123456789abc"


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()/"example project"
        self.enterContext(patch.object(a, "out", base/"out"))
        self.enterContext(patch.object(r, "root", base/"projects"))
        self.enterContext(patch.object(r, "vault", base/"quarantine"))
        self.folder = r.root/"demo"/"agent-transcripts"
        peer = self.folder/PEER/(PEER+".jsonl")
        peer.parent.mkdir(parents=True)
        peer.write_bytes(b"sample")
        self.peer = peer
        self.pairs = [("user","question"),("assistant","answer")]
        self.item = dict(texts=self.pairs,kind="main",name="title",time=1234567890000,
                         gaps=0,files={},workspace="abc",repairable=True)

    def test_incremental_export(self):
        sessions={"one":({}, {CID:self.item}),"two":({}, {PEER:self.item})}
        a.export(sessions,{"one":[],"two":[]})
        path=a.out/"one"/(CID+".txt")
        old=path.read_bytes()
        stamp=path.stat().st_mtime_ns
        a.export({"one":sessions["one"]},{"one":[]})
        self.assertEqual(stamp,path.stat().st_mtime_ns)
        self.assertFalse((a.out/".metadata/versions").exists())
        update=dict(self.item,texts=[("user","follow up")])
        a.export({"one":({}, {CID:update})},{"one":[]})
        versions=list((a.out/".metadata/versions").rglob("*.txt"))
        self.assertEqual([p.read_bytes() for p in versions],[old])
        a.export({"one":({}, {})},{"one":[]})
        self.assertIn(CID,(a.out/"catalog.json").read_text())
        a.export({"one":({}, {})},{"one":[CID]})
        self.assertNotIn(CID,(a.out/"catalog.json").read_text())
        self.assertIn(PEER,(a.out/"catalog.json").read_text())
        self.assertTrue(path.is_file())
        a.cleanup("one",[CID],False)
        self.assertTrue(path.exists())
        a.cleanup("one",[CID],True)
        self.assertFalse(path.exists())
        self.assertFalse(versions[0].exists())

    def test_remote_cache(self):
        key="demo/agent-transcripts/"+CID+"/"+CID+".jsonl"
        item=dict(self.item,files={key:"hash"})
        with patch.object(a,"remote",return_value={key:[("assistant","other")]}) as req:
            for _ in range(2):
                a.export({"one":({}, {CID:item})},{"one":[]})
            self.assertEqual(req.call_count,1)
            self.assertEqual(len(list((a.out/".metadata/versions").rglob("*.txt"))),1)
            self.assertIn("answer",(a.out/"one"/(CID+".txt")).read_text())

    def test_rebuild(self):
        req=dict(project="demo",peers=[PEER],id=CID,messages=self.pairs)
        self.assertFalse(r.rebuild(req)["created"])
        self.assertFalse((self.folder/CID).exists())
        for bad in [dict(req,project=".."),dict(req,peers=[]),dict(req,messages=self.pairs[:1])]:
            with self.assertRaises(ValueError):
                r.rebuild(bad,True)
        result=r.rebuild(req,True)
        path=self.folder/CID/(CID+".jsonl")
        self.assertEqual(r.digest(path),result["sha256"])
        rows=[json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual(a.readable([(x["role"],x["message"]["content"][0]["text"]) for x in rows]),self.pairs)
        with self.assertRaises(ValueError):
            r.rebuild(req,True)
        self.assertEqual(r.digest(path),result["sha256"])

    def test_retention(self):
        batch="20261212-121212"
        req={str(self.peer.relative_to(r.root)):r.digest(self.peer)}
        r.move(batch,req,False)
        self.assertEqual(r.move(batch,None,True,True),1)
        self.assertFalse(self.peer.exists())
        with self.assertRaises(ValueError):
            r.purge(batch,[PEER],True)
        old=time.time()-31*86400
        os.utime(r.vault/batch/"manifest.json",(old,old))
        self.assertEqual(r.purge(batch,[],True)["removed"],0)
        self.assertEqual(r.purge(batch,[PEER])["verified"],1)
        self.assertEqual(r.purge(batch,[PEER],True)["removed"],1)

    def test_optional_comparison(self):
        key="demo/agent-transcripts/"+CID+"/"+CID+".jsonl"
        local=[("assistant","/home/old/"+"a"*60)]
        other=[("assistant","/home/new/"+"a"*60)]
        item=dict(self.item,files={key:"hash"},texts=local)
        with patch.object(a,"remote",return_value={key:other}):
            a.validate({"one":({}, {CID:item})},["/home/old=/home/new"])
            self.assertIn("路径归一匹配",(a.out/".metadata/validation.md").read_text(encoding="utf8"))
            self.assertEqual(item["texts"],local)


if __name__ == "__main__":
    unittest.main()
