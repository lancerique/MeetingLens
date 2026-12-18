"""Offline regression tests. All data in this module is synthetic."""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from docx import Document
from fastapi import HTTPException

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import meetinglens as app
import lens_notes as notes


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        opts=patch.multiple(app,STORE=root/"studio", OUTPUT=root/"output",legacy={},
                            KEYS={"openai":"test","claude":"test"})
        opts.start()
        self.addCleanup(opts.stop)
        self.raw=app.detail("example")
        self.text=notes.transcript_text(self.raw["rows"])

    def test_teams(self):
        n=app.create_note("example",{"kind":"teams","provider":"local"})
        self.assertIn("Sam will",n["text"])
        self.assertLess(len(n["text"]),690)
        self.assertIn("Maya",n["text"])

    def test_minutes(self):
        n=app.create_note("example",{"kind":"minutes","provider":"local"})
        for heading in ("Discussion","Decisions","Follow-ups","Risks","Open questions"):
            self.assertIn("## "+heading,n["text"])
        self.assertIn("[00:09]",n["text"])

    def test_transcript_edits_preserve_original(self):
        app.review("example",{"index":2,"current":self.raw["rows"][2]["text"],"text":"Lee will share the guide."})
        self.assertIn(b"Lee will",app.export("example","transcript","txt").body)
        self.assertIn(b"Sam will",app.export("example","original","txt").body)
        self.assertNotEqual(app.detail("example")["version"],self.raw["version"])
        with self.assertRaises(HTTPException):
            app.review("example",{"index":2,"current":"Stale","text":"Overwrite"})

    def test_word_export_and_edits(self):
        n=app.create_note("example",{"kind":"minutes","provider":"local"})
        doc=Document(io.BytesIO(app.export("example",n["id"],"docx").body))
        self.assertTrue(any("Sam will" in p.text for p in doc.paragraphs))
        app.edit_note("example",n["id"],{"text":"Reviewed by Jo"})
        self.assertEqual(app.export("example",n["id"],"txt").body,b"Reviewed by Jo\n")

    def test_existing_meeting(self):
        source=app.OUTPUT/"Earlier meeting"/"run"/"transcript.json"
        app.save(source,{"segments":self.raw["rows"]})
        old=next(m for m in app.meetings() if m.get("legacy"))
        before=source.read_bytes()
        self.assertEqual(app.detail(old["id"])["rows"],self.raw["rows"])
        app.create_note(old["id"],{"provider":"local","kind":"minutes"})
        self.assertEqual(before,source.read_bytes())

    def test_external_request_requires_consent_and_matching_version(self):
        for who in ("claude","openai"):
            body={"provider":who,"model":app.NAMES[who],"kind":"custom","prompt":"Summarise","version":self.raw["version"]}
            with patch.object(notes,"post_json") as post:
                with self.assertRaises(notes.NoteError):
                    app.create_note("example",body)
                with self.assertRaises(HTTPException):
                    app.create_note("example",dict(body,approved=True,version="old"))
                post.assert_not_called()

    def test_claude_full_text_and_custom_prompt(self):
        response={"stop_reason":"end_turn","content":[{"type":"text","text":"The pilot is on Monday."}]}
        with patch.object(notes,"post_json",return_value=response) as post:
            n=app.create_note("example",dict(kind="custom",provider="claude",prompt="When is the pilot?",
                 version=self.raw["version"],model=app.NAMES["claude"],approved=True))
            url,body,headers=post.call_args.args
            self.assertEqual(url,"https://api.anthropic.com/v1/messages")
            self.assertIn(self.text,body["messages"][0]["content"])
            self.assertIn("When is the pilot?",body["messages"][0]["content"])
            self.assertEqual(n["text"],"The pilot is on Monday.")

    def test_openai_response_and_incomplete(self):
        response={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"Pilot on Monday."}]}]}
        with patch.object(notes,"post_json",return_value=response) as post:
            n=app.create_note("example",dict(kind="minutes",provider="openai",model=app.NAMES["openai"],
                 version=self.raw["version"],approved=True))
            url,body,headers=post.call_args.args
            self.assertEqual(url,"https://api.openai.com/v1/responses")
            self.assertIn(self.text,body["input"])
            self.assertFalse(body["store"])
            self.assertEqual(n["text"],"Pilot on Monday.")
            post.return_value={"status":"incomplete"}
            with self.assertRaises(notes.NoteError):
                notes.cloud_notes("openai","test","model","teams","",self.text,True)

    def test_id_scope_and_keys(self):
        with self.assertRaises(HTTPException):
            app.status("../private")
        self.assertNotIn("test",str(app.settings()))
        with self.assertRaises(HTTPException):
            app.export("example","../notes","txt")

    def test_long_transcript_is_whole_for_cloud(self):
        text="BEGIN\n"+"an important finding. "*10000+"END"
        with patch.object(notes,"post_json",return_value={"stop_reason":"end_turn","content":[{"type":"text","text":"Done"}]}) as post:
            notes.cloud_notes("claude","test","model","minutes","",text,True)
            self.assertIn(text,post.call_args.args[1]["messages"][0]["content"])

if __name__=="__main__":
    unittest.main()
