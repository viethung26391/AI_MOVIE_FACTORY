import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from app import muse_multi_video as multi, providers, muse_direct_connection as direct

class MultiVideoTests(unittest.TestCase):
    def assets(self,n=6,ordered=True):
        return [{"type":"video","mime":"video/mp4","assetId":f"/v1/media/{i}.mp4",**({"segment_index":i} if ordered else {})} for i in range(n)]

    def test_normalize_does_not_discard_extra_assets(self):
        raw={"id":"job","status":"completed","result":{"url":"/v1/media/0.mp4","videos":self.assets()}}
        r=providers._normalize_job(raw,"video")
        self.assertEqual(r["status"],"completed")
        self.assertEqual(len(r["result"]["assets"]),6)
        self.assertEqual(r["result"]["assets"][5]["segment_index"],5)
        raw["result"]["url"]="/v1/media/other.mp4"
        self.assertEqual(providers._normalize_job(raw,"video")["status"],"UNKNOWN")

    def test_explicit_order_only(self):
        rows=self.assets()[::-1]
        self.assertEqual(multi.ordered_indices(rows,60),[5,4,3,2,1,0])
        self.assertIsNone(multi.ordered_indices(self.assets(6,False),60))
        rows[0]["segment_index"]=rows[1]["segment_index"]
        self.assertIsNone(multi.ordered_indices(rows,60))
        self.assertEqual(multi.ordered_indices([{"start_ms":30000,"end_ms":60000},{"start_ms":0,"end_ms":30000}],60),[1,0])
        self.assertIsNone(multi.ordered_indices([{"start_ms":0,"end_ms":20000},{"start_ms":30000,"end_ms":60000}],60))

    def exercise(self,ordered=True,seconds=60,part_seconds=10,n=6):
        with TemporaryDirectory() as td:
            root=Path(td).resolve();task="shot-"+"a"*40
            client=Mock();client.download.side_effect=lambda url,dest,**kw:dest.write_bytes(url.encode())
            def verify(root,rel,aspect,sha=None,**kw):
                path=root/rel;digest=multi.media.file_sha256(path)
                if sha is not None:self.assertEqual(digest,sha)
                duration=seconds if ".merge-" in rel or rel==task+".mp4" else part_seconds
                return path,digest,{"duration_seconds":duration}
            def concat(paths,dest,aspect):
                self.assertEqual([x.read_bytes().decode() for x in paths],[f"/v1/media/{i}.mp4" for i in range(n)])
                dest.write_bytes(b"final")
            manifest={"duration":seconds,"size":"9:16"}
            assets=self.assets(n,ordered)[::-1]
            with patch.object(multi.post,"verify",side_effect=verify),patch.object(multi.media,"concat_scenes",side_effect=concat) as merge:
                if not ordered or abs(n*part_seconds-seconds)>1:
                    with self.assertRaises(multi.ReviewRequired):multi.recover(root,manifest,task,"job",assets,client)
                    merge.assert_not_called()
                    self.assertEqual(len(list(root.glob("*.part-*.mp4"))),n)
                    with self.assertRaises(multi.ReviewRequired):multi.recover(root,manifest,task,"job",assets,client)
                else:
                    r=multi.recover(root,manifest,task,"job",assets,client)
                    self.assertEqual(len(r["parts"]),n)
                    self.assertEqual(r["actual_seconds"],seconds)
                    self.assertEqual(multi.recover(root,manifest,task,"job",assets[::-1],client),r)
                    merge.assert_called_once()
                self.assertEqual(client.download.call_count,n)
                client.video.assert_not_called()

    def test_six_parts(self):self.exercise()
    def test_three_parts(self):self.exercise(seconds=30,n=3)
    def test_unordered_keep_parts(self):self.exercise(ordered=False)
    def test_short_total_keep_parts(self):self.exercise(part_seconds=8)

if __name__=="__main__":unittest.main()
