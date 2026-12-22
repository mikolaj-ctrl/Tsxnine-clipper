# TSXNINE CLIPPER (MVP)

A mobile-friendly VOD clipping workspace.

## What works in this MVP
- Paste and validate a Kick VOD URL.
- Upload a video file that you are authorized to edit.
- Queue a job and show its status.
- Store uploaded source files locally while the service is running.

## What is not implemented yet
- Automatic retrieval of video bytes from a Kick VOD URL.
- Speech transcription, AI moment ranking, subtitle generation, and MP4 rendering.
These require an authorized media source plus processing services. The public Kick API does not provide a general VOD-download endpoint.

## Run
Python 3.11+
```bash
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000

## Railway
Deploy this repo as a Python service. Start command:
`uvicorn app:app --host 0.0.0.0 --port $PORT`

Note: local file storage is temporary on many hosting plans. Persistent storage must be configured before using this for an archive.
