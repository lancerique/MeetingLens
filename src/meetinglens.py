"""Local MeetingLens app. Launch with python src/meetinglens.py."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Lock, Timer
import hashlib
import json
import os
import re
import secrets
import time
import uuid
import webbrowser

from dotenv import load_dotenv, dotenv_values
from lens_notes import check_claude_model, claude_headers
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, HTMLResponse
from lens_notes import (NoteError, PROVIDERS, TITLES, local_notes, cloud_notes, transcript_text, word_file)

BASE = Path(__file__).resolve().parent.parent
UI = BASE / "src" / "lens_ui"
def windows_user_key():
    if os.name=="nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as registry:
                value,kind=winreg.QueryValueEx(registry,"ANTHROPIC_API_KEY")
                if kind in (winreg.REG_SZ,winreg.REG_EXPAND_SZ):
                    return value.strip()
        except OSError:
            pass
    return ""


def claude_sources(path,inherited,windows):
    file_value=dotenv_values(path,encoding="utf-8-sig",interpolate=False).get("ANTHROPIC_API_KEY")
    options={"process":inherited.strip(),"project":(file_value or "").strip(),"windows":windows.strip()}
    return {k:v for k,v in options.items() if v}


# Capture the inherited value before python-dotenv fills in missing variables.
# Only the process and project sources can become active without explicit selection.
CLAUDE_SOURCES=claude_sources(BASE/".env",os.getenv("ANTHROPIC_API_KEY",""),windows_user_key())
CLAUDE_SOURCE=next((k for k in ("process","project") if k in CLAUDE_SOURCES),"none")
load_dotenv(BASE / ".env", override=False,encoding="utf-8-sig")
DATA = Path(os.getenv("MEETINGLENS_DATA_DIR") or BASE/"data").expanduser().resolve()
OUTPUT = Path(os.getenv("MEETINGLENS_OUTPUT_DIR") or DATA/"output").expanduser().resolve()
STORE = DATA/"studio"
MAX_BYTES = 2 * 1024**3
FORMATS = {"mp3","wav","m4a","mp4","webm","ogg","flac","mov","aac"}
MODELS = ("tiny","tiny.en","base","small","medium","large-v3")
KEYS = {"openai":os.getenv("OPENAI_API_KEY",""),"claude":CLAUDE_SOURCES.get(CLAUDE_SOURCE,"")}
NAMES = {"openai":os.getenv("OPENAI_MODEL","gpt-4.1-mini"),"claude":os.getenv("ANTHROPIC_MODEL","claude-sonnet-5-5")}
MODEL = os.getenv("MEETINGLENS_MODEL","small")
PORT = int(os.getenv("MEETINGLENS_PORT","8765"))
TOKEN = secrets.token_urlsafe(32)
app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
queue = ThreadPoolExecutor(max_workers=1)
locked = Lock()
jobs = {}
legacy = {}
ID = re.compile(r"(?:[0-9a-f]{32}|example|old-[0-9a-f]{24})\Z")

def check(ok, msg, status=400):
    if not ok:
        raise HTTPException(status,msg)

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def save(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp = path.with_name(uuid.uuid4().hex+".tmp")
    try:
        temp.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)

def folder(mid):
    check(ID.fullmatch(mid) and not (STORE/mid).is_symlink(), "Invalid meeting.",404)
    return STORE/mid

def scan():
    if not OUTPUT.is_dir():
        return
    for root, dirs, files in os.walk(OUTPUT):
        dirs[:] = [x for x in dirs if x not in {"intelligence","checkpoints","diarization","_studio"}]
        p = Path(root)/"transcript.json"
        if "transcript.json" in files and p.resolve().is_relative_to(OUTPUT) and p.is_file():
            key = "old-"+hashlib.sha256(str(p.relative_to(OUTPUT)).encode()).hexdigest()[:24]
            legacy[key] = p

def source(mid):
    folder(mid)
    if mid=="example":
        return UI/"example.json"
    if mid.startswith("old-"):
        if mid not in legacy:
            scan()
        path=legacy.get(mid)
        check(path and path.resolve().is_relative_to(OUTPUT) and path.is_file(),"Transcript unavailable.",404)
        return path
    return OUTPUT/"_studio"/mid/"transcript.json"

def rows_for(mid, raw=False):
    path=source(mid)
    check(path.is_file(), "Transcript is not ready.",409)
    try:
        data=read(path)
        rows=data if mid=="example" else data["segments"]
        result=[dict(start=max(0,float(r["start"])),end=float(r["end"]),text=str(r["text"]).strip(),
                     speaker=r.get("speaker_name") or r.get("speaker") or "") for r in rows if r["text"].strip()]
        check(result, "No speech found in this transcript.")
        corrections=folder(mid)/"review.json"
        if not raw and corrections.is_file() and not corrections.is_symlink():
            patches=read(corrections)
            for i,row in enumerate(result):
                patch=patches.get(str(i))
                if patch and patch["original"]==row["text"] and patch["start"]==row["start"]:
                    row.update(original=row["text"],text=patch["replacement"])
        return result
    except (KeyError,ValueError,TypeError,OSError,AttributeError):
        raise HTTPException(422,"The transcript format could not be read.") from None

def version_of(rows):
    return hashlib.sha256(transcript_text(rows).encode()).hexdigest()

def notes(mid):
    saved=[]
    for p in folder(mid).glob("note-*.json"):
        try:
            if not p.is_symlink():
                saved.append(read(p))
        except (OSError,ValueError):
            continue
    return sorted(saved, key=lambda n:n["time"],reverse=True)

def status(mid):
    home=folder(mid)
    path=home/"meeting.json"
    if mid=="example":
        meta=dict(id=mid,title="Product pilot review",status="ready",time=0,duration=24,ext="wav",example=True)
    elif mid.startswith("old-"):
        p=source(mid)
        title=p.parent.parent.name if p.parent.parent!=OUTPUT and p.parent!=OUTPUT else p.parent.name
        meta=dict(id=mid,title=title.replace("_"," "),status="ready",time=p.stat().st_mtime,legacy=True)
    else:
        check(path.is_file(),"Meeting unavailable.",404)
        meta=read(path)
        if mid in jobs:
            meta.update(jobs[mid])
        elif source(mid).is_file():
            meta["status"]="ready"
        elif meta["status"] in ("queued","working"):
            meta.update(status="failed",error="Conversion was interrupted. Select Retry to restart.")
    meta["noteCount"]=len(list(home.glob("note-*.json")))
    return meta

def media_path(meta):
    if meta.get("example"):
        return UI/"example.wav"
    if meta.get("legacy"):
        return None
    return folder(meta["id"])/("recording."+meta["ext"])

def report(mid, **changes):
    jobs[mid]={**jobs.get(mid,{}),**changes}

def transcribe(mid, model):
    path=folder(mid)/"meeting.json"
    meta=read(path)
    try:
        report(mid,status="working",stage="Loading the speech model",progress=0)
        from faster_whisper import WhisperModel
        opts=dict(device="cpu",compute_type="int8",cpu_threads=min(os.cpu_count() or 4,8),num_workers=1)
        try:
            engine=WhisperModel(model,local_files_only=True,**opts)
        except Exception:
            report(mid,stage="Downloading the speech model for first use")
            engine=WhisperModel(model,**opts)
        report(mid,stage="Reading the recording")
        segments,info=engine.transcribe(str(media_path(meta)),beam_size=5,vad_filter=True)
        duration=info.duration
        report(mid,stage="Transcribing",duration=duration)
        rows=[]
        for part in segments:
            if part.text.strip():
                rows.append(dict(id=len(rows),start=part.start,end=part.end,text=part.text.strip()))
            report(mid,progress=min(99,int(100*part.end/max(1,duration))))
        if not rows:
            raise NoteError("No clear speech detected. Try a recording with audible speech.")
        save(source(mid),dict(metadata=dict(file_name=meta["filename"],duration_seconds=duration,
             model=model,language=info.language,engine="faster-whisper"),segments=rows))
        meta.update(status="ready",duration=duration,language=info.language,progress=100)
    except Exception as exc:
        stage=jobs.get(mid,{}).get("stage","")
        error="Could not convert this recording. Check that it contains a playable audio track."
        if isinstance(exc, NoteError):
            error=str(exc)
        elif isinstance(exc,ImportError):
            error="Missing speech dependencies. Run the MeetingLens setup again."
        elif "model" in stage:
            error="Could not load the speech model. Check internet access for the first download or choose a cached model in Settings."
        elif "Transcribing" in stage:
            error="Speech processing failed. Try a smaller model in Settings or a shorter recording."
        meta.update(status="failed",error=error)
        print(f"Conversion failed during {stage} ({type(exc).__name__}).",flush=True)
    finally:
        save(path,meta)
        jobs.pop(mid,None)

@app.middleware("http")
async def local_only(request: Request, call_next):
    host=request.headers.get("host","")
    if host not in (f"127.0.0.1:{PORT}",f"localhost:{PORT}"):
        return Response(status_code=403)
    if request.headers.get("sec-fetch-site")=="cross-site":
        return Response(status_code=403)
    if request.url.path.startswith("/api/") and request.cookies.get("lens-session")!=TOKEN:
        return Response(status_code=403)
    if request.method!="GET":
        if request.headers.get("origin")!=f"http://{host}" or request.headers.get("x-lens")!="1":
            return Response(status_code=403)
        if request.url.path!="/api/upload" and int(request.headers.get("content-length","0"))>1024*1024:
            return Response(status_code=413)
    result=await call_next(request)
    result.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
        "Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})
    return result

@app.exception_handler(NoteError)
async def note_error(request,exc):
    return JSONResponse({"detail":str(exc)},status_code=422)

@app.get("/")
def index():
    response=HTMLResponse((UI/"index.html").read_text(encoding="utf-8"))
    response.set_cookie("lens-session",TOKEN,httponly=True,samesite="strict")
    return response

@app.get("/assets/{name}")
def asset(name:str):
    check(name in {"app.css","app.js","icons.js","inter.woff2","example.wav"},"Missing file.",404)
    return FileResponse(UI/name,media_type={"js":"text/javascript","css":"text/css","woff2":"font/woff2","wav":"audio/wav"}[name.split(".")[-1]])

@app.get("/api/settings")
def settings():
    return dict(model=MODEL,models=MODELS,names=NAMES.copy(),configured={p:bool(k) for p,k in KEYS.items()},
                claudeSource=CLAUDE_SOURCE,claudeOptions=list(CLAUDE_SOURCES),
                claudeConflict=len(set(CLAUDE_SOURCES.values()))>1)


def selected_claude(body):
    choice=body.get("claudeSource","current")
    raw=body.get("claudeKey","")
    check(isinstance(raw,str) and isinstance(choice,str),"Invalid Claude settings.")
    if choice=="none" or body.get("claudeClear") is True:
        return "none",""
    if choice=="manual" or (choice=="current" and raw.strip()):
        if not raw.strip() and CLAUDE_SOURCE=="manual":
            return "manual",KEYS["claude"]
        claude_headers(raw)
        return "manual",raw.strip()
    if choice=="current":
        return CLAUDE_SOURCE,KEYS["claude"]
    check(choice in CLAUDE_SOURCES,"Select an available key source.")
    return choice,CLAUDE_SOURCES[choice]


@app.post("/api/settings/test-claude")
def verify_claude(body:dict):
    _,key=selected_claude(body)
    check(key,"Choose a Claude key source before testing.")
    return {"message":check_claude_model(key,body.get("claude",NAMES["claude"]))}

@app.post("/api/settings")
def configure(body:dict):
    global MODEL,CLAUDE_SOURCE
    selected,key_value=selected_claude(body)
    check(body.get("model") in MODELS or body.get("model")==MODEL,"Unknown speech model.")
    configs={}
    for p in KEYS:
        name=str(body.get(p,NAMES[p])).strip()
        check(re.fullmatch(r"[a-zA-Z0-9._-]{1,100}",name),"Check the API model name.")
        key=key_value if p=="claude" else str(body.get(p+"Key","")).strip()
        check(p=="claude" or not key or (key.isascii() and key.isprintable() and " " not in key),"Check your API key.")
        configs[p]=(name,key)
    MODEL=body["model"]
    CLAUDE_SOURCE=selected
    KEYS["claude"]=key_value
    for p,(name,key) in configs.items():
        NAMES[p]=name
        if key:
            KEYS[p]=key
        if body.get(p+"Clear") is True:
            KEYS[p]=""
    return settings()

@app.get("/api/meetings")
def meetings():
    scan()
    ids=[p.name for p in STORE.glob("*") if re.fullmatch("[0-9a-f]{32}",p.name) and (p/"meeting.json").is_file()]
    results=[]
    for mid in ids+list(legacy)+["example"]:
        try:
            m=status(mid)
            if m["status"]!="uploaded":
                results.append(m)
        except (OSError,ValueError,HTTPException):
            continue
    return sorted(results,key=lambda m:m["time"],reverse=True)

@app.get("/api/search")
def search_index():
    return [dict(m,body=" ".join(n["text"] for n in notes(m["id"]))) for m in meetings()]

@app.post("/api/upload")
async def upload(request:Request,name:str):
    filename=name.replace("\\","/").split("/")[-1].strip()
    ext=filename.rpartition(".")[2].lower()
    check(ext in FORMATS and 0<len(filename)<=250, "Choose a supported audio or video recording.")
    total=int(request.headers.get("content-length","0"))
    check(0<total<=MAX_BYTES,"Choose a non-empty recording up to 2 GB.",413)
    mid=uuid.uuid4().hex
    home=folder(mid)
    home.mkdir(parents=True)
    dest=home/("recording."+ext)
    saved=0
    try:
        with dest.open("xb") as f:
            async for chunk in request.stream():
                saved+=len(chunk)
                check(saved<=MAX_BYTES,"File too large.",413)
                f.write(chunk)
        check(total==saved,"Upload incomplete. Please retry.")
        meta=dict(id=mid,filename=filename,ext=ext,title=Path(filename).stem.replace("_"," ").strip() or "Meeting",
                  size=saved,time=time.time(),status="uploaded")
        save(home/"meeting.json",meta)
        return meta
    except BaseException:
        dest.unlink(missing_ok=True)
        raise

@app.post("/api/convert/{mid}")
def convert(mid:str):
    with locked:
        m=status(mid)
        check(m["status"] in ("uploaded","failed") and mid not in jobs,"This recording has already started.",409)
        m.update(status="queued",model=MODEL)
        m.pop("error",None)
        save(folder(mid)/"meeting.json",m)
        report(mid,status="queued",stage="Waiting to start",progress=0)
        queue.submit(transcribe,mid,MODEL)
    return status(mid)

@app.get("/api/meetings/{mid}")
def detail(mid:str):
    m=status(mid)
    if m["status"]=="ready":
        rows=rows_for(mid)
        path=media_path(m)
        m.update(rows=rows,version=version_of(rows),notes=notes(mid),duration=m.get("duration") or rows[-1]["end"],audio=bool(path and path.is_file()))
    return m

@app.post("/api/review/{mid}")
def review(mid:str,body:dict):
    i=body.get("index")
    value=body.get("text")
    check(isinstance(value,str) and 0<len(value.strip())<=15000,"Enter a non-empty transcript line.")
    with locked:
        rows=rows_for(mid)
        check(type(i) is int and 0<=i<len(rows),"Unknown transcript line.")
        row=rows[i]
        check(row["text"]==body.get("current"),"This line has changed. Refresh to see it.",409)
        file=folder(mid)/"review.json"
        patches=read(file) if file.is_file() else {}
        original=row.get("original",row["text"])
        if value.strip()==original:
            patches.pop(str(i),None)
        else:
            patches[str(i)]=dict(original=original,replacement=value.strip(),start=row["start"])
        save(file,patches)
    return {"saved":True}

@app.get("/api/media/{mid}")
def media(mid:str):
    path=media_path(status(mid))
    check(path and path.is_file() and not path.is_symlink(),"Recording unavailable.",404)
    return FileResponse(path,media_type={"mp4":"video/mp4","mov":"video/quicktime","webm":"video/webm",
        "m4a":"audio/mp4","wav":"audio/wav","mp3":"audio/mpeg","aac":"audio/aac","flac":"audio/flac","ogg":"audio/ogg"}.get(path.suffix[1:]))

@app.post("/api/notes/{mid}")
def create_note(mid:str,body:dict):
    m=status(mid)
    rows=rows_for(mid)
    kind,provider=body.get("kind"),body.get("provider")
    check(kind in TITLES and provider in PROVIDERS, "Choose a note format and source.")
    prompt=str(body.get("prompt","")).strip()
    check(len(prompt)<=4000,"Keep the prompt below 4,000 characters.")
    if provider=="local":
        text=local_notes(rows,kind,m["title"],m.get("duration") or rows[-1]["end"])
        model=""
    else:
        model=NAMES[provider]
        check(model==body.get("model"),"The selected model changed. Refresh before confirming.",409)
        check(body.get("version")==version_of(rows),"The transcript has changed. Reopen it and review the changes.",409)
        text=cloud_notes(provider,KEYS[provider],model,kind,prompt,transcript_text(rows),body.get("approved") is True)
    note=dict(id=uuid.uuid4().hex,time=time.time(),kind=kind,provider=provider,model=model,text=text,version=version_of(rows))
    save(folder(mid)/("note-"+note["id"]+".json"),note)
    return note

def find_note(mid,nid):
    check(re.fullmatch("[0-9a-f]{32}",nid),"Unknown note.",404)
    path=folder(mid)/("note-"+nid+".json")
    check(path.is_file() and not path.is_symlink(),"Note unavailable.",404)
    return path,read(path)

@app.post("/api/edit/{mid}/{nid}")
def edit_note(mid:str,nid:str,body:dict):
    path,note=find_note(mid,nid)
    text=body.get("text")
    check(isinstance(text,str) and 0<len(text.strip())<=150000,"Enter a note up to 150,000 characters.")
    note.update(text=text.strip(),edited=time.time())
    save(path,note)
    return note

@app.get("/api/export/{mid}/{item}/{fmt}")
def export(mid:str,item:str,fmt:str):
    from urllib.parse import quote
    m=status(mid)
    check(fmt in ("txt","docx"),"Unsupported format.")
    if item in ("transcript","original"):
        text,label=transcript_text(rows_for(mid,raw=item=="original")),("Original transcript" if item=="original" else "Transcript")
    else:
        _,note=find_note(mid,item)
        text,label=note["text"],TITLES[note["kind"]]
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]',"_",m["title"])[:95]+" - "+label+"."+fmt
    headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(name,safe="")}
    if fmt=="txt":
        return Response(text+"\n",media_type="text/plain",headers=headers)
    return Response(word_file(m["title"],label,text),media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",headers=headers)

if __name__=="__main__":
    import uvicorn
    import socket
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1",PORT))
        except OSError:
            raise SystemExit(f"Port {PORT} is busy. Close the previous app or change MEETINGLENS_PORT.")
    url=f"http://127.0.0.1:{PORT}"
    print("MeetingLens is available at "+url+"   (Ctrl+C to stop)",flush=True)
    if os.getenv("MEETINGLENS_NO_BROWSER")!="1":
        Timer(1.2,webbrowser.open,args=(url,)).start()
    uvicorn.run(app,host="127.0.0.1",port=PORT,access_log=False,log_level="warning")
