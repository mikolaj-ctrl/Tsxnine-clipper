
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlparse
import shutil

app = FastAPI(title="TSXNINE CLIPPER")
DATA = Path("data")
DATA.mkdir(exist_ok=True)
JOBS = {}

PAGE = r"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TSXNINE CLIPPER</title><style>
*{box-sizing:border-box}body{margin:0;background:#080b12;color:#f4f5f8;font:16px system-ui;min-height:100vh;display:grid;place-items:center;padding:18px}
main{width:min(720px,100%);background:#121927;border:1px solid #29364a;border-radius:22px;padding:24px}
h1{font-size:clamp(27px,6vw,40px);margin:0 0 6px;letter-spacing:-1px}.muted{color:#aab5c7;line-height:1.5}
label{display:block;margin:18px 0 7px;color:#c5cede;font-size:14px}
input{width:100%;padding:14px;border:1px solid #3b4960;border-radius:11px;background:#0a101b;color:white;font-size:15px}
button{width:100%;padding:15px;border:0;border-radius:11px;background:#8b5cf6;color:white;font-weight:700;font-size:16px;margin-top:12px}
#status{display:none;margin-top:18px;background:#0a101b;border-radius:12px;padding:15px;line-height:1.5;overflow-wrap:anywhere}
small{color:#aab5c7}.tag{display:inline-block;background:#30234d;color:#d9ccff;padding:5px 9px;border-radius:20px;font-size:12px;margin-bottom:14px}
</style></head><body><main>
<span class="tag">VOD EDITOR · MOBILE</span><h1>TSXNINE CLIPPER</h1>
<p class="muted">Wklej link do VOD-a albo dodaj plik nagrania. Przygotowanie klipów 9:16.</p>
<form id="f">
<label>LINK DO VOD-A Z KICKA</label><input id="url" type="url" placeholder="https://kick.com/tsxnine/videos/...">
<label>ALBO WYBIERZ PLIK WIDEO</label><input id="video" type="file" accept="video/*">
<button id="go">Dodaj nagranie</button>
</form>
<div id="status" aria-live="polite"></div>
<p class="muted"><small>Uwaga: link VOD zapisuje zadanie, ale nie pobiera automatycznie filmu. Aby analizować nagranie, potrzebny jest plik wideo udostępniony przez twórcę lub inne autoryzowane źródło. Automatyczna analiza, napisy i renderowanie klipów wymagają jeszcze podłączenia silnika przetwarzania.</small></p>
</main><script>
const f=document.querySelector('#f'),s=document.querySelector('#status'),b=document.querySelector('#go');
f.addEventListener('submit',async e=>{e.preventDefault();b.disabled=true;b.textContent='Dodawanie…';s.style.display='block';s.textContent='Przygotowuję zadanie…';
try{let fd=new FormData();fd.append('vod_url',document.querySelector('#url').value);let file=document.querySelector('#video').files[0];if(file)fd.append('video',file);
let r=await fetch('/api/jobs',{method:'POST',body:fd});let d=await r.json();if(!r.ok)throw Error(d.detail||'Nie udało się dodać');s.textContent=d.message+' | ID: '+d.id;
}catch(x){s.textContent=x.message}finally{b.disabled=false;b.textContent='Dodaj nagranie'}});
</script></body></html>"""

@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE

@app.post("/api/jobs")
async def create_job(vod_url: str = Form(""), video: UploadFile | None = File(None)):
    if not vod_url.strip() and not video:
        raise HTTPException(400, "Wklej link do VOD-a albo wybierz plik wideo.")
    if vod_url.strip():
        p = urlparse(vod_url.strip())
        if p.scheme != "https" or (p.hostname or "").lower() not in {"kick.com", "www.kick.com"} or "/videos/" not in p.path:
            raise HTTPException(400, "Podaj prawidłowy link do VOD-a z Kicka.")
    job_id = str(uuid4())
    saved = None
    if video:
        suffix = Path(video.filename or "video.mp4").suffix[:10] or ".mp4"
        saved = DATA / f"{job_id}{suffix}"
        with saved.open("wb") as out:
            shutil.copyfileobj(video.file, out)
    JOBS[job_id] = {"id": job_id, "vod_url": vod_url.strip() or None,
                    "file": str(saved) if saved else None,
                    "status": "media_received" if saved else "waiting_for_media"}
    if saved:
        msg = "Plik został przyjęty. Silnik analizy i montażu nie jest jeszcze podłączony."
    else:
        msg = "Link zapisany. Aby analizować VOD, aplikacja potrzebuje autoryzowanego pliku wideo."
    return {"id": job_id, "status": JOBS[job_id]["status"], "message": msg}
