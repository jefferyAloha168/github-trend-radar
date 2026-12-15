import importlib.util
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('radar_update', Path(__file__).parents[1] / 'radar/update_radar.py')
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)

class UpdateTests(unittest.TestCase):
    def test_permanent_membership_survives_drop_and_missing_search(self):
        archive = {}
        self.assertFalse(r.retain_legend(archive, {"full_name": "a/low", "stars":14999}))
        self.assertTrue(r.retain_legend(archive, {"full_name": "a/top", "stars":15000}))
        first = archive["a/top"]["qualified_at"]
        self.assertTrue(r.retain_legend(archive, {"full_name": "a/top", "stars":14000}))
        self.assertEqual(archive["a/top"]["qualified_at"], first)
        self.assertEqual(archive["a/top"]["section"], "legends")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/"legends.json"
            f.write_text(json.dumps(archive))
            with patch.object(r, "LEGENDS_FILE", f), patch.object(r, "http_get") as fetch:
                loaded = r.load_legends()
                self.assertIn("a/top", loaded)
                fetch.assert_not_called()

    def test_corrupt_permanent_list_is_not_silently_reset(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"legends.json"; f.write_text('[]')
            with patch.object(r, "LEGENDS_FILE", f):
                with self.assertRaises(RuntimeError): r.load_legends()

    def test_three_lists_partition_without_truncation(self):
        recent = r.NOW.isoformat()
        def repo(stars):
            return {"stars": stars, "found_by": {"AI"}, "description":"AI tool",
                    "pushed_at": recent, "created_at": (r.NOW-timedelta(days=40)).isoformat(), "topics": []}
        pool = {"x/mid"+str(i): repo(1000+i) for i in range(301)}
        pool.update({"x/top":repo(15000), "x/growth":repo(20000), "x/small":repo(999), "x/former":repo(14000)})
        pool["x/older"] = {**repo(1400), "pushed_at": (r.NOW-timedelta(days=60)).isoformat()}
        cached = {"full_name":"x/missing", "section":"legends", "stars":16000,
                  "keywords":["AI"], "desc":"AI tool", "qualified_at":"2026-01-01",
                  "checked_at":"2026-01-01", "url":"https://github.com/x/missing"}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.multiple(r, DATA_JS=root/"data.js", DATA_PREV=root/"prev.js",
                                LEGENDS_FILE=root/"legends.json", LOG_DIR=root), \
                 patch.object(r, "load_history", return_value={}), \
                 patch.object(r, "load_legends", return_value={"x/stale":dict(cached, full_name="x/stale", pushed_at="2020-01-01T00:00:00Z"), "x/missing":cached, "x/former":dict(cached, full_name="x/former")}), \
                 patch.object(r, "fetch_trending", return_value={name:{"trend_gain":150} for name in
                     ("x/growth","x/top","x/older","x/former","x/small")}), \
                 patch.object(r, "run_searches", return_value=(pool,177,0)), \
                 patch.object(r, "translate_descriptions"), patch.object(r, "apply_usage_overrides"), \
                 patch.object(r, "write_share_file"), patch.object(r, "save_history"):
                self.assertEqual(r.main(),0)
            payload=json.loads((root/"data.js").read_text().split("=",1)[1].strip().rstrip(";"))
            self.assertEqual(payload["meta"]["counts"], {"fast":1,"established":302,"legends":4})
            sections={k:{x["full_name"] for x in payload["repos"] if x["section"]==k}
                      for k in ["fast","established","legends"]}
            self.assertFalse(sections["established"] & sections["legends"])
            self.assertEqual(sections["fast"], {"x/small"})
            self.assertFalse(sections["fast"] & sections["legends"])
            self.assertIn("x/former", sections["legends"])
            self.assertIn("x/missing", sections["legends"])
            saved=json.loads((root/"legends.json").read_text())
            self.assertIn("x/stale", saved)
            self.assertEqual(saved["x/missing"]["checked_at"], "2026-01-01")

    def test_inactive_archive_is_hidden_but_can_return(self):
        old = {"full_name":"a/b", "stars":16000, "pushed_at":"2020-01-01T00:00:00Z"}
        archive = {"a/b":old}
        self.assertEqual(r.visible_legends(archive), [])
        self.assertIn("a/b", archive)
        old["pushed_at"] = r.NOW.isoformat()
        self.assertEqual(len(r.visible_legends(archive)), 1)
        day = r.date(2026, 12, 15)
        self.assertFalse(r.inactive({"pushed_at":"2024-12-14T16:00:00Z"}, day))
        self.assertTrue(r.inactive({"pushed_at":"2024-12-14T15:59:59Z"}, day))
        self.assertFalse(r.inactive({"pushed_at":"2022-02-28T00:00:00Z"}, r.date(2024,2,29)))

    def test_topic_synonyms(self):
        for text, category, key in [("AI video-editor", "create", "內容製作"),
                                    ("食譜助手", "life", "生活應用"),
                                    ("habit_tracker app", "life", "生活應用")]:
            self.assertEqual(r.classify_category({"description":text}), category)
            self.assertIn(key, r.match_keywords({"description":text}))

    def test_only_seven_day_baseline(self):
        history = {'owner/repo': {(r.TODAY - timedelta(days=10)).isoformat(): 100,
                                   (r.TODAY - timedelta(days=5)).isoformat(): 200}}
        self.assertIsNone(r.baseline_from_history(history, 'owner/repo'))
        history['owner/repo'][(r.TODAY-timedelta(days=7)).isoformat()] = 150
        self.assertEqual(r.baseline_from_history(history, 'owner/repo'), (150, 7))

    def test_incomplete_search_is_failure(self):
        with patch.object(r, 'http_get', return_value=json.dumps({'items': [], 'incomplete_results': True})):
            with self.assertRaises(RuntimeError): r.search_repos('AI')

    def test_partial_update_does_not_replace_existing_files(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)/'data.js'; history = Path(d)/'history.json'
            data.write_text('previous'); history.write_text('{}')
            with patch.multiple(r, DATA_JS=data, HISTORY_FILE=history, LOG_DIR=Path(d)), \
                 patch.object(r, 'fetch_trending', return_value={'a/b': {'stars': 500}}), \
                 patch.object(r, 'run_searches', return_value=({}, 1, 1)):
                self.assertEqual(r.main(), 2)
            self.assertEqual(data.read_text(), 'previous')
            self.assertEqual(history.read_text(), '{}')

    def test_corrupt_history_stops_instead_of_resetting(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'history.json'; f.write_text('broken')
            with patch.object(r, 'HISTORY_FILE', f):
                with self.assertRaises(RuntimeError): r.load_history()
            self.assertEqual(f.read_text(), 'broken')

    def test_human_translation_skips_machine_request(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); plain=base/'plain.json'; desc='A useful tool.'
            key=r.hashlib.md5(desc.encode()).hexdigest()[:16]
            plain.write_text(json.dumps({key:{'zh':'既有白話介紹','t':r.TODAY.isoformat()}}))
            rows=[{'desc':desc}]
            with patch.multiple(r, MACHINE_TRANSLATION=True, PLAIN_FILE=plain, HISTORY_DIR=base, SHARE_DIR=base,
                                TRANSLATIONS_FILE=base/'translations.json',PENDING_PLAIN=base/'pending.json'), \
                 patch.object(r, 'gtx_translate') as translate:
                r.translate_descriptions(rows)
                translate.assert_not_called()
            self.assertEqual(rows[0]['desc_zh'],'既有白話介紹')

    def test_transient_server_error_retries_only_request(self):
        import io
        import urllib.error
        failure=urllib.error.HTTPError('https://api.github.com/test',503,'busy',{},None)
        with patch.object(r.urllib.request,'urlopen',side_effect=[failure,io.BytesIO(b'ok')]) as request, patch.object(r.time,'sleep'):
            self.assertEqual(r.http_get('https://api.github.com/test', api=True, retries=2),'ok')
            self.assertEqual(request.call_count,2)

    def test_download_promotions_are_reviewable_not_removed(self):
        rows=[{'full_name':'a/download','desc':'Brand for Windows 10/11.',
               'topics':['brand-download','brand-installer'],'usage':'install'}]
        r.apply_quality_flags(rows)
        self.assertEqual(len(rows),1)
        self.assertIn('review_required',rows[0])
        self.assertIn('不提供安裝建議',rows[0]['usage'])

    def test_windows_support_alone_does_not_flag_tools(self):
        rows=[{'full_name':'a/tool','desc':'Cross-platform CLI supporting Windows',
               'topics':['cli','windows'],'usage':'read docs'}]
        r.apply_quality_flags(rows)
        self.assertNotIn('review_required',rows[0])
        self.assertEqual(rows[0]['usage'],'read docs')

    def test_invalid_additions_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'additions.json'; f.write_text(json.dumps({'bad-key':'文字'}))
            with self.assertRaises(ValueError): r.read_additions(str(f))
            f.write_text(json.dumps({'a'*16:'x'*401}))
            with self.assertRaises(ValueError): r.read_additions(str(f))

    def test_rebuild_does_not_turn_old_data_into_new_update(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); data=base/'data.js'; plain=base/'plain.json'
            payload={'meta':{'generated_at':'2026-11-30T14:00:01+08:00'},'repos':[{'full_name':'a/b','desc':'</script><script>alert(1)</script>','usage':''}]}
            data.write_text('window.RADAR_DATA = '+json.dumps(payload)+';')
            plain.write_text('{}')
            with patch.multiple(r, DATA_JS=data, PLAIN_FILE=plain, SHARE_DIR=base,
                                PENDING_PLAIN=base/'pending.json'), \
                 patch.object(r, 'apply_usage_overrides'), patch.object(r,'write_share_file'):
                r.apply_plain_and_republish()
            raw=data.read_text()
            self.assertNotIn('</script>',raw)
            parsed=json.loads(raw[raw.index('{'):raw.rindex('}')+1])
            self.assertEqual(parsed,payload)

if __name__=='__main__': unittest.main()
