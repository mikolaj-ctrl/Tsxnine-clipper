
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlparse

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from faster_whisper import WhisperModel
import imageio_ffmpeg

app = FastAPI(title="TSXNINE CLIPPER")

DATA = Path("data")
OUTPUT = DATA / "clips"
DATA.mkdir(exist_ok=True)
OUTPUT.mkdir(exist_ok=True)

JOBS = {}
MODEL = None
MODEL_LOCK = threading.Lock()

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

KEYWORDS = [
    "kurwa", "niesamowite", "niemożliwe", "co jest",
    "ale akcja", "nie wierzę", "masakra", "wygrał",
    "przegrał", "oszukał", "najlepszy", "najgorszy",
    "donk", "cs2", "counter strike", "szok",
    "xddd", "hahaha", "śmiech", "uwaga"
]


def get_model():
    global MODEL
    with MODEL_LOCK:
        if MODEL is None:
            MODEL = WhisperModel(
                "base",
                device="cpu",
                compute_type="int8"
            )
    return MODEL


def get_duration(path):
    result = subprocess.run(
        [FFMPEG, "-i", str(path)],
        capture_output=True,
        text=True
    )
    match = re.search(
        r"Duration: (\d+):(\d+):(\d+)\.(\d+)",
        result.stderr
    )
    if not match:
        raise RuntimeError("Nie udało się odczytać długości filmu.")

    h, m, s, fraction = match.groups()
    return int(h) * 3600 + int(m) * 60 + int(s) + int(fraction) / 100


def score_segment(text):
    lower = text.lower()
    score = 0

    for word in KEYWORDS:
        if word in lower:
            score += 3

    score += min(text.count("!"), 4)
    score += min(text.count("?"), 3)

    words = len(text.split())
    if words >= 8:
        score += 2
    if words >= 15:
        score += 2

    return score


def write_srt(segments, start, end, path):
    lines = []
    index = 1

    def timestamp(seconds):
        seconds = max(0, seconds)
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds - int(seconds)) * 1000)
        return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"

    for segment in segments:
        a = max(segment.start, start)
        b = min(segment.end, end)

        if b <= a:
            continue

        lines.extend([
            str(index),
            f"{timestamp(a-start)} --> {timestamp(b-start)}",
            segment.text.strip(),
            ""
        ])
        index += 1

    path.write_text("\n".join(lines), encoding="utf-8")


def process_job(job_id, source):
    try:
        JOBS[job_id]["status"] = "analyzing"
        JOBS[job_id]["message"] = "Rozpoznawanie polskiej mowy..."

        model = get_model()
        segments, info = model.transcribe(
            str(source),
            language="pl",
            vad_filter=True,
            beam_size=3
        )

        segments = list(segments)

        if not segments:
            raise RuntimeError("Nie wykryto mowy w nagraniu.")

        duration = get_duration(source)

        candidates = []

        for segment in segments:
            text = segment.text.strip()
            score = score_segment(text)

            if score < 2:
                continue

            middle = (segment.start + segment.end) / 2
            start = max(0, middle - 12)
            end = min(duration, start + 35)
            start = max(0, end - 35)

            if end - start >= 10:
                candidates.append({
                    "start": start,
                    "end": end,
                    "score": score,
                    "text": text
                })

        candidates.sort(key=lambda x: x["score"], reverse=True)

        selected = []

        for candidate in candidates:
            overlaps = any(
                candidate["start"] < item["end"] + 8
                and candidate["end"] > item["start"] - 8
                for item in selected
            )

            if not overlaps:
                selected.append(candidate)

            if len(selected) >= 5:
                break

        if not selected:
            selected = [{
                "start": max(0, s.start - 10),
                "end": min(duration, s.start + 25),
                "score": 1,
                "text": s.text.strip()
            } for s in segments[:3]]

        folder = OUTPUT / job_id
        folder.mkdir(exist_ok=True)

        clips = []

        JOBS[job_id]["status"] = "rendering"
        JOBS[job_id]["message"] = "Tworzenie pionowych klipów..."

        for number, item in enumerate(selected, 1):
            start = item["start"]
            end = item["end"]
            clip_name = f"clip_{number}.mp4"
            clip_path = folder / clip_name
            srt_path = folder / f"clip_{number}.srt"

            write_srt(segments, start, end, srt_path)

            command = [
                FFMPEG,
                "-y",
                "-ss", str(start),
                "-i", str(source),
                "-t", str(end - start),
                "-vf",
                "scale=720:1280:force_original_aspect_ratio=increase,"
                "crop=720:1280,setsar=1",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "24",
                "-c:a", "aac",
                "-b:a", "128k",
                "-movflags", "+faststart",
                str(clip_path)
            ]

            result = subprocess.run(
                command,
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                raise RuntimeError(
                    "Błąd renderowania: " + result.stderr[-1000:]
                )

            clips.append({
                "name": clip_name,
                "video": f"/files/{job_id}/{clip_name}",
                "subtitles": f"/files/{job_id}/clip_{number}.srt",
                "score": item["score"],
                "description": item["text"][:150]
            })

        JOBS[job_id]["clips"] = clips
        JOBS[job_id]["status"] = "completed"
        JOBS[job_id]["message"] = f"Gotowe! Utworzono {len(clips)} klipów."

    except Exception as error:
        JOBS[job_id]["status"] = "failed"
        JOBS[job_id]["message"] = str(error)


PAGE = r"""<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TSXNINE CLIPPER</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#080b12;color:white;font:16px system-ui;padding:18px}
main{max-width:720px;margin:35px auto;background:#121927;border:1px solid #29364a;border-radius:22px;padding:24px}
h1{font-size:32px;margin:8px 0}
p{color:#aab5c7;line-height:1.5}
label{display:block;margin:20px 0 8px}
input{width:100%;padding:14px;background:#080e18;color:white;border:1px solid #46536b;border-radius:10px}
button{width:100%;padding:15px;margin-top:16px;background:#8b5cf6;color:white;border:0;border-radius:10px;font-weight:bold;font-size:16px}
button:disabled{opacity:.5}
#status{margin-top:20px;padding:15px;background:#080e18;border-radius:12px;overflow-wrap:anywhere}
.clip{margin-top:20px;padding:14px;background:#080e18;border-radius:12px}
.clip video{width:100%;max-height:550px;background:black}
a{color:#c4b5fd}
small{color:#aab5c7}
</style>
</head>
<body>
<main>
<div>🎬 AUTOMATIC VOD EDITOR</div>
<h1>TSXNINE CLIPPER</h1>
<p>Dodaj nagranie, a aplikacja wyszuka ciekawe fragmenty, rozpozna polską mowę i przygotuje pionowe klipy.</p>

<form id="form">
<label>Plik nagrania</label>
<input id="video" type="file" accept="video/*" required>
<button id="go">ANALIZUJ I TWÓRZ KLIPY</button>
</form>

<div id="status">Oczekiwanie na nagranie...</div>
<div id="results"></div>
<p><small>Wybór momentów opiera się na transkrypcji, słowach kluczowych i interpunkcji. Napisy są dostępne jako pliki SRT. Link Kick sam nie pobiera nagrania.</small></p>
</main>

<script>
const form=document.querySelector('#form');
const statusBox=document.querySelector('#status');
const results=document.querySelector('#results');
const button=document.querySelector('#go');

form.addEventListener('submit',async e=>{
e.preventDefault();
const file=document.querySelector('#video').files[0];
if(!file)return;

button.disabled=true;
statusBox.textContent='Wysyłanie nagrania...';
results.innerHTML='';

try{
const fd=new FormData();
fd.append('video',file);

const response=await fetch('/api/jobs',{method:'POST',body:fd});
const data=await response.json();
if(!response.ok)throw Error(data.detail||'Błąd przesyłania');

statusBox.textContent='Zadanie: '+data.id;
const id=data.id;

async function check(){
const r=await fetch('/api/jobs/'+id);
const job=await r.json();
statusBox.textContent=job.message||job.status;

if(job.status==='completed'){
button.disabled=false;
results.innerHTML='';
job.clips.forEach((clip,i)=>{
const div=document.createElement('div');
div.className='clip';
const heading=document.createElement('h3');
heading.textContent='Klip '+(i+1);
const video=document.createElement('video');
video.controls=true;
video.playsInline=true;
video.src=clip.video;
const desc=document.createElement('p');
desc.textContent=clip.description;
const link=document.createElement('a');
link.href=clip.video;
link.download=clip.name;
link.textContent='Pobierz MP4';
const srt=document.createElement('a');
srt.href=clip.subtitles;
srt.download='napisy.srt';
srt.textContent='Pobierz napisy SRT';
div.append(heading,video,desc,link,document.createElement('br'),srt);
results.appendChild(div);
});
return;
}

if(job.status==='failed'){
button.disabled=false;
return;
}

setTimeout(check,5000);
}
check();

}catch(error){
statusBox.textContent='Błąd: '+error.message;
button.disabled=false;
}
});
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE


@app.post("/api/jobs")
async def create_job(
    background_tasks: BackgroundTasks,
    video: UploadFile = File(...)
):
    if not video.filename:
        raise HTTPException(400, "Wybierz plik wideo.")

    suffix = Path(video.filename).suffix.lower()
    if suffix not in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
        raise HTTPException(400, "Nieobsługiwany format filmu.")

    job_id = str(uuid4())
    source = DATA / f"{job_id}{suffix}"

    with source.open("wb") as out:
        shutil.copyfileobj(video.file, out)

    JOBS[job_id] = {
        "id": job_id,
        "status": "queued",
        "message": "Nagranie przyjęte. Oczekiwanie na analizę.",
        "clips": []
    }

    background_tasks.add_task(process_job, job_id, source)

    return {"id": job_id, "status": "queued"}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Nie znaleziono zadania.")
    return JOBS[job_id]


app.mount("/files", StaticFiles(directory=str(OUTPUT)), name="files")


