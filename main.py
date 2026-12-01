"""Umang Sattawan Hi-Res Music Server — Native PC+Mobile UI + Instant Preview + Low-RAM Engine."""

import gc
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory, Response

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = Path(tempfile.gettempdir()) / "umang_music_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
PYTHON_BIN = sys.executable

app = Flask(__name__)
JOBS: dict[str, dict] = {}
DOWNLOAD_LOCK = threading.Semaphore(1)  # 1 job at a time to protect 250-512MB RAM

SUPPORTED_DOMAINS = (
    "spotify.com",
    "spotify:",
    "music.amazon.",
    "amazon.",
    "music.apple.com",
    "tidal.com",
    "qobuz.com",
    "deezer.com",
    "deezer.page.link",
    "music.youtube.com",
)

FORMATS = [
    {"id": "lossless-24", "label": "FLAC 24-bit (Hi-Res)"},
    {"id": "lossless-16", "label": "FLAC 16-bit (CD)"},
    {"id": "alac-24", "label": "ALAC 24-bit"},
    {"id": "alac-16", "label": "ALAC 16-bit"},
    {"id": "source", "label": "Best Source"},
    {"id": "aac", "label": "AAC"},
    {"id": "mp3", "label": "MP3 320k"},
]

PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)%")
ETA_RE = re.compile(r"ETA\s+([0-9:]+)")

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
  <title>Umang Sattawan — Hi-Res Music Studio</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #05070d;
      --shell: rgba(13, 17, 29, 0.82);
      --panel: rgba(255, 255, 255, 0.03);
      --field: rgba(6, 9, 17, 0.78);
      --border: rgba(255, 255, 255, 0.08);
      --border-hi: rgba(99, 102, 241, 0.55);
      --text: #f8fafc;
      --muted: #94a3b8;
      --dim: #64748b;
      --indigo: #6366f1;
      --cyan: #06b6d4;
      --green: #10b981;
      --orange: #f59e0b;
      --red: #f87171;
    }

    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }

    html, body {
      position: fixed;
      inset: 0;
      width: 100vw;
      height: 100dvh;
      margin: 0;
      padding: 0;
      overflow: hidden;
      overscroll-behavior: none;
      background: var(--bg);
      color: var(--text);
      font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, system-ui, sans-serif;
      user-select: none;
    }

    .bg-mesh {
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 0;
      background:
        radial-gradient(650px circle at 12% 14%, rgba(99, 102, 241, 0.18), transparent 55%),
        radial-gradient(550px circle at 88% 85%, rgba(6, 182, 212, 0.16), transparent 55%),
        radial-gradient(420px circle at 52% 48%, rgba(16, 185, 129, 0.07), transparent 60%);
    }

    .bg-grid {
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 0;
      background-image:
        linear-gradient(rgba(255,255,255,0.024) 1px, transparent 1px),
        linear-gradient(90deg, rgba(255,255,255,0.024) 1px, transparent 1px);
      background-size: 38px 38px;
      mask-image: radial-gradient(circle at center, black 42%, transparent 92%);
    }

    .viewport {
      position: relative;
      z-index: 1;
      width: 100%;
      height: 100%;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 16px;
    }

    .app-shell {
      width: 100%;
      max-width: 980px;
      height: min(640px, calc(100dvh - 32px));
      display: grid;
      grid-template-columns: 1.05fr 0.95fr;
      gap: 18px;
      background: var(--shell);
      backdrop-filter: blur(26px);
      -webkit-backdrop-filter: blur(26px);
      border: 1px solid var(--border);
      border-radius: 24px;
      padding: 22px;
      box-shadow: 0 28px 70px -15px rgba(0, 0, 0, 0.8), inset 0 1px 0 rgba(255, 255, 255, 0.08);
      animation: shellIn 0.45s cubic-bezier(0.16, 1, 0.3, 1);
      overflow: hidden;
    }

    @keyframes shellIn {
      from { opacity: 0; transform: translateY(12px) scale(0.985); }
      to { opacity: 1; transform: translateY(0) scale(1); }
    }

    .col-left, .col-right {
      display: flex;
      flex-direction: column;
      gap: 14px;
      min-height: 0;
      overflow: hidden;
    }

    .col-right {
      background: rgba(5, 8, 15, 0.52);
      border: 1px solid rgba(255, 255, 255, 0.06);
      border-radius: 18px;
      padding: 16px;
    }

    .header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-shrink: 0;
    }

    .brand { display: flex; align-items: center; gap: 12px; }

    .logo {
      width: 44px;
      height: 44px;
      border-radius: 13px;
      background: linear-gradient(135deg, rgba(99, 102, 241, 0.25), rgba(6, 182, 212, 0.25));
      border: 1px solid rgba(129, 140, 248, 0.35);
      display: grid;
      place-items: center;
      box-shadow: 0 8px 20px rgba(99, 102, 241, 0.22);
      flex-shrink: 0;
    }

    .brand h1 {
      margin: 0;
      font-size: 1.18rem;
      font-weight: 800;
      letter-spacing: -0.025em;
      background: linear-gradient(95deg, #fff 15%, #a5b4fc 58%, #67e8f9 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }

    .brand p { margin: 2px 0 0; font-size: 0.74rem; color: var(--muted); font-weight: 500; }

    .live-badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 10px;
      border-radius: 999px;
      background: rgba(16, 185, 129, 0.1);
      border: 1px solid rgba(16, 185, 129, 0.28);
      font-size: 0.68rem;
      font-weight: 700;
      color: #34d399;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      white-space: nowrap;
    }

    .dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--green);
      box-shadow: 0 0 8px var(--green);
      transition: background 0.3s;
    }

    .health-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 9px 12px;
      border-radius: 12px;
      background: var(--panel);
      border: 1px solid var(--border);
      font-size: 0.72rem;
      font-family: 'JetBrains Mono', monospace;
      color: var(--muted);
      flex-shrink: 0;
    }

    .health-left {
      display: flex;
      align-items: center;
      gap: 7px;
      font-family: 'Plus Jakarta Sans', sans-serif;
      font-weight: 600;
      color: #e2e8f0;
    }

    .field-group { display: flex; flex-direction: column; gap: 6px; flex-shrink: 0; }
    .field-label { font-size: 0.74rem; font-weight: 600; color: var(--muted); display: flex; justify-content: space-between; padding: 0 2px; }
    .input-box, .select-box { position: relative; display: flex; align-items: center; }
    .in-icon { position: absolute; left: 13px; color: var(--dim); display: flex; pointer-events: none; }

    input[type="url"] {
      width: 100%;
      padding: 13px 74px 13px 40px;
      border-radius: 13px;
      border: 1px solid var(--border);
      background: var(--field);
      color: var(--text);
      font-family: inherit;
      font-size: 0.88rem;
      outline: none;
      transition: border-color 0.2s, box-shadow 0.2s;
      user-select: text;
    }

    input[type="url"]::placeholder { color: var(--dim); }
    input[type="url"]:focus { border-color: var(--border-hi); box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.16); }

    .paste-btn {
      position: absolute;
      right: 7px;
      padding: 6px 10px;
      border-radius: 9px;
      border: 1px solid rgba(255,255,255,0.09);
      background: rgba(255,255,255,0.06);
      color: var(--muted);
      font-family: inherit;
      font-size: 0.72rem;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 4px;
      transition: all 0.15s;
    }

    .paste-btn:hover { background: rgba(255,255,255,0.13); color: #fff; }

    select {
      width: 100%;
      appearance: none;
      padding: 13px 36px 13px 40px;
      border-radius: 13px;
      border: 1px solid var(--border);
      background: var(--field);
      color: var(--text);
      font-family: inherit;
      font-size: 0.86rem;
      font-weight: 600;
      outline: none;
      cursor: pointer;
    }

    select:focus { border-color: var(--border-hi); }
    .sel-arrow { position: absolute; right: 13px; color: var(--dim); pointer-events: none; display: flex; }

    .primary-btn {
      width: 100%;
      padding: 14px 16px;
      border-radius: 13px;
      border: none;
      background: linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);
      color: #fff;
      font-family: inherit;
      font-size: 0.92rem;
      font-weight: 700;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      box-shadow: 0 10px 26px -8px rgba(79, 70, 229, 0.65);
      transition: transform 0.15s, box-shadow 0.2s, opacity 0.2s;
      flex-shrink: 0;
    }

    .primary-btn:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 14px 30px -8px rgba(6, 182, 212, 0.55); }
    .primary-btn:active:not(:disabled) { transform: scale(0.985); }
    .primary-btn:disabled { opacity: 0.6; cursor: wait; }

    .spinner {
      width: 16px;
      height: 16px;
      border: 2px solid rgba(255,255,255,0.3);
      border-top-color: #fff;
      border-radius: 50%;
      animation: spin 0.7s linear infinite;
      display: none;
    }

    .primary-btn.loading .spinner { display: inline-block; }
    .primary-btn.loading .btn-icon { display: none; }
    @keyframes spin { to { transform: rotate(360deg); } }

    .platforms { display: flex; flex-wrap: wrap; gap: 6px; flex-shrink: 0; }
    .plat {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 4px 8px;
      border-radius: 8px;
      background: rgba(255,255,255,0.03);
      border: 1px solid rgba(255,255,255,0.06);
      font-size: 0.68rem;
      font-weight: 600;
      color: var(--muted);
    }

    .benefits {
      margin-top: auto;
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
      padding-top: 10px;
      border-top: 1px solid rgba(255,255,255,0.06);
      flex-shrink: 0;
    }

    .b-card {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 8px;
      border-radius: 11px;
      background: rgba(255,255,255,0.025);
      border: 1px solid rgba(255,255,255,0.05);
    }

    .b-ico { width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; flex-shrink: 0; }
    .b-free { background: rgba(16, 185, 129, 0.14); color: #34d399; }
    .b-hi { background: rgba(99, 102, 241, 0.16); color: #818cf8; }
    .b-sec { background: rgba(6, 182, 212, 0.14); color: #22d3ee; }
    .b-card strong { display: block; font-size: 0.71rem; color: #f1f5f9; }
    .b-card span { display: block; font-size: 0.62rem; color: var(--dim); }

    .track-card {
      position: relative;
      display: flex;
      align-items: center;
      gap: 14px;
      padding: 13px;
      border-radius: 15px;
      background: rgba(255,255,255,0.03);
      border: 1px solid rgba(255,255,255,0.07);
      min-height: 92px;
      flex-shrink: 0;
      overflow: hidden;
      transition: border-color 0.25s;
    }

    .track-card.loaded {
      border-color: rgba(99, 102, 241, 0.35);
      background: linear-gradient(135deg, rgba(99, 102, 241, 0.08), rgba(6, 182, 212, 0.05));
    }

    .poster-wrap {
      width: 66px;
      height: 66px;
      border-radius: 12px;
      overflow: hidden;
      background: rgba(255,255,255,0.05);
      border: 1px solid rgba(255,255,255,0.08);
      display: grid;
      place-items: center;
      flex-shrink: 0;
    }

    .poster-wrap img { width: 100%; height: 100%; object-fit: cover; display: block; animation: fadeIn 0.35s ease; }
    @keyframes fadeIn { from { opacity: 0; transform: scale(1.04); } to { opacity: 1; transform: scale(1); } }

    .track-info { min-width: 0; flex: 1; display: flex; flex-direction: column; gap: 4px; }
    .track-badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      width: fit-content;
      padding: 2px 8px;
      border-radius: 999px;
      background: rgba(99, 102, 241, 0.16);
      color: #a5b4fc;
      font-size: 0.65rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }

    .track-title { font-size: 0.92rem; font-weight: 700; color: #fff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .track-artist { font-size: 0.76rem; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    .skel-wrap { display: none; align-items: center; gap: 14px; width: 100%; }
    .track-card.skeleton .skel-wrap { display: flex; }
    .track-card.skeleton .real-wrap { display: none; }
    .real-wrap { display: flex; align-items: center; gap: 14px; width: 100%; min-width: 0; }

    .skel-box, .skel-line {
      background: linear-gradient(90deg, rgba(255,255,255,0.05) 25%, rgba(255,255,255,0.13) 50%, rgba(255,255,255,0.05) 75%);
      background-size: 220% 100%;
      animation: skelShimmer 1.3s infinite linear;
      border-radius: 8px;
    }

    .skel-box { width: 66px; height: 66px; border-radius: 12px; flex-shrink: 0; }
    .skel-lines { flex: 1; display: flex; flex-direction: column; gap: 8px; }
    .skel-line.sm { height: 12px; width: 38%; }
    .skel-line.lg { height: 16px; width: 82%; }
    .skel-line.md { height: 12px; width: 58%; }
    @keyframes skelShimmer { 0% { background-position: 200% 0; } 100% { background-position: -200% 0; } }

    .progress-hud {
      display: flex;
      flex-direction: column;
      gap: 7px;
      padding: 11px 13px;
      border-radius: 13px;
      background: rgba(255,255,255,0.025);
      border: 1px solid rgba(255,255,255,0.07);
      flex-shrink: 0;
    }

    .p-top { display: flex; align-items: center; justify-content: space-between; font-size: 0.75rem; font-weight: 600; }
    .p-stats { display: flex; gap: 10px; font-family: 'JetBrains Mono', monospace; font-size: 0.73rem; }
    .p-eta { color: #38bdf8; }
    .p-pct { color: #34d399; font-weight: 700; }
    .p-track { width: 100%; height: 7px; border-radius: 999px; background: rgba(255,255,255,0.07); overflow: hidden; }
    .p-fill {
      width: 0%;
      height: 100%;
      border-radius: 999px;
      background: linear-gradient(90deg, #6366f1, #06b6d4, #10b981);
      background-size: 200% 100%;
      animation: barFlow 1.8s linear infinite;
      transition: width 0.35s cubic-bezier(0.22, 1, 0.36, 1);
    }
    @keyframes barFlow { 0% { background-position: 100% 0; } 100% { background-position: -100% 0; } }

    #files { display: none; flex-direction: column; gap: 8px; max-height: 125px; overflow-y: auto; flex-shrink: 0; }
    #files.has-files { display: flex; }

    .file-card {
      padding: 10px 12px;
      border-radius: 12px;
      background: linear-gradient(90deg, rgba(16, 185, 129, 0.12), rgba(6, 182, 212, 0.06));
      border: 1px solid rgba(16, 185, 129, 0.38);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      animation: fadeIn 0.3s ease;
    }

    .file-meta { min-width: 0; }
    .file-meta strong { display: block; font-size: 0.8rem; color: #fff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .file-meta small { display: block; font-size: 0.69rem; color: var(--muted); font-family: 'JetBrains Mono', monospace; }

    .dl-btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 7px 12px;
      border-radius: 9px;
      background: var(--green);
      color: #032214;
      text-decoration: none;
      font-size: 0.76rem;
      font-weight: 800;
      white-space: nowrap;
      transition: transform 0.15s, background 0.15s;
    }
    .dl-btn:hover { background: #34d399; transform: translateY(-1px); }

    .terminal {
      flex: 1;
      min-height: 110px;
      display: flex;
      flex-direction: column;
      border-radius: 13px;
      background: #03050a;
      border: 1px solid rgba(255,255,255,0.07);
      overflow: hidden;
    }

    .term-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 7px 12px;
      background: rgba(255,255,255,0.03);
      border-bottom: 1px solid rgba(255,255,255,0.05);
      flex-shrink: 0;
    }

    .t-dots { display: flex; gap: 6px; }
    .t-dots span { width: 8px; height: 8px; border-radius: 50%; }
    .t-r { background: #ef4444; }
    .t-y { background: #f59e0b; }
    .t-g { background: #10b981; }
    .t-lbl { font-family: 'JetBrains Mono', monospace; font-size: 0.66rem; color: var(--dim); }

    #logs {
      flex: 1;
      margin: 0;
      padding: 10px 12px;
      overflow-y: auto;
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.71rem;
      line-height: 1.55;
      color: var(--muted);
      user-select: text;
    }

    .l-line { display: block; word-break: break-word; }
    .l-ok { color: #34d399; }
    .l-err { color: #f87171; }
    .l-info { color: #38bdf8; }
    .l-dl { color: #c084fc; }
    .l-warn { color: #fbbf24; }
    .l-dim { color: #64748b; }

    #logs::-webkit-scrollbar, #files::-webkit-scrollbar, .app-shell::-webkit-scrollbar { width: 5px; }
    #logs::-webkit-scrollbar-thumb, #files::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.14); border-radius: 99px; }

    @media (max-width: 860px) {
      .viewport { padding: 10px; }
      .app-shell {
        max-width: 480px;
        height: calc(100dvh - 20px);
        grid-template-columns: 1fr;
        grid-template-rows: auto 1fr;
        gap: 11px;
        padding: 14px;
        border-radius: 20px;
      }
      .col-left { gap: 10px; }
      .col-right { padding: 11px; gap: 10px; border-radius: 15px; }
      .platforms, .benefits { display: none; }
      .track-card { min-height: 76px; padding: 10px; gap: 11px; }
      .poster-wrap, .skel-box { width: 54px; height: 54px; border-radius: 10px; }
      .brand h1 { font-size: 1.05rem; }
      input[type="url"], select { padding-top: 11px; padding-bottom: 11px; font-size: 0.84rem; }
      .primary-btn { padding: 11px; font-size: 0.88rem; }
      .terminal { min-height: 75px; }
    }
  </style>
</head>
<body>
  <div class="bg-mesh"></div>
  <div class="bg-grid"></div>

  <main class="viewport">
    <section class="app-shell">
      <div class="col-left">
        <header class="header">
          <div class="brand">
            <div class="logo">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
                <defs>
                  <linearGradient id="g1" x1="0" y1="0" x2="24" y2="24" gradientUnits="userSpaceOnUse">
                    <stop stop-color="#818cf8"/><stop offset="1" stop-color="#22d3ee"/>
                  </linearGradient>
                </defs>
                <path d="M3 13V11M7 17V7M11 20V4M15 17V7M19 14V10M22 12V12" stroke="url(#g1)" stroke-width="2.3" stroke-linecap="round"/>
              </svg>
            </div>
            <div>
              <h1>Hi-Res Music Studio</h1>
              <p>Made by Umang Sattawan</p>
            </div>
          </div>
          <div class="live-badge">
            <span class="dot" id="hDot"></span>
            <span id="hStatus">Online</span>
          </div>
        </header>

        <div class="health-bar">
          <div class="health-left">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#818cf8" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/>
              <path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>
            </svg>
            <span>Low-RAM Engine</span>
          </div>
          <span id="hCpu">CPU --%</span>
          <span id="hRam">RAM --/-- MB</span>
        </div>

        <div class="field-group">
          <div class="field-label">
            <span>Music Link</span>
            <span style="color: var(--dim);">Auto-Preview Enabled</span>
          </div>
          <div class="input-box">
            <span class="in-icon">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
                <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
              </svg>
            </span>
            <input id="url" type="url" placeholder="Paste Spotify, Apple, Amazon, Tidal, YouTube..." autocomplete="off" />
            <button type="button" class="paste-btn" onclick="pasteLink()">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                <rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
              </svg>
              Paste
            </button>
          </div>
        </div>

        <div class="field-group">
          <div class="field-label"><span>Audio Quality</span></div>
          <div class="select-box">
            <span class="in-icon">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#818cf8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>
              </svg>
            </span>
            <select id="fmt">
              <option value="lossless-24">FLAC 24-bit (Hi-Res Lossless)</option>
              <option value="lossless-16" selected>FLAC 16-bit (CD Lossless)</option>
              <option value="alac-24">ALAC 24-bit (Apple Hi-Res)</option>
              <option value="alac-16">ALAC 16-bit (Apple Lossless)</option>
              <option value="source">Best Available Source</option>
              <option value="aac">AAC (High Quality)</option>
              <option value="mp3">MP3 (320 kbps)</option>
            </select>
            <span class="sel-arrow">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="6 9 12 15 18 9"/>
              </svg>
            </span>
          </div>
        </div>

        <button id="btn" class="primary-btn" onclick="startDownload()">
          <span class="spinner"></span>
          <span class="btn-icon">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>
            </svg>
          </span>
          <span id="btnText">Fetch Direct Link</span>
        </button>

        <div class="platforms">
          <span class="plat"><svg width="9" height="9" viewBox="0 0 24 24" fill="#1db954"><circle cx="12" cy="12" r="10"/></svg>Spotify</span>
          <span class="plat"><svg width="9" height="9" viewBox="0 0 24 24" fill="#fa243c"><circle cx="12" cy="12" r="10"/></svg>Apple</span>
          <span class="plat"><svg width="9" height="9" viewBox="0 0 24 24" fill="#00a8e1"><circle cx="12" cy="12" r="10"/></svg>Amazon</span>
          <span class="plat"><svg width="9" height="9" viewBox="0 0 24 24" fill="#38bdf8"><circle cx="12" cy="12" r="10"/></svg>Tidal</span>
          <span class="plat"><svg width="9" height="9" viewBox="0 0 24 24" fill="#a855f7"><circle cx="12" cy="12" r="10"/></svg>Deezer</span>
          <span class="plat"><svg width="9" height="9" viewBox="0 0 24 24" fill="#ef4444"><circle cx="12" cy="12" r="10"/></svg>YouTube</span>
        </div>

        <footer class="benefits">
          <div class="b-card">
            <div class="b-ico b-free">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>
            </div>
            <div><strong>100% Free</strong><span>Open for all</span></div>
          </div>
          <div class="b-card">
            <div class="b-ico b-hi">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>
            </div>
            <div><strong>24-Bit Hi-Res</strong><span>Lossless audio</span></div>
          </div>
          <div class="b-card">
            <div class="b-ico b-sec">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M9 12l2 2 4-4"/></svg>
            </div>
            <div><strong>Auto-Clean</strong><span>Zero storage</span></div>
          </div>
        </footer>
      </div>

      <div class="col-right">
        <div id="trackCard" class="track-card">
          <div class="skel-wrap">
            <div class="skel-box"></div>
            <div class="skel-lines">
              <div class="skel-line sm"></div>
              <div class="skel-line lg"></div>
              <div class="skel-line md"></div>
            </div>
          </div>

          <div class="real-wrap">
            <div class="poster-wrap" id="posterBox">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="3"/>
              </svg>
            </div>
            <div class="track-info">
              <span class="track-badge" id="trackBadge">Waiting for link</span>
              <div class="track-title" id="trackTitle">Paste any track or album link</div>
              <div class="track-artist" id="trackArtist">Poster &amp; track details load automatically</div>
            </div>
          </div>
        </div>

        <div class="progress-hud">
          <div class="p-top">
            <span id="pLabel">Idle — Ready</span>
            <div class="p-stats">
              <span class="p-eta" id="pEta">ETA --</span>
              <span class="p-pct" id="pPct">0%</span>
            </div>
          </div>
          <div class="p-track"><div id="pFill" class="p-fill"></div></div>
        </div>

        <div id="files"></div>

        <div class="terminal">
          <div class="term-bar">
            <div class="t-dots"><span class="t-r"></span><span class="t-y"></span><span class="t-g"></span></div>
            <span class="t-lbl">CONSOLE // LIVE LOGS</span>
          </div>
          <div id="logs"><span class="l-dim">System ready. Paste a link to preview poster &amp; download in lossless quality...</span></div>
        </div>
      </div>
    </section>
  </main>

  <script>
    let pollTimer = null;
    let previewDebounce = null;
    let lastPreviewUrl = '';

    function esc(s) {
      return String(s || '').replace(/[&<>"']/g, m => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
      }[m]));
    }

    function setTrackSkeleton() {
      const card = document.getElementById('trackCard');
      card.classList.remove('loaded');
      card.classList.add('skeleton');
    }

    function setTrackPreview({ title, artist, artwork_url, platform }) {
      const card = document.getElementById('trackCard');
      card.classList.remove('skeleton');
      if (title || artwork_url) card.classList.add('loaded');

      document.getElementById('trackBadge').textContent = platform || 'Track Detected';
      document.getElementById('trackTitle').textContent = title || 'Ready to fetch';
      document.getElementById('trackArtist').textContent = artist || 'Tap Fetch Direct Link to download';

      const posterBox = document.getElementById('posterBox');
      if (artwork_url) {
        posterBox.innerHTML = `<img src="${esc(artwork_url)}" alt="Cover Art" onerror="this.remove()" />`;
      } else {
        posterBox.innerHTML = `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#818cf8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`;
      }
    }

    async function fetchPreview(rawUrl) {
      const url = (rawUrl || '').trim();
      if (!url || !/^https?:\/\/|^spotify:/i.test(url)) return;
      if (url === lastPreviewUrl) return;
      lastPreviewUrl = url;
      setTrackSkeleton();

      try {
        const res = await fetch('/api/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url })
        });
        const data = await res.json();
        if (url !== document.getElementById('url').value.trim()) return;
        if (res.ok && data.ok) {
          setTrackPreview(data);
        } else {
          setTrackPreview({
            title: 'Link Ready',
            artist: 'Preview unavailable — click Fetch Direct Link',
            platform: data.platform || 'Music Link',
            artwork_url: ''
          });
        }
      } catch {
        setTrackPreview({
          title: 'Link Ready',
          artist: 'Click Fetch Direct Link to start',
          platform: 'Music Link',
          artwork_url: ''
        });
      }
    }

    const urlInput = document.getElementById('url');
    urlInput.addEventListener('input', () => {
      clearTimeout(previewDebounce);
      const val = urlInput.value.trim();
      if (!val) {
        lastPreviewUrl = '';
        document.getElementById('trackCard').classList.remove('skeleton', 'loaded');
        setTrackPreview({
          title: 'Paste any track or album link',
          artist: 'Poster & track details load automatically',
          platform: 'Waiting for link',
          artwork_url: ''
        });
        return;
      }
      if (/^https?:\/\/|^spotify:/i.test(val)) {
        setTrackSkeleton();
        previewDebounce = setTimeout(() => fetchPreview(val), 450);
      }
    });

    urlInput.addEventListener('paste', () => {
      setTimeout(() => fetchPreview(urlInput.value), 50);
    });

    async function pasteLink() {
      try {
        const txt = await navigator.clipboard.readText();
        if (txt) {
          urlInput.value = txt.trim();
          fetchPreview(txt.trim());
        }
      } catch {
        urlInput.focus();
      }
    }

    function renderLogs(raw) {
      const el = document.getElementById('logs');
      if (!raw) return;
      el.innerHTML = raw.split('\n').map(line => {
        const safe = esc(line);
        const low = line.toLowerCase();
        let c = 'l-line';
        if (low.includes('[complete]') || low.includes('done!') || low.includes('100%')) c += ' l-ok';
        else if (low.includes('[error]') || low.includes('[failed]') || low.startsWith('error:') || low.startsWith('failed:')) c += ' l-err';
        else if (low.includes('[loaded]') || low.includes('[fallback]') || low.startsWith('fetching')) c += ' l-info';
        else if (low.includes('[download]') || low.includes('eta')) c += ' l-dl';
        else if (low.includes('warning')) c += ' l-warn';
        return `<span class="${c}">${safe}</span>`;
      }).join('');
      el.scrollTop = el.scrollHeight;
    }

    function setProgress(pct, label, eta) {
      const p = Math.max(0, Math.min(100, Math.round(pct || 0)));
      document.getElementById('pFill').style.width = p + '%';
      document.getElementById('pPct').textContent = p + '%';
      document.getElementById('pLabel').textContent = label || 'Working...';
      document.getElementById('pEta').textContent = eta ? ('ETA ' + eta) : 'ETA --';
    }

    async function refreshHealth() {
      try {
        const r = await fetch('/api/health');
        const h = await r.json();
        document.getElementById('hCpu').textContent = `CPU ${h.cpu_percent}%`;
        document.getElementById('hRam').textContent = `RAM ${h.ram_used_mb}/${h.ram_total_mb} MB`;
        const dot = document.getElementById('hDot');
        const st = document.getElementById('hStatus');
        if (h.ram_percent >= 88) {
          dot.style.background = 'var(--red)'; st.textContent = 'High RAM';
        } else if (h.ram_percent >= 70) {
          dot.style.background = 'var(--orange)'; st.textContent = 'Busy';
        } else {
          dot.style.background = 'var(--green)'; st.textContent = 'Online';
        }
      } catch {}
    }
    refreshHealth();
    setInterval(refreshHealth, 4500);

    async function startDownload() {
      const url = urlInput.value.trim();
      const fmt = document.getElementById('fmt').value;
      const btn = document.getElementById('btn');
      const btnText = document.getElementById('btnText');
      const filesDiv = document.getElementById('files');

      if (!url) {
        renderLogs('Error: Please paste a music link first.');
        return;
      }

      if (url !== lastPreviewUrl) fetchPreview(url);

      btn.disabled = true;
      btn.classList.add('loading');
      btnText.textContent = 'Processing...';
      filesDiv.innerHTML = '';
      filesDiv.classList.remove('has-files');
      setProgress(5, 'Connecting to engine...', '~15s');
      renderLogs('Fetching lossless stream...');
      if (pollTimer) clearInterval(pollTimer);

      try {
        const res = await fetch('/api/download', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url, format: fmt })
        });
        const data = await res.json();
        if (!res.ok) {
          setProgress(0, 'Error', '--');
          renderLogs('Error: ' + (data.error || 'Failed to start'));
          btn.disabled = false;
          btn.classList.remove('loading');
          btnText.textContent = 'Fetch Direct Link';
          return;
        }

        const jobId = data.job_id;
        pollTimer = setInterval(async () => {
          try {
            const sres = await fetch('/api/status/' + jobId);
            const s = await sres.json();
            setProgress(s.progress, s.stage, s.eta);
            renderLogs(s.logs || '');

            if (s.title || s.artwork_url) {
              setTrackPreview({
                title: s.title || document.getElementById('trackTitle').textContent,
                artist: s.artist || document.getElementById('trackArtist').textContent,
                artwork_url: s.artwork_url || '',
                platform: s.quality_label || s.source || 'Hi-Res Track'
              });
            }

            if (s.status === 'done') {
              clearInterval(pollTimer);
              btn.disabled = false;
              btn.classList.remove('loading');
              btnText.textContent = 'Fetch Direct Link';
              setProgress(100, 'Ready to save', '00:00');
              filesDiv.innerHTML = '';
              s.files.forEach(f => {
                const div = document.createElement('div');
                div.className = 'file-card';
                div.innerHTML = `
                  <div class="file-meta">
                    <strong title="${esc(f.name)}">${esc(f.name)}</strong>
                    <small>${esc(s.quality_label || fmt)} • ${f.size_mb} MB</small>
                  </div>
                  <a class="dl-btn" href="${f.direct_url}" download>
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>
                    </svg>
                    Save
                  </a>`;
                filesDiv.appendChild(div);
              });
              filesDiv.classList.add('has-files');
            } else if (s.status === 'error') {
              clearInterval(pollTimer);
              btn.disabled = false;
              btn.classList.remove('loading');
              btnText.textContent = 'Fetch Direct Link';
              setProgress(s.progress || 0, 'Failed', '--');
              refreshHealth();
            }
          } catch {
            clearInterval(pollTimer);
            btn.disabled = false;
            btn.classList.remove('loading');
            btnText.textContent = 'Fetch Direct Link';
          }
        }, 1000);
      } catch (e) {
        setProgress(0, 'Error', '--');
        renderLogs('Error: Request failed — ' + e.message);
        btn.disabled = false;
        btn.classList.remove('loading');
        btnText.textContent = 'Fetch Direct Link';
      }
    }
  </script>
</body>
</html>
"""


def _detect_platform(url: str) -> str:
    low = url.lower()
    if "spotify" in low:
        return "Spotify"
    if "apple.com" in low:
        return "Apple Music"
    if "amazon." in low:
        return "Amazon Music"
    if "tidal.com" in low:
        return "Tidal"
    if "qobuz.com" in low:
        return "Qobuz"
    if "deezer." in low:
        return "Deezer"
    if "youtube.com" in low or "youtu.be" in low:
        return "YouTube"
    return "Music Link"


def _fetch_url_preview(url: str) -> dict:
    """Ultra-lightweight poster & title resolver using oEmbed + OpenGraph fallback (zero extra RAM)."""
    platform = _detect_platform(url)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    oembed_url = None
    low = url.lower()
    if "spotify.com" in low:
        oembed_url = "https://open.spotify.com/oembed?url=" + urllib.parse.quote(url, safe="")
    elif "youtube.com" in low or "youtu.be" in low:
        oembed_url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(url, safe="")
    elif "deezer.com" in low:
        oembed_url = "https://api.deezer.com/oembed?url=" + urllib.parse.quote(url, safe="")

    if oembed_url:
        try:
            req = urllib.request.Request(oembed_url, headers=headers)
            with urllib.request.urlopen(req, timeout=4.5) as r:
                data = json.loads(r.read(65536).decode("utf-8", errors="ignore"))
                return {
                    "ok": True,
                    "title": data.get("title", ""),
                    "artist": data.get("author_name", "") or f"{platform} Track",
                    "artwork_url": data.get("thumbnail_url", ""),
                    "platform": platform,
                }
        except Exception:
            pass

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            chunk = r.read(120000).decode("utf-8", errors="ignore")

        def _og(prop: str) -> str:
            m = re.search(
                rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]+content=["\']([^"\']+)["\']',
                chunk,
                re.I,
            )
            if not m:
                m = re.search(
                    rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{prop}["\']',
                    chunk,
                    re.I,
                )
            return html.unescape(m.group(1).strip()) if m else ""

        title = _og("og:title")
        if not title:
            tm = re.search(r"<title[^>]*>(.*?)</title>", chunk, re.I | re.S)
            title = html.unescape(tm.group(1).strip()) if tm else ""
        artwork = _og("og:image")
        desc = _og("og:description")
        if title or artwork:
            return {
                "ok": True,
                "title": title or f"{platform} Track",
                "artist": desc[:90] if desc else f"{platform} Audio",
                "artwork_url": artwork,
                "platform": platform,
            }
    except Exception:
        pass

    return {"ok": False, "platform": platform}


def _get_system_health() -> dict:
    """Read lightweight CPU & RAM stats from /proc without extra packages."""
    ram_total_mb, ram_used_mb, ram_pct = 0, 0, 0
    try:
        meminfo = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    meminfo[parts[0].rstrip(":")] = int(parts[1])
        total_kb = meminfo.get("MemTotal", 0)
        avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        if total_kb > 0:
            ram_total_mb = round(total_kb / 1024)
            ram_used_mb = round((total_kb - avail_kb) / 1024)
            ram_pct = round((ram_used_mb / ram_total_mb) * 100, 1)
    except Exception:
        pass

    cpu_pct = 0.0
    try:
        load1 = os.getloadavg()[0]
        cores = os.cpu_count() or 1
        cpu_pct = min(100.0, round((load1 / cores) * 100, 1))
    except Exception:
        pass

    return {
        "cpu_percent": cpu_pct,
        "ram_used_mb": ram_used_mb,
        "ram_total_mb": ram_total_mb,
        "ram_percent": ram_pct,
    }


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    return response


def _cleanup_old_cache(max_age_sec: int = 600):
    now = time.time()
    for p in CACHE_DIR.iterdir():
        if p.is_dir() and (now - p.stat().st_mtime) > max_age_sec:
            shutil.rmtree(p, ignore_errors=True)
    if len(JOBS) > 12:
        for old_id in list(JOBS.keys())[:-12]:
            JOBS.pop(old_id, None)


def _append_log(job: dict, line: str):
    job["logs"] = (job["logs"] + line + "\n")[-4000:]


def _update_eta(job: dict, pct: float):
    pct = max(0.0, min(99.0, float(pct)))
    job["progress"] = round(pct, 1)
    elapsed = max(0.5, time.time() - job.get("started_at", time.time()))
    if pct >= 5:
        rem = int((elapsed / pct) * (100.0 - pct))
        mins, secs = divmod(max(1, rem), 60)
        job["eta"] = f"{mins:02d}:{secs:02d}"


def _low_ram_env() -> dict:
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["MALLOC_ARENA_MAX"] = "2"
    env["OMP_NUM_THREADS"] = "1"
    return env


def _run_engine(job: dict, job_dir: Path, url: str, fmt: str):
    cfg_path = job_dir / "_config.json"
    cfg = {
        "download_path": str(job_dir),
        "output_format": fmt,
        "soulseek_enabled": False,
        "sources_enabled": [],
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    cmd = [PYTHON_BIN, "-m", "antra.json_cli", "--config", str(cfg_path), url]
    proc = subprocess.Popen(
        cmd,
        cwd=str(BASE_DIR),
        env=_low_ram_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    for raw_line in proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
            etype = ev.get("type")
            if etype == "log":
                msg = ev.get("message", "")
                if msg:
                    _append_log(job, msg)
                    if "[Resolver]" in msg:
                        job["stage"] = "Searching lossless sources..."
                        _update_eta(job, max(job["progress"], 35))
                    elif "[Downloading]" in msg:
                        job["stage"] = "Downloading audio..."
                        _update_eta(job, max(job["progress"], 65))
            elif etype == "playlist_loaded":
                job["title"] = ev.get("title", "")
                job["artist"] = ev.get("artists_string", "")
                job["artwork_url"] = ev.get("artwork_url", "")
                job["stage"] = f"Loaded: {job['title']}"
                _update_eta(job, 22)
                _append_log(job, f"[Loaded] {job['title']} — {job['artist']}")
            elif etype == "event":
                name = ev.get("name")
                pl = ev.get("payload") or {}
                if name == "track_completed":
                    job["quality_label"] = pl.get("quality_label", "")
                    job["source"] = pl.get("source", "")
                    td = pl.get("track_data") or {}
                    if td.get("artwork_url"):
                        job["artwork_url"] = td["artwork_url"]
                    job["stage"] = "Tagging & finalizing..."
                    _update_eta(job, 95)
                    _append_log(job, f"[Complete] {pl.get('track', '')} ({job['quality_label']})")
                elif name == "track_failed":
                    _append_log(job, f"[Failed] {pl.get('track', '')}: {pl.get('error', '')}")
            elif etype == "error":
                _append_log(job, f"[Error] {ev.get('message', '')}")
        except json.JSONDecodeError:
            _append_log(job, line)
    proc.wait()
    cfg_path.unlink(missing_ok=True)


def _run_ytdlp(job: dict, job_dir: Path, url: str, fmt: str):
    yt_fmt = "flac" if fmt in ("lossless-24", "lossless-16", "alac-24", "alac-16", "source") else fmt
    job["stage"] = f"Downloading ({yt_fmt.upper()})..."
    _update_eta(job, 15)
    _append_log(job, f"[Fallback] Downloading audio ({yt_fmt})...")
    proc = subprocess.Popen(
        [
            PYTHON_BIN, "-m", "yt_dlp", "--newline", "-x", "--audio-format", yt_fmt, "--audio-quality", "0",
            "--embed-thumbnail", "--add-metadata",
            "-o", str(job_dir / "%(title)s.%(ext)s"), url,
        ],
        cwd=str(BASE_DIR),
        env=_low_ram_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    for line in proc.stdout:
        clean = line.strip()
        if not clean:
            continue
        m = PCT_RE.search(clean)
        if m and "[download]" in clean:
            val = float(m.group(1))
            job["progress"] = min(90, max(15, int(15 + val * 0.75)))
            m_eta = ETA_RE.search(clean)
            if m_eta:
                job["eta"] = m_eta.group(1)
            else:
                _update_eta(job, job["progress"])
        elif "[ExtractAudio]" in clean or "[EmbedThumbnail]" in clean:
            job["stage"] = "Converting & embedding art..."
            job["progress"] = 95
            job["eta"] = "00:03"
        _append_log(job, clean)
    proc.wait()


def _worker(job_id: str, url: str, fmt: str, base_url: str):
    job = JOBS[job_id]
    job_dir = CACHE_DIR / job_id
    audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".opus", ".wav"}

    with DOWNLOAD_LOCK:
        _cleanup_old_cache()
        job_dir.mkdir(parents=True, exist_ok=True)
        try:
            use_engine = any(d in url.lower() for d in SUPPORTED_DOMAINS)
            if use_engine:
                job["stage"] = "Resolving link..."
                _update_eta(job, 10)
                _append_log(job, f"Fetching ({fmt})...")
                _run_engine(job, job_dir, url, fmt)

            files = [p for p in job_dir.rglob("*") if p.is_file() and p.suffix.lower() in audio_exts]

            if not files and not use_engine:
                _run_ytdlp(job, job_dir, url, fmt)
                files = [p for p in job_dir.rglob("*") if p.is_file() and p.suffix.lower() in audio_exts]

            if files:
                job["files"] = [
                    {
                        "name": f.name,
                        "size_mb": round(f.stat().st_size / (1024 * 1024), 2),
                        "direct_url": f"/files/{f.relative_to(CACHE_DIR).as_posix()}",
                        "full_url": f"{base_url.rstrip('/')}/files/{f.relative_to(CACHE_DIR).as_posix()}",
                    }
                    for f in files
                ]
                job["progress"] = 100
                job["eta"] = "00:00"
                job["stage"] = "Done"
                job["status"] = "done"
                _append_log(job, "Done! Ready to download.")
            else:
                h = _get_system_health()
                job["status"] = "error"
                job["stage"] = "Failed"
                job["eta"] = "--"
                _append_log(job, f"Failed: No audio produced. (RAM: {h['ram_used_mb']}/{h['ram_total_mb']} MB, CPU: {h['cpu_percent']}%)")
                shutil.rmtree(job_dir, ignore_errors=True)
        except Exception as e:
            h = _get_system_health()
            job["status"] = "error"
            job["stage"] = "Failed"
            job["eta"] = "--"
            _append_log(job, f"Error: {e} (RAM: {h['ram_used_mb']}/{h['ram_total_mb']} MB)")
            shutil.rmtree(job_dir, ignore_errors=True)
        finally:
            gc.collect()


@app.route("/")
def index():
    return Response(HTML_PAGE, mimetype="text/html")


@app.route("/api/preview", methods=["POST", "OPTIONS"])
def api_preview():
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"ok": False, "error": "Missing url"}), 400
    return jsonify(_fetch_url_preview(url))


@app.route("/api/health", methods=["GET", "OPTIONS"])
def api_health():
    health = _get_system_health()
    return jsonify({
        "status": "ok",
        "author": "Umang Sattawan",
        "formats": FORMATS,
        **health,
    })


@app.route("/api/download", methods=["POST", "OPTIONS"])
def api_download():
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    fmt = (data.get("format") or "lossless-16").strip()
    if not url:
        return jsonify({"error": "Missing url"}), 400

    job_id = uuid.uuid4().hex[:8]
    JOBS[job_id] = {
        "job_id": job_id,
        "status": "running",
        "progress": 5,
        "eta": "--",
        "stage": "Queued...",
        "title": "",
        "artist": "",
        "artwork_url": "",
        "quality_label": "",
        "source": "",
        "logs": "",
        "files": [],
        "started_at": time.time(),
    }
    base_url = request.host_url.rstrip("/")
    threading.Thread(target=_worker, args=(job_id, url, fmt, base_url), daemon=True).start()
    return jsonify({"job_id": job_id, "status_url": f"{base_url}/api/status/{job_id}"})


@app.route("/api/status/<job_id>", methods=["GET", "OPTIONS"])
def api_status(job_id):
    job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify({**job, "health": _get_system_health()})


@app.route("/files/<path:filename>")
def serve_file(filename):
    resp = send_from_directory(str(CACHE_DIR), filename, as_attachment=True)
    job_id = filename.split("/", 1)[0]
    job_dir = CACHE_DIR / job_id

    @resp.call_on_close
    def _cleanup():
        if job_dir.exists() and job_dir.is_dir():
            shutil.rmtree(job_dir, ignore_errors=True)
        JOBS.pop(job_id, None)
        gc.collect()

    return resp


if __name__ == "__main__":
    port = int(os.environ.get("PORT", os.environ.get("SERVER_PORT", "8080")))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
