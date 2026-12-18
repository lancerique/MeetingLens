"""Only synthetic authentication data and simulated provider responses."""
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import io
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import meetinglens as m
import lens_notes as n

class TestClaudeConnection(unittest.TestCase):
    def setUp(self):
        fake=patch.multiple(m, CLAUDE_SOURCES={"windows":"fake-active", "process":"fake-stale"},
             CLAUDE_SOURCE="process",KEYS={"claude":"fake-stale","openai":""},NAMES=m.NAMES.copy())
        fake.start()
        self.addCleanup(fake.stop)

    def test_file_with_bom_and_windows_and_parent_all_available(self):
        with tempfile.TemporaryDirectory() as temp:
            env=Path(temp)/".env"
            env.write_text('ANTHROPIC_API_KEY="fake-project"\n',encoding="utf-8-sig")
            self.assertEqual(m.claude_sources(env,"fake-process","fake-win"),
                 dict(process="fake-process",windows="fake-win",project="fake-project"))

    def test_no_keys_in_settings(self):
        info=m.settings()
        self.assertTrue(info["claudeConflict"])
        self.assertEqual(info["claudeSource"],"process")
        self.assertNotIn("fake-",repr(info))

    def test_lookup_has_no_body_or_prompt_and_no_side_effect(self):
        with patch.object(n,"build_opener") as opener:
            opener.return_value.open.return_value=io.BytesIO(b'{"id":"model-id","type":"model"}')
            info=m.verify_claude({"claudeSource":"windows","claude":"model-id","prompt":"sensitive"})
            req=opener.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,"https://api.anthropic.com/v1/models/model-id")
            self.assertIsNone(req.data)
            self.assertEqual(req.get_method(),"GET")
            self.assertEqual(req.get_header("X-api-key"),"fake-active")
            self.assertNotIn("fake-active",str(info))
            self.assertEqual(m.KEYS["claude"],"fake-stale")

    def test_save_used_in_actual_note_path(self):
        m.configure({"model":m.MODEL,"claudeSource":"windows"})
        with patch.object(n,"post_json",return_value={"stop_reason":"end_turn","content":[{"type":"text","text":"done"}]}) as post:
            n.cloud_notes("claude",m.KEYS["claude"],m.NAMES["claude"],"teams","","sample",True)
            self.assertEqual(post.call_args.args[2]["x-api-key"],"fake-active")

    def test_manual_key_replaces_selected_key(self):
        m.configure({"model":m.MODEL,"claudeSource":"manual","claudeKey":" fake-session "})
        self.assertEqual(m.KEYS["claude"],"fake-session")
        m.configure({"model":m.MODEL,"claudeSource":"manual","claudeKey":""})
        self.assertEqual(m.KEYS["claude"],"fake-session")
        m.configure({"model":m.MODEL,"claudeSource":"none"})
        self.assertFalse(m.settings()["configured"]["claude"])

    def test_bad_format_never_sent(self):
        with patch.object(n,"build_opener") as opener:
            for key in ("","Bearer fake","ANTHROPIC_API_KEY=fake","'fake'","sk-proj-fake","fake\ninvalid"):
                with self.assertRaises(n.NoteError):
                    n.check_claude_model(key,"model")
            opener.assert_not_called()

    def test_http_errors_do_not_return_body(self):
        with patch.object(n,"build_opener") as opener:
            for code in (401,403,404,429):
                opener.return_value.open.side_effect=HTTPError("https://api.anthropic.com/",code,"private",{},io.BytesIO(b'private'))
                with self.assertRaises(n.NoteError) as error:
                    m.verify_claude({"claudeSource":"process"})
                self.assertIn(str(code),str(error.exception))
                self.assertNotIn("private",str(error.exception))

    def test_unknown_source_blocked(self):
        with self.assertRaises(m.HTTPException):
            m.verify_claude({"claudeSource":"OTHER_ENV_VAR"})

if __name__=="__main__":
    unittest.main()
