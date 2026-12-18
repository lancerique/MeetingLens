"""Standalone MeetingLens intelligence CLI; does not rerun Whisper or diarization."""
import argparse
from collections import Counter
from pathlib import Path
from time import perf_counter
import json
import sys
from jsonschema import ValidationError
from intelligence_providers import OllamaProvider, ClaudeProvider
from intelligence_core import (VERSION, PROFILES, CATEGORIES, SYSTEM, EXTRACTION_SCHEMA,
    read_json, write_json, digest, prepare_segments, apply_corrections, chunk_segments,
    evidence_filter, aggregate, rank_ids, prompt_row)


def render_report(report):
    meta=report['metadata']; by_id={f['id']:f for f in report['findings']}
    lines=['# MeetingLens — Meeting intelligence', '', '**AI-generated draft. Verify against original audio before acting.**',
           f"Source: {meta['source']} | Model: {meta['provider']['model']} | Profile: {meta['profile']}",
           f"Chunks analysed: {meta['chunks_processed']}/{meta['chunks_total']} | Rejected/cleared fields: {sum(meta['validation_warnings'].values())}", '']
    if meta['preview']: lines += ['**PARTIAL PREVIEW — not a whole-meeting summary.**','']
    def emit(f):
        lines.append(f"- **{f['id']} [{f['status']}]** {f['statement']}")
        if f['category'] in ('action','commitment'):
            lines.append(f"  - Owner: {f['owner'] or 'Not established'}; due: {f['due'] or 'Not established'}")
        for e in f['evidence']:
            lines.append(f"  - Evidence: segment {e['segment_id']} ({e['start']:.2f}–{e['end']:.2f}s, {e['speaker']}): {json.dumps(e['quote'],ensure_ascii=False)}")
    lines += ['## Executive summary','']
    for i in report['executive_summary_ids']: emit(by_id[i])
    if not report['executive_summary_ids']: lines.append('No accepted findings available.')
    for c in CATEGORIES:
        lines += ['', '## '+('Analyst recommendations (inferences, not meeting agreements)' if c=='recommendation' else c.title()+'s'),'']
        subset=[f for f in report['findings'] if f['category']==c]
        for f in subset: emit(f)
        if not subset: lines.append('None extracted; this does not prove none were discussed.')
    lines += ['', '## Review notes', '', '- Evidence quotes match the source text, not necessarily the original audio.',
              '- Speaker attribution is only as reliable as upstream diarization and human mapping.',
              '- Corrections are suggestions until explicitly approved. See correction_suggestions.json.',
              '- Exact duplicates removed; paraphrased duplicates and conflicting claims may remain.']
    return '\n'.join(lines)+'\n'


def analyse(args, provider):
    run=Path(args.run)
    raw=read_json(run/'transcript.json')
    enriched=read_json(run/'diarization'/'transcript_speakers.json') if args.source=='speakers' else None
    segments=prepare_segments(raw,enriched)
    context=read_json(args.context) if args.context else raw.get('metadata',{}).get('meeting_context',{})
    if not isinstance(context,dict): raise ValueError('Context must be a JSON object.')
    if len(json.dumps(context,ensure_ascii=False))>5000: raise ValueError('Keep context below 5000 characters for this release.')
    vocab=[]
    for k in ('vocabulary','participants','organisations'):
        values=context.get(k,[])
        if not isinstance(values,list) or any(not isinstance(x,str) for x in values): raise ValueError('Invalid context vocabulary.')
        vocab.extend(values)
    rules=read_json(args.corrections) if args.corrections else []
    segments,audit=apply_corrections(segments,rules)
    chunks=chunk_segments(segments,args.chunk_chars)
    selected=chunks[:args.max_chunks] if args.max_chunks else chunks
    signature={'version':VERSION,'provider':provider.identity,'source':args.source,'segments_hash':digest(segments),
               'context':context,'corrections':audit,'profile':args.profile,'chunk_chars':args.chunk_chars,
               'prompt_hash':digest({'system':SYSTEM,'schema':EXTRACTION_SCHEMA}), 'max_chunks':args.max_chunks}
    output=run/'intelligence'/f"{args.profile}_{provider.name}_{digest(signature)[:16]}"
    output.mkdir(parents=True,exist_ok=True); cache=output/'checkpoints'; cache.mkdir(exist_ok=True)
    manifest=output/'manifest.json'
    if manifest.exists() and read_json(manifest)!=signature: raise ValueError('Intelligence checkpoint signature mismatch.')
    write_json(manifest,signature)
    write_json(output/'corrected_transcript.json', {'metadata':{'source':args.source,'correction_count':len(audit)}, 'segments':segments})
    write_json(output/'correction_audit.json',audit)
    print(f'Intelligence output: {output.resolve()}',flush=True)
    print(f'Analysing {len(selected)}/{len(chunks)} chunks (source: {args.source}).',flush=True)
    start=perf_counter(); findings=[]; suggestions=[]; warnings=Counter(); totals=Counter(); new_usage=Counter(); reused=0
    for i,chunk in enumerate(selected,1):
        payload={'profile':PROFILES[args.profile],'meeting_context':context,'segments':[prompt_row(s) for s in chunk]}
        path=cache/f'chunk_{i:04d}.json'; key=digest(payload)
        if path.exists():
            saved=read_json(path)
            if saved['payload_hash']!=key: raise ValueError('Chunk checkpoint mismatch.')
            data=saved['data']; usage=saved['usage']; reused+=1; mode='cached'
        else:
            print(f'Chunk {i}/{len(selected)} — requesting model...',flush=True)
            data,usage=provider.generate(SYSTEM,payload,EXTRACTION_SCHEMA); mode='new'; new_usage.update(usage)
        accepted,proposals,rejected=evidence_filter(data,chunk,vocab)
        write_json(path,{'payload_hash':key,'data':data,'usage':usage})
        findings.extend(accepted); suggestions.extend(proposals); warnings.update(rejected); totals.update(usage)
        print(f'Chunk {i}/{len(selected)} — {mode}: {len(accepted)} accepted, {len(rejected)} validation warnings; elapsed {perf_counter()-start:.1f}s',flush=True)
    findings=aggregate(findings)
    print('Ranking executive findings...',flush=True)
    ids,ranking_usage,ranking_cached=rank_ids(provider,findings,PROFILES[args.profile],cache)
    unique={digest(s):s for s in suggestions}
    report={'metadata':{'version':VERSION,'provider':provider.identity,'source':args.source,'profile':args.profile,
                        'preview':len(selected)<len(chunks),'chunks_processed':len(selected),'chunks_total':len(chunks),
                        'chunks_reused':reused,'ranking_calls_reused':ranking_cached,'current_execution_seconds':round(perf_counter()-start,2),
                        'extraction_token_usage_including_cached_chunks':dict(totals), 'extraction_tokens_current_execution':dict(new_usage), 'ranking_tokens_current_execution':ranking_usage,
                        'validation_warnings':dict(warnings)},'executive_summary_ids':ids,'findings':findings}
    write_json(output/'correction_suggestions.json',list(unique.values()))
    write_json(output/'meeting_intelligence.json',report)
    (output/'meeting_intelligence.md').write_text(render_report(report),encoding='utf-8')
    print(f'Complete: {len(findings)} findings; {len(unique)} correction suggestions. Review {output / "meeting_intelligence.md"}')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',required=True,help='Completed transcription run directory')
    p.add_argument('--source',choices=['raw','speakers'],default='raw')
    p.add_argument('--provider',choices=['ollama','claude'],default='ollama')
    p.add_argument('--model',help='Provider-specific model name')
    p.add_argument('--profile',choices=PROFILES,default='general')
    p.add_argument('--context',help='Optional context JSON override')
    p.add_argument('--corrections',help='Human-approved correction list JSON')
    p.add_argument('--allow-cloud',action='store_true',help='Explicitly allow approved external data processing')
    p.add_argument('--gpu-auto',action='store_true',help='Allow Ollama to choose GPU offload; default CPU')
    p.add_argument('--chunk-chars',type=int,default=8500)
    p.add_argument('--max-chunks',type=int,help='Preview only first N chunks; separate checkpoints')
    a=p.parse_args()
    if not 1500<=a.chunk_chars<=10000 or (a.max_chunks is not None and a.max_chunks<1): p.error('Invalid chunk limits.')
    if not (Path(a.run)/'transcript.json').is_file(): p.error('Select a run directory containing transcript.json.')
    if a.provider=='claude' and not a.allow_cloud: p.error('Cloud processing disabled; --allow-cloud is required.')
    try:
        provider=OllamaProvider(a.model or 'qwen3:8b',a.gpu_auto) if a.provider=='ollama' else ClaudeProvider(a.model or 'claude-sonnet-5-5',a.allow_cloud)
        analyse(a,provider)
    except KeyboardInterrupt:
        print('\nInterrupted. Rerun the identical command to reuse saved chunks.',file=sys.stderr); return 130
    except (ValueError, KeyError, OSError, RuntimeError, ValidationError) as e:
        # ValidationError can include transcript excerpts; do not echo model payloads.
        msg='Model output failed schema validation.' if isinstance(e,ValidationError) else str(e)
        print(f'Intelligence error: {msg}',file=sys.stderr); return 1
    return 0

if __name__=='__main__':
    raise SystemExit(main())
