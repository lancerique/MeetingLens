import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from intelligence_core import prepare_segments, apply_corrections, evidence_filter, chunk_segments, aggregate
from intelligence import analyse
from intelligence_providers import ClaudeProvider

RAW={'metadata':{'file_name':'test.wav','meeting_context':{'vocabulary':['Databricks']}},'segments':[{'id':1,'start':0,'end':5,'text':'Alex will review the database proposal on Friday.'},{'id':2,'start':5,'end':8,'text':'We should explore the idea.'}]}

def finding():
    return {'category':'action','status':'agreed','statement':'Alex will review the proposal.','owner':'Alex','due':'Friday','evidence':[{'segment_id':1,'quote':'Alex will review the database proposal on Friday.'}]}

class FakeProvider:
    name='fake'; identity={'provider':'fake','model':'fake'}
    def __init__(self): self.calls=0
    def generate(self,system,payload,schema):
        self.calls+=1
        data={'selected_ids':[payload['candidates'][0]['id']]} if 'candidates' in payload else {'findings':[finding()],'corrections':[{'segment_id':1,'original':'database','replacement':'Databricks'}]}
        return data,{'input_tokens':10,'output_tokens':5}

class Tests(unittest.TestCase):
    def setUp(self): self.segments=prepare_segments(RAW)
    def test_evidence(self):
        f,s,w=evidence_filter({'findings':[finding()],'corrections':[]},self.segments,[])
        self.assertEqual(f[0]['owner'],'Alex'); self.assertFalse(w)
    def test_fabricated_quote(self):
        f=finding(); f['evidence'][0]['quote']='A fabricated quote'
        self.assertFalse(evidence_filter({'findings':[f],'corrections':[]},self.segments,[])[0])
    def test_bad_segment_id(self):
        f=finding(); f['evidence'][0]['segment_id']=99
        self.assertFalse(evidence_filter({'findings':[f],'corrections':[]},self.segments,[])[0])
    def test_unsupported_owner(self):
        f=finding(); f['owner']='Someone else'
        self.assertEqual(evidence_filter({'findings':[f],'corrections':[]},self.segments,[])[0][0]['owner'],'')
    def test_decision_requires_agreement(self):
        f=finding(); f.update(category='decision',status='proposed')
        self.assertFalse(evidence_filter({'findings':[f],'corrections':[]},self.segments,[])[0])
    def test_corrections_preserve_raw(self):
        r,a=apply_corrections(self.segments,[{'segment_id':1,'original':'database','replacement':'Databricks'}])
        self.assertIn('Databricks',r[0]['text']); self.assertIn('database',r[0]['raw_text']); self.assertIn('database',self.segments[0]['text'])
    def test_correction_invalid(self):
        with self.assertRaises(ValueError): apply_corrections(self.segments,[{'segment_id':1,'original':'absent','replacement':'Databricks'}])
    def test_mismatched_speaker_text(self):
        bad=json.loads(json.dumps(RAW)); bad['segments'][0]['text']='wrong'
        with self.assertRaises(ValueError): prepare_segments(RAW,bad)
    def test_chunk_integrity(self):
        self.assertEqual([r for c in chunk_segments(self.segments,250) for r in c],self.segments)
    def test_cloud_gate(self):
        with self.assertRaises(ValueError): ClaudeProvider('test',False)
    def test_dedup(self):
        f=evidence_filter({'findings':[finding()],'corrections':[]},self.segments,[])[0]
        self.assertEqual(len(aggregate(f+f)),1)
    def test_pipeline_resume(self):
        with tempfile.TemporaryDirectory() as t:
            run=Path(t); (run/'transcript.json').write_text(json.dumps(RAW))
            args=argparse.Namespace(run=t,source='raw',context=None,corrections=None,chunk_chars=6500,max_chunks=None,profile='general')
            p=FakeProvider(); report=analyse(args,p); self.assertEqual(p.calls,2); self.assertEqual(len(report['findings']),1)
            again=analyse(args,p); self.assertEqual(p.calls,2); self.assertEqual(again['metadata']['chunks_reused'],1)
            self.assertEqual(json.loads((run/'transcript.json').read_text()),RAW)

if __name__=='__main__': unittest.main()
