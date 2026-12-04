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
