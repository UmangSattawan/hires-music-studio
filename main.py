"""Umang Sattawan Hi-Res Music Server — Clean Mobile-First UI + Instant Preview + Low-RAM Engine."""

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
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="theme-color" content="#0a0b0e" />
  <title>Hi-Res Music Studio — Umang Sattawan</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #0a0b0e;
      --card: #13151b;
      --surface: #1b1e27;
      --surface-hover: #232734;
      --border: rgba(255, 255, 255, 0.08);
      --border-strong: rgba(255, 255, 255, 0.16);
      --border-focus: rgba(255, 255, 255, 0.32);
      --text: #f4f4f5;
      --muted: #a1a1aa;
      --subtle: #71717a;
      --accent: #ffffff;
      --accent-text: #09090b;
      --green: #22c55e;
      --green-bg: rgba(34, 197, 94, 0.1);
      --green-border: rgba(34, 197, 94, 0.28);
      --amber: #f59e0b;
      --red: #f87171;
      --red-bg: rgba(248, 113, 113, 0.1);
      --red-border: rgba(248, 113, 113, 0.26);
      --radius-card: 22px;
      --radius-el: 14px;
    }

    * {
      box-sizing: border-box;
      -webkit-tap-highlight-color: transparent;
    }

    html {
      background: var(--bg);
      color-scheme: dark;
    }

    body {
      margin: 0;
      min-height: 100dvh;
      width: 100%;
      overflow-x: hidden;
      background:
        radial-gradient(600px 320px at 50% -60px, rgba(99, 102, 241, 0.14), transparent 70%),
        var(--bg);
      color: var(--text);
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      font-size: 15px;
      line-height: 1.45;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
      text-rendering: optimizeLegibility;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 24px 16px calc(28px + env(safe-area-inset-bottom));
    }

    .wrap {
      width: 100%;
      max-width: 460px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }

    /* Main Card */
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--radius-card);
      padding: 24px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.5);
      display: flex;
      flex-direction: column;
      gap: 18px;
    }

    /* Header */
    .header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
      min-width: 0;
    }

    .logo {
      width: 42px;
      height: 42px;
      border-radius: 12px;
      background: var(--surface);
      border: 1px solid var(--border-strong);
      display: grid;
      place-items: center;
      flex-shrink: 0;
      color: #fff;
    }

    .brand h1 {
      margin: 0;
      font-size: 1.125rem;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--text);
      line-height: 1.2;
    }

    .brand p {
      margin: 2px 0 0;
      font-size: 0.8125rem;
      color: var(--subtle);
      font-weight: 400;
    }

    .status-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 10px;
      border-radius: 999px;
      background: var(--surface);
      border: 1px solid var(--border);
      font-size: 0.75rem;
      font-weight: 500;
      color: var(--muted);
      white-space: nowrap;
      flex-shrink: 0;
    }

    .status-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--green);
      transition: background 0.25s ease;
    }

    /* Form Fields */
    .field {
      display: flex;
      flex-direction: column;
      gap: 7px;
    }

    .label {
      font-size: 0.8125rem;
      font-weight: 500;
      color: var(--muted);
      padding-left: 2px;
    }

    .control {
      position: relative;
      display: flex;
      align-items: center;
    }

    .control-icon {
      position: absolute;
      left: 14px;
      color: var(--subtle);
      display: flex;
      pointer-events: none;
    }

    input[type="url"] {
      width: 100%;
      height: 52px;
      padding: 0 80px 0 42px;
      border-radius: var(--radius-el);
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-family: inherit;
      font-size: 16px;
      font-weight: 400;
      outline: none;
      transition: border-color 0.2s, background 0.2s;
    }

    input[type="url"]::placeholder {
      color: var(--subtle);
    }

    input[type="url"]:focus {
      border-color: var(--border-focus);
      background: #1f232e;
    }

    input[type="url"]:disabled,
    select:disabled {
      opacity: 0.6;
      cursor: not-allowed;
    }

    .action-chip {
      position: absolute;
      right: 8px;
      height: 36px;
      padding: 0 12px;
      border-radius: 10px;
      border: 1px solid var(--border-strong);
      background: rgba(255, 255, 255, 0.06);
      color: var(--text);
      font-family: inherit;
      font-size: 0.8125rem;
      font-weight: 500;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 5px;
      transition: background 0.15s, transform 0.1s;
      user-select: none;
    }

    .action-chip:hover {
      background: rgba(255, 255, 255, 0.12);
    }

    .action-chip:active {
      transform: scale(0.96);
    }

    .action-chip.icon-only {
      width: 36px;
      padding: 0;
      color: var(--muted);
    }

    .hint {
      font-size: 0.78rem;
      color: var(--subtle);
      padding-left: 2px;
      min-height: 0;
    }

    .hint.warn {
      color: var(--amber);
    }

    select {
      width: 100%;
      height: 50px;
      appearance: none;
      -webkit-appearance: none;
      padding: 0 40px 0 42px;
      border-radius: var(--radius-el);
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-family: inherit;
      font-size: 16px;
      font-weight: 500;
      outline: none;
      cursor: pointer;
      transition: border-color 0.2s, background 0.2s;
    }

    select:focus {
      border-color: var(--border-focus);
      background: #1f232e;
    }

    .chevron {
      position: absolute;
      right: 14px;
      color: var(--subtle);
      pointer-events: none;
      display: flex;
    }

    /* Track Preview (only shown after pasting a link) */
    .track-card {
      display: flex;
      align-items: center;
      gap: 13px;
      padding: 12px;
      border-radius: var(--radius-el);
      background: var(--surface);
      border: 1px solid var(--border);
      animation: fadeSlide 0.22s ease;
    }

    @keyframes fadeSlide {
      from { opacity: 0; transform: translateY(4px); }
      to { opacity: 1; transform: translateY(0); }
    }

    .poster {
      width: 58px;
      height: 58px;
      border-radius: 10px;
      overflow: hidden;
      background: #252936;
      display: grid;
      place-items: center;
      flex-shrink: 0;
      color: var(--subtle);
    }

    .poster img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }

    .track-meta {
      min-width: 0;
      flex: 1;
      display: flex;
      flex-direction: column;
      gap: 2px;
    }

    .track-tag {
      font-size: 0.72rem;
      font-weight: 600;
      color: var(--muted);
      letter-spacing: 0.01em;
    }

    .track-title {
      font-size: 0.9375rem;
      font-weight: 600;
      color: var(--text);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .track-artist {
      font-size: 0.8125rem;
      color: var(--muted);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    /* Calm Skeleton Loader */
    .skel-wrap {
      display: none;
      align-items: center;
      gap: 13px;
      width: 100%;
    }

    .real-wrap {
      display: flex;
      align-items: center;
      gap: 13px;
      width: 100%;
      min-width: 0;
    }

    .track-card.skeleton .skel-wrap { display: flex; }
    .track-card.skeleton .real-wrap { display: none; }

    .skel {
      background: rgba(255, 255, 255, 0.07);
      border-radius: 8px;
      animation: pulse 1.3s ease-in-out infinite;
    }

    .skel-art { width: 58px; height: 58px; border-radius: 10px; flex-shrink: 0; }
    .skel-lines { flex: 1; display: flex; flex-direction: column; gap: 7px; }
    .skel-s { height: 10px; width: 32%; }
    .skel-l { height: 14px; width: 78%; }
    .skel-m { height: 11px; width: 52%; }

    @keyframes pulse {
      0%, 100% { opacity: 0.45; }
      50% { opacity: 0.95; }
    }

    /* Primary Button */
    .primary-btn {
      width: 100%;
      height: 52px;
      border-radius: var(--radius-el);
      border: none;
      background: var(--accent);
      color: var(--accent-text);
      font-family: inherit;
      font-size: 0.96875rem;
      font-weight: 600;
      letter-spacing: -0.01em;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      transition: opacity 0.15s, transform 0.12s;
      user-select: none;
    }

    .primary-btn:hover:not(:disabled) {
      opacity: 0.92;
    }

    .primary-btn:active:not(:disabled) {
      transform: scale(0.985);
    }

    .primary-btn:disabled {
      opacity: 0.65;
      cursor: wait;
    }

    .spinner {
      width: 17px;
      height: 17px;
      border: 2px solid rgba(9, 9, 11, 0.22);
      border-top-color: var(--accent-text);
      border-radius: 50%;
      animation: spin 0.7s linear infinite;
      display: none;
    }

    .primary-btn.loading .spinner { display: inline-block; }
    .primary-btn.loading .btn-icon { display: none; }

    @keyframes spin {
      to { transform: rotate(360deg); }
    }

    /* Progress Bar (only shown while active) */
    .progress-box {
      display: flex;
      flex-direction: column;
      gap: 9px;
      padding: 14px;
      border-radius: var(--radius-el);
      background: var(--surface);
      border: 1px solid var(--border);
      animation: fadeSlide 0.22s ease;
    }

    .progress-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 0.84rem;
    }

    .progress-label {
      color: var(--text);
      font-weight: 500;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .progress-nums {
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
      font-size: 0.8rem;
      flex-shrink: 0;
    }

    .progress-pct {
      color: var(--text);
      font-weight: 600;
    }

    .track-bar {
      width: 100%;
      height: 6px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.09);
      overflow: hidden;
    }

    .track-fill {
      width: 0%;
      height: 100%;
      border-radius: 999px;
      background: #ffffff;
      transition: width 0.35s cubic-bezier(0.22, 1, 0.36, 1), background 0.3s;
    }

    .progress-box.done .track-fill {
      background: var(--green);
    }

    /* Error Banner */
    .error-box {
      display: flex;
      align-items: flex-start;
      gap: 10px;
      padding: 13px 14px;
      border-radius: var(--radius-el);
      background: var(--red-bg);
      border: 1px solid var(--red-border);
      color: #fecaca;
      font-size: 0.84rem;
      line-height: 1.45;
      animation: fadeSlide 0.2s ease;
    }

    .error-box svg {
      flex-shrink: 0;
      margin-top: 2px;
      color: var(--red);
    }

    /* Ready Files */
    .files {
      display: flex;
      flex-direction: column;
      gap: 10px;
      animation: fadeSlide 0.25s ease;
    }

    .file-card {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 13px 14px;
      border-radius: var(--radius-el);
      background: var(--green-bg);
      border: 1px solid var(--green-border);
    }

    .file-meta {
      min-width: 0;
      flex: 1;
    }

    .file-name {
      display: block;
      font-size: 0.875rem;
      font-weight: 600;
      color: var(--text);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .file-sub {
      display: block;
      margin-top: 2px;
      font-size: 0.78rem;
      color: #a7f3d0;
      opacity: 0.9;
    }

    .save-btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      height: 38px;
      padding: 0 15px;
      border-radius: 10px;
      background: var(--green);
      color: #052e16;
      text-decoration: none;
      font-size: 0.84rem;
      font-weight: 700;
      white-space: nowrap;
      flex-shrink: 0;
      transition: filter 0.15s, transform 0.1s;
    }

    .save-btn:hover { filter: brightness(1.08); }
    .save-btn:active { transform: scale(0.96); }

    /* Supported Platforms Line */
    .platforms {
      text-align: center;
      font-size: 0.78rem;
      color: var(--subtle);
      line-height: 1.6;
      padding-top: 2px;
    }

    /* Collapsible Technical Details (Hidden for normal users) */
    details.advanced {
      width: 100%;
      border-radius: 16px;
      background: rgba(255, 255, 255, 0.02);
      border: 1px solid var(--border);
      overflow: hidden;
    }

    details.advanced summary {
      list-style: none;
      cursor: pointer;
      padding: 12px 16px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.8rem;
      font-weight: 500;
      color: var(--subtle);
      user-select: none;
      transition: color 0.15s;
    }

    details.advanced summary::-webkit-details-marker {
      display: none;
    }

    details.advanced summary:hover {
      color: var(--muted);
    }

    details.advanced[open] summary .sum-arrow {
      transform: rotate(180deg);
    }

    .sum-arrow {
      display: flex;
      transition: transform 0.2s ease;
    }

    .adv-body {
      padding: 0 14px 14px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }

    .stats-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 9px 12px;
      border-radius: 10px;
      background: var(--surface);
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.74rem;
      color: var(--muted);
    }

    .logs-box {
      max-height: 180px;
      overflow-y: auto;
      padding: 10px 12px;
      border-radius: 10px;
      background: #090a0d;
      border: 1px solid var(--border);
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.72rem;
      line-height: 1.55;
      color: var(--muted);
    }

    .l-line { display: block; word-break: break-word; }
    .l-ok { color: #4ade80; }
    .l-err { color: #f87171; }
    .l-info { color: #60a5fa; }
    .l-dl { color: #c084fc; }
    .l-warn { color: #fbbf24; }
    .l-dim { color: var(--subtle); }

    .hidden {
      display: none !important;
    }

    /* Mobile Adjustments */
    @media (max-width: 540px) {
      body {
        justify-content: flex-start;
        padding: 20px 12px calc(24px + env(safe-area-inset-bottom));
      }

      .card {
        padding: 18px;
        border-radius: 20px;
        gap: 15px;
      }

      .brand h1 {
        font-size: 1.05rem;
      }

      .logo {
        width: 38px;
        height: 38px;
      }
    }
  </style>
</head>
<body>
  <main class="wrap">
    <section class="card">
      <header class="header">
        <div class="brand">
          <div class="logo" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
              <path d="M9 18V5l12-2v13" />
              <circle cx="6" cy="18" r="3" />
              <circle cx="18" cy="16" r="3" />
            </svg>
          </div>
          <div>
            <h1>Hi-Res Music Studio</h1>
            <p>by Umang Sattawan</p>
          </div>
        </div>
        <div class="status-pill" title="Server Status">
          <span class="status-dot" id="hDot"></span>
          <span id="hStatus">Online</span>
        </div>
      </header>

      <div class="field">
        <label class="label" for="url">Song or Album Link</label>
        <div class="control">
          <span class="control-icon" aria-hidden="true">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />
              <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />
            </svg>
          </span>
          <input
            id="url"
            type="url"
            inputmode="url"
            placeholder="Paste link here..."
            autocomplete="off"
            spellcheck="false"
          />
          <button type="button" id="pasteBtn" class="action-chip" onclick="pasteLink()">Paste</button>
          <button type="button" id="clearBtn" class="action-chip icon-only hidden" onclick="clearLink()" aria-label="Clear link">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>
        <div id="hint" class="hint hidden"></div>
      </div>

      <div id="trackCard" class="track-card hidden">
        <div class="skel-wrap">
          <div class="skel skel-art"></div>
          <div class="skel-lines">
            <div class="skel skel-s"></div>
            <div class="skel skel-l"></div>
            <div class="skel skel-m"></div>
          </div>
        </div>
        <div class="real-wrap">
          <div class="poster" id="posterBox"></div>
          <div class="track-meta">
            <span class="track-tag" id="trackBadge">Music</span>
            <div class="track-title" id="trackTitle"></div>
            <div class="track-artist" id="trackArtist"></div>
          </div>
        </div>
      </div>

      <div class="field">
        <label class="label" for="fmt">Audio Quality</label>
        <div class="control">
          <span class="control-icon" aria-hidden="true">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M3 14v-4" />
              <path d="M8 18V6" />
              <path d="M12 21V3" />
              <path d="M16 18V6" />
              <path d="M21 14v-4" />
            </svg>
          </span>
          <select id="fmt">
            <option value="lossless-16" selected>CD Quality — FLAC 16-bit</option>
            <option value="lossless-24">Studio Hi-Res — FLAC 24-bit</option>
            <option value="alac-16">Apple Lossless — ALAC 16-bit</option>
            <option value="alac-24">Apple Hi-Res — ALAC 24-bit</option>
            <option value="mp3">Standard — MP3 320 kbps</option>
            <option value="aac">Small File — AAC</option>
            <option value="source">Best Original Source</option>
          </select>
          <span class="chevron" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="6 9 12 15 18 9" />
            </svg>
          </span>
        </div>
      </div>

      <button id="btn" type="button" class="primary-btn" onclick="startDownload()">
        <span class="spinner" aria-hidden="true"></span>
        <span class="btn-icon" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
            <polyline points="7 10 12 15 17 10" />
            <line x1="12" y1="15" x2="12" y2="3" />
          </svg>
        </span>
        <span id="btnText">Download Song</span>
      </button>

      <div id="progressBox" class="progress-box hidden">
        <div class="progress-row">
          <span class="progress-label" id="pLabel">Preparing...</span>
          <div class="progress-nums">
            <span id="pEta"></span>
            <span class="progress-pct" id="pPct">0%</span>
          </div>
        </div>
        <div class="track-bar">
          <div class="track-fill" id="pFill"></div>
        </div>
      </div>

      <div id="errorBox" class="error-box hidden" role="alert">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="12" cy="12" r="10" />
          <line x1="12" y1="8" x2="12" y2="12" />
          <line x1="12" y1="16" x2="12.01" y2="16" />
        </svg>
        <span id="errorText"></span>
      </div>

      <div id="files" class="files hidden"></div>

      <div class="platforms">
        Supports Spotify &middot; Apple Music &middot; Amazon &middot; Tidal &middot; Deezer &middot; YouTube
      </div>
    </section>

    <details class="advanced" id="detailsToggle">
      <summary>
        <span>Server status &amp; logs</span>
        <span class="sum-arrow" aria-hidden="true">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <polyline points="6 9 12 15 18 9" />
          </svg>
        </span>
      </summary>
      <div class="adv-body">
        <div class="stats-row">
          <span id="hCpu">CPU --%</span>
          <span id="hRam">RAM --/-- MB</span>
        </div>
        <div id="logs" class="logs-box">
          <span class="l-dim">No activity yet.</span>
        </div>
      </div>
    </details>
  </main>

  <script>
    let pollTimer = null;
    let previewDebounce = null;
    let hintTimer = null;
    let lastPreviewUrl = '';
    let currentArtwork = '';
    let isBusy = false;

    const urlInput = document.getElementById('url');
    const pasteBtn = document.getElementById('pasteBtn');
    const clearBtn = document.getElementById('clearBtn');
    const fmtSelect = document.getElementById('fmt');
    const btn = document.getElementById('btn');
    const btnText = document.getElementById('btnText');
    const hintEl = document.getElementById('hint');
    const trackCard = document.getElementById('trackCard');
    const posterBox = document.getElementById('posterBox');
    const progressBox = document.getElementById('progressBox');
    const errorBox = document.getElementById('errorBox');
    const errorText = document.getElementById('errorText');
    const filesDiv = document.getElementById('files');
    const detailsToggle = document.getElementById('detailsToggle');

    const FALLBACK_ART_SVG = '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>';

    function esc(s) {
      return String(s || '').replace(/[&<>"']/g, m => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
      }[m]));
    }

    function isValidHttpUrl(u) {
      return typeof u === 'string' && /^https?:\/\//i.test(u.trim());
    }

    function showHint(msg, isWarn = false) {
      clearTimeout(hintTimer);
      hintEl.textContent = msg;
      hintEl.className = 'hint' + (isWarn ? ' warn' : '');
      hintTimer = setTimeout(() => {
        hintEl.classList.add('hidden');
      }, 4000);
    }

    function hideHint() {
      clearTimeout(hintTimer);
      hintEl.classList.add('hidden');
    }

    function showError(msg) {
      errorText.textContent = msg;
      errorBox.classList.remove('hidden');
    }

    function hideError() {
      errorBox.classList.add('hidden');
      errorText.textContent = '';
    }

    function syncInputButtons() {
      const hasText = urlInput.value.trim().length > 0;
      pasteBtn.classList.toggle('hidden', hasText);
      clearBtn.classList.toggle('hidden', !hasText);
    }

    function setBusy(busy) {
      isBusy = busy;
      btn.disabled = busy;
      btn.classList.toggle('loading', busy);
      urlInput.disabled = busy;
      fmtSelect.disabled = busy;
      pasteBtn.disabled = busy;
      clearBtn.disabled = busy;
      btnText.textContent = busy ? 'Preparing...' : 'Download Song';
    }

    function setPoster(url) {
      posterBox.innerHTML = '';
      if (isValidHttpUrl(url)) {
        const img = document.createElement('img');
        img.src = url;
        img.alt = 'Cover art';
        img.onerror = () => { posterBox.innerHTML = FALLBACK_ART_SVG; };
        posterBox.appendChild(img);
      } else {
        posterBox.innerHTML = FALLBACK_ART_SVG;
      }
    }

    function showTrackSkeleton() {
      trackCard.classList.remove('hidden');
      trackCard.classList.add('skeleton');
    }

    function hideTrackCard() {
      trackCard.classList.add('hidden');
      trackCard.classList.remove('skeleton');
    }

    function setTrackPreview({ title, artist, artwork_url, platform }) {
      trackCard.classList.remove('hidden', 'skeleton');
      document.getElementById('trackBadge').textContent = platform || 'Track';
      document.getElementById('trackTitle').textContent = title || 'Ready to download';
      document.getElementById('trackArtist').textContent = artist || 'Tap Download Song below';
      if (isValidHttpUrl(artwork_url)) {
        currentArtwork = artwork_url;
      }
      setPoster(artwork_url || '');
    }

    function friendlyStage(stage) {
      const s = String(stage || '').toLowerCase();
      if (!s || s.includes('queued')) return 'Starting up...';
      if (s.includes('resolving')) return 'Finding your song...';
      if (s.startsWith('loaded:')) return 'Song found, preparing...';
      if (s.includes('searching')) return 'Finding best audio quality...';
      if (s.includes('downloading')) return 'Downloading audio...';
      if (s.includes('tagging') || s.includes('converting')) return 'Finishing up...';
      if (s.includes('done') || s.includes('ready')) return 'Ready to save';
      if (s.includes('fail')) return 'Download failed';
      return stage;
    }

    function setProgress(pct, label, eta, isDone = false) {
      const p = Math.max(0, Math.min(100, Math.round(pct || 0)));
      progressBox.classList.remove('hidden');
      progressBox.classList.toggle('done', isDone);
      document.getElementById('pFill').style.width = p + '%';
      document.getElementById('pPct').textContent = p + '%';
      document.getElementById('pLabel').textContent = label || 'Working...';
      const etaEl = document.getElementById('pEta');
      if (eta && eta !== '--' && !isDone) {
        etaEl.textContent = eta + ' left';
      } else {
        etaEl.textContent = '';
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

    async function fetchPreview(rawUrl) {
      clearTimeout(previewDebounce);
      const url = (rawUrl || '').trim();
      if (!url || !/^https?:\/\/|^spotify:/i.test(url)) return;
      if (url === lastPreviewUrl) return;

      lastPreviewUrl = url;
      currentArtwork = '';
      showTrackSkeleton();

      try {
        const res = await fetch('/api/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url })
        });
        const data = await res.json();
        if (url !== urlInput.value.trim()) return;
        if (res.ok && data.ok) {
          setTrackPreview(data);
        } else {
          setTrackPreview({
            title: 'Link detected',
            artist: 'Preview unavailable — tap Download Song',
            platform: data.platform || 'Music Link',
            artwork_url: ''
          });
        }
      } catch {
        if (url !== urlInput.value.trim()) return;
        setTrackPreview({
          title: 'Link detected',
          artist: 'Tap Download Song to continue',
          platform: 'Music Link',
          artwork_url: ''
        });
      }
    }

    function clearLink() {
      if (isBusy) return;
      urlInput.value = '';
      lastPreviewUrl = '';
      currentArtwork = '';
      clearTimeout(previewDebounce);
      syncInputButtons();
      hideHint();
      hideError();
      hideTrackCard();
      progressBox.classList.add('hidden');
      filesDiv.innerHTML = '';
      filesDiv.classList.add('hidden');
      urlInput.focus();
    }

    async function pasteLink() {
      if (isBusy) return;
      hideError();
      try {
        const txt = (await navigator.clipboard.readText() || '').trim();
        if (txt) {
          urlInput.value = txt;
          syncInputButtons();
          hideHint();
          fetchPreview(txt);
        } else {
          showHint('Clipboard is empty. Copy a song link first.');
        }
      } catch {
        urlInput.focus();
        showHint('Tap and hold inside the box, then choose Paste.');
      }
    }

    urlInput.addEventListener('input', () => {
      syncInputButtons();
      hideHint();
      hideError();
      clearTimeout(previewDebounce);
      const val = urlInput.value.trim();
      if (!val) {
        lastPreviewUrl = '';
        currentArtwork = '';
        hideTrackCard();
        return;
      }
      if (/^https?:\/\/|^spotify:/i.test(val)) {
        showTrackSkeleton();
        previewDebounce = setTimeout(() => fetchPreview(val), 400);
      }
    });

    urlInput.addEventListener('paste', () => {
      setTimeout(() => {
        syncInputButtons();
        hideHint();
        hideError();
        fetchPreview(urlInput.value);
      }, 40);
    });

    urlInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !isBusy) {
        e.preventDefault();
        startDownload();
      }
    });

    async function refreshHealth() {
      try {
        const r = await fetch('/api/health');
        if (!r.ok) return;
        const h = await r.json();
        document.getElementById('hCpu').textContent = `CPU ${h.cpu_percent}%`;
        document.getElementById('hRam').textContent = `RAM ${h.ram_used_mb}/${h.ram_total_mb} MB`;
        const dot = document.getElementById('hDot');
        const st = document.getElementById('hStatus');
        if (h.ram_percent >= 88) {
          dot.style.background = 'var(--red)';
          st.textContent = 'Heavy load';
        } else if (h.ram_percent >= 70) {
          dot.style.background = 'var(--amber)';
          st.textContent = 'Busy';
        } else {
          dot.style.background = 'var(--green)';
          st.textContent = 'Online';
        }
      } catch {
        document.getElementById('hDot').style.background = 'var(--red)';
        document.getElementById('hStatus').textContent = 'Offline';
      }
    }

    detailsToggle.addEventListener('toggle', () => {
      if (detailsToggle.open) refreshHealth();
    });

    refreshHealth();
    setInterval(refreshHealth, 12000);

    function renderFiles(files, qualityLabel, fallbackFmt) {
      filesDiv.innerHTML = '';
      files.forEach(f => {
        const card = document.createElement('div');
        card.className = 'file-card';

        const meta = document.createElement('div');
        meta.className = 'file-meta';

        const nameEl = document.createElement('strong');
        nameEl.className = 'file-name';
        nameEl.textContent = f.name || 'Audio file';
        nameEl.title = f.name || '';

        const subEl = document.createElement('small');
        subEl.className = 'file-sub';
        subEl.textContent = `${qualityLabel || fallbackFmt.toUpperCase()} • ${f.size_mb} MB`;

        meta.appendChild(nameEl);
        meta.appendChild(subEl);

        const link = document.createElement('a');
        link.className = 'save-btn';
        link.href = f.direct_url;
        link.setAttribute('download', f.name || '');
        link.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>Save';

        card.appendChild(meta);
        card.appendChild(link);
        filesDiv.appendChild(card);
      });
      filesDiv.classList.remove('hidden');
    }

    async function startDownload() {
      const url = urlInput.value.trim();
      const fmt = fmtSelect.value;

      if (!url) {
        showHint('Please paste a song or album link first.', true);
        urlInput.focus();
        return;
      }

      if (!/^https?:\/\/|^spotify:/i.test(url)) {
        showHint('That does not look like a valid music link.', true);
        urlInput.focus();
        return;
      }

      if (url !== lastPreviewUrl) fetchPreview(url);

      hideHint();
      hideError();
      filesDiv.innerHTML = '';
      filesDiv.classList.add('hidden');
      setBusy(true);
      setProgress(6, 'Connecting...', '');
      renderLogs('Starting download request...');

      if (pollTimer) clearInterval(pollTimer);

      try {
        const res = await fetch('/api/download', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url, format: fmt })
        });
        const data = await res.json();
        if (!res.ok) {
          progressBox.classList.add('hidden');
          showError(data.error || 'Could not start download. Please try again.');
          renderLogs('Error: ' + (data.error || 'Failed to start'));
          setBusy(false);
          return;
        }

        const jobId = data.job_id;
        pollTimer = setInterval(async () => {
          try {
            const sres = await fetch('/api/status/' + encodeURIComponent(jobId));
            if (!sres.ok) {
              clearInterval(pollTimer);
              progressBox.classList.add('hidden');
              showError('Connection lost or server restarted. Please try again.');
              setBusy(false);
              return;
            }
            const s = await sres.json();
            renderLogs(s.logs || '');

            if (s.title || s.artwork_url) {
              setTrackPreview({
                title: s.title || document.getElementById('trackTitle').textContent,
                artist: s.artist || document.getElementById('trackArtist').textContent,
                artwork_url: s.artwork_url || currentArtwork,
                platform: s.quality_label || s.source || document.getElementById('trackBadge').textContent
              });
            }

            if (s.status === 'done') {
              clearInterval(pollTimer);
              setBusy(false);
              setProgress(100, 'Ready to save', '', true);
              renderFiles(s.files || [], s.quality_label, fmt);
            } else if (s.status === 'error') {
              clearInterval(pollTimer);
              setBusy(false);
              progressBox.classList.add('hidden');
              showError('Could not download this link. Try another link or quality, or check logs below.');
              refreshHealth();
            } else {
              setProgress(s.progress, friendlyStage(s.stage), s.eta);
            }
          } catch {
            clearInterval(pollTimer);
            setBusy(false);
            progressBox.classList.add('hidden');
            showError('Network error while checking progress. Please try again.');
          }
        }, 1000);
      } catch (e) {
        progressBox.classList.add('hidden');
        showError('Could not reach the server. Check your connection and try again.');
        renderLogs('Error: ' + e.message);
        setBusy(false);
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
