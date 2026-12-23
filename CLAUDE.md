# Voice Typer — local offline dictation (Handy-like)

## What this project is
A Windows 11 desktop tool: hold a global hotkey, speak, release, and the speech is transcribed
locally with Whisper and typed into the focused application. **100 % local AI — no cloud APIs, ever.**
Separate project and repo from Speechify (`../SPEECHIFY HUGO`).

## Stack
- Python 3.12 (3.14 is installed system-wide, but faster-whisper's deps may lack wheels for it)
- faster-whisper (CTranslate2 Whisper) for speech-to-text, CPU int8 by default, CUDA optional
- sounddevice + numpy for 16 kHz mono mic capture
- keyboard for the global push-to-talk hotkey
- `clipboard.py` (ctypes Win32, privacy formats so dictations skip Win+V history / cloud) + keyboard for output

- tkinter (stdlib) for the desktop window — no extra UI dependency

## Layout
- `voice_typer/app.py` — `Engine`: hotkey down → record; up → transcribe in a worker thread, output text. Reports to the UI only via `engine.events` (a queue). Split into mixins: `engine_writer.py` (AI presets / writer), `engine_hotkeys.py` (secondary shortcuts, undo, rewrite selection, per-app presets); recording/transcription/lifecycle stay in `app.py`. `config.mode`: "hold" (release ends), "toggle" (2nd press ends), "auto" (2nd press ends; a release ends it only if held ≥ `AUTO_HOLD_S`=0.4 s). Shortcut with no model → `status/no_model` event → Home line + overlay flash ("loading" vs "pick one")
- `undo.py` — `UndoTracker`: `record(typed)` after each dictation; `take()` gives the text back only if same foreground window, no key typed (our shortcuts' scan codes, modifiers, Esc ignored), no mouse click (WH_MOUSE_LL hook) and < 10 min. `suspend()/resume()` around our own typing (recording → delivery). Voice command `commands.is_undo()` = « efface ça » said ALONE. Events `undone` / `undo_refused` (reason)
- Per-app dictionary: `config.app_dictionaries` [{app, vocabulary, replacements}], merged by `dictionary.for_app()` with `Engine._target_exe` (focused exe at key down); an app replacement overrides the general one with the same `from`
- Microphone: `config.input_device` is kept while unplugged; `recorder.refresh_devices()` re-scans PortAudio (`sd._terminate/_initialize`, never while a stream is open) when it is missing; `Recorder.using_fallback` → events `mic_fallback` / `mic_back`
- Clipboard: `output.send_text` saves ALL formats (`clipboard.snapshot/restore`), offers the text with delayed rendering (`offer_delayed`: hidden message-only window answers WM_RENDERFORMAT, so we know when the app pasted), restores after the read (+0.3 s) or after 2.5 s; not restored if the user copied something else meanwhile. Clipboard sync tools (Android emulator, Phone Link, RDP, clipboard managers) read every new clipboard within ms: `_DelayedText.reader_hwnd` records who asked; if it is not the focused app's process, `wait_until_pasted` polls `GetOpenClipboardWindow` until the focused process opens the clipboard
- **No network server, ever** (IT requirement, 0.9.3): power sharing (`remote.py`, port 8765) was removed; the only network access is model downloads (Hugging Face) and update checks (Voice-Typer-Releases). `tests/test_no_network_server.py` fails on any `listen`/`bind`/HTTP server. `legacy.py` runs once at startup (marker `%APPDATA%\VoiceTyper\power_sharing_removed`): deletes old sharing keys from settings.json and `host_certificate*.pem` / `server_devices.json`; then `Engine.cleanup_firewall_later()` looks for firewall rules naming the frozen exe (never python.exe) and, if they can't be removed without admin, the window asks (only when shown) and runs `Remove-NetFirewallRule` elevated
- « PC à la maison » (0.19): `voice_typer/home.py` = CLIENT only (urllib, HTTPS required except 127.0.0.1;
  `Authorization: Bearer`; audio = zlib int16 PCM; `decode_audio` zip-bomb safe). `Engine.home_client()` →
  `_transcribe_audio` / `WriterMixin.rewrite` try home first, fall back to local; `home_down`/`home_back` events
  once per state change; `timings["home"]` → "PC à la maison" on Home. Config `home_enabled/home_url/home_key`
  (key never exported, url+key stripped from diagnostics). Réglages « Coller depuis Home Connections » (0.20.6):
  `home.parse_connection_code` reads the code Home Connections copies (`<address>#key=<key>` → both fields, then
  a connection test; a bare key / address → that field only). While the window is shown (`Window._watch_window_open`
  every 2 s: state normal/zoomed, not withdrawn to the tray nor minimized) → `HomeMixin.set_window_open` →
  `HomeClient.presence(True)` every 15 s (`/v1/presence`, Home Connections ≥ 1.3 keeps this app's models ready,
  chosen in its Applications tab), one `presence(False)` when it goes; errors ignored. Server = **Home Connections**, its own private repo
  (`hugocodings-design/Home-Connections`, folder `..\HOME CONNECTIONS`; replaced `home_server/` / Voice Typer Home
  in 0.20.3): it imports THIS repo's `voice_typer` as a library (Transcriber, Writer, catalogs, `home.decode_audio`,
  `ui_theme`, `gui.dialogs`, `tray._icon_image`) — keep those APIs stable or update it too. Same API for us
  (/v1/ping, /v1/transcribe zlib PCM + `X-VT-Options`, /v1/rewrite, 503 "loading" → local) plus `/v1/wake`;
  one shared key for all the user's apps. Per-model sleep there; `timings` `home` / `home_ai` → "(maison)" per step.
  Client sends `X-App: voicetyper-pc`; `HomeClient.wake(models)` fired by `HomeMixin.wake_home(preset)` from
  `_start_recording` (whisper = `config.model`, + writer = `config.writing_model` for a preset; skipped when home
  is "down"), so a sleeping home PC loads while the user speaks.
  Laptop side lives in `engine_home.py` (`HomeMixin`): `home_client()` = configured home PC, or on the home PC itself
  Home Connections found via `local_home_key()` (`%APPDATA%\HomeConnections\key.txt`, then the old
  `VoiceTyperHome\key.txt`) + ping `http://127.0.0.1:8765` (`_local_home`:
  local Whisper reloaded on CPU, preloaded writer dropped — one GPU copy); `start_home_watch()` (local check first,
  before `load_model`) then ping every 60 s → `home_info` / `home_status` event → line on Home
  (`_render_home_status`); rewrite answers carry `device` → one-time `home_ai_cpu` warning; with a configured home PC the local writer is not preloaded, freed when home turns ok and reloaded (if `writer_preload`) when it turns down (`_home_writer_policy`); Écriture IA status says « écrits par le PC à la maison » + local copy = fallback. /v1/ping `vram_used_mb/vram_total_mb` → laptop Home line `home_status_vram(_full)` (≥ 92 % = full, the driver spills to RAM → 10–15× slower). Guide `docs/HOME.md`
- Live preview / live typing were REMOVED (0.20): they could only run on the local CPU (never the home PC) and
  fought the final pass; `streaming.py`, `Transcriber.preview` and the overlay caption are gone
- `writer._generate` passes system prompt + few-shot example as CTranslate2 `static_prompt` (cached), only the
  dictation turn is new; falls back to one prompt if `static_prompt` is unsupported; `repetition_penalty=1.0` (1.05 punished repeated digits "1-888" → Qwen wrote "神通"
  instead), `suppress_sequences` = every vocab piece that decodes to Chinese/Japanese/Korean (`cjk_tokens`, built at
  load with `decode_batch`), and `compose.strip_cjk` on the output + on every rewrite reaching the laptop
- `transfer.py` — settings export/import (Réglages → Transférer vers un autre PC). Allowlist `PORTABLE` (user's work and taste only: never mic, update state, history, local model folders); `read_export` validates types, `apply_settings` merges `custom_models` (keeps this PC's local folders). Import saves then `Window._restart()` → new process with `--restart`, which waits up to 15 s for the single-instance mutex (`app.MUTEX_NAME`)
- `voice_typer/gui/` — tkinter window polling `engine.events`; never call tkinter from worker threads. `window.py` = `Window` built from page mixins (`pages/*.py`), `wizard.py` (first-run assistant, `config.first_run_done`), `shortcuts.py` (recorder + conflict check `_taken_hotkeys`)
- `voice_typer/models.py` — model catalog (speed/accuracy), language list, download/import helpers
- `voice_typer/config.py` — settings dataclass saved to `%APPDATA%\VoiceTyper\settings.json`
- `voice_typer/hotkey.py` — suppressing low-level hook: the trigger key is swallowed while the combo is held; a mask key (VK 0xE8) stops Alt/Win from opening menus. Callbacks run on a worker thread (hooks must return fast). Exact modifiers (0.20.16): `other_modifier_held` — a combo fires only when no modifier family (ctrl/shift/alt/windows; Alt Gr = ctrl+alt) outside its own is held, so F1 and Alt+F1 are distinct
- `voice_typer/overlay.py` — click-through, non-activating pill; shown/hidden via opacity (re-showing a window can steal focus). 360 px: label on the left measured and cut with « … » (`fit`) so it never runs under the wave; the wave has its own rounded zone on the right (20 round-capped bars, scrolling history, fast attack / slow decay, taller in the middle). With a preset the label is "Courriel · FR"
- `speed.py` — Réglages → Vitesse: `speed_mode` "auto" (fast on CPU, accurate on GPU) | "fast" (beam 1, no timestamps, no previous-text conditioning) | "accurate" (beam 5), read at each dictation by `Transcriber.transcribe(mode=)`; `all_cores` → `cpu_threads()` ≈ physical cores (CTranslate2 defaults to 4) for Whisper AND the writer (`intra_threads`), applied by reloading the models. Timings (audio, transcribe, rewrite, subject, paste) travel as the 6th item of the `transcript` event, shown on Home (`format_timings`) and saved in history
- `voice_typer/tray.py`, `autostart.py`, `i18n.py` — tray icon, HKCU Run autostart, FR/EN strings (every UI text goes through `tr()`)
- `run.pyw` — under pythonw `sys.stdout/stderr` are None: it redirects them to `%APPDATA%\VoiceTyper\voice_typer.log` (tracebacks land there) and disables HF progress bars, which otherwise crash downloads/loads (`'NoneType' object has no attribute 'write'`). Test console-less behaviour with pythonw, not python
- `run.pyw` — console-less entry used by `Start Voice Typer.bat` and autostart (`--minimized` starts in the tray)
- Single instance enforced with a named mutex (two instances would type everything twice). `instance.py`: a second
  launch sets the named event `VoiceTyper.ShowWindow` (after `AllowSetForegroundWindow`); the running copy
  (`wait_for_launches`, started in `Window.run`) shows its window via `call_soon` and sets `…Ack` FROM THE TK THREAD,
  so a frozen copy doesn't answer → `app._take_over` asks to close it (`close_frozen_copy`: PID from
  `%APPDATA%\VoiceTyper\instance.pid`, only if the image is our exe) and continues. Events only, no socket (the
  no-network test also forbids the text `.listen(`). `main()` ends with `os._exit(0)` after the window closes
  (library threads used to keep a windowless process alive → "already open" forever). `config.close_action`
  "ask" (first ✕ asks, then remembered) | "tray" | "quit" (Réglages → Démarrage)
- `voice_typer/gpu.py` — adds `site-packages/nvidia/*/bin` (cuBLAS 12 from `nvidia-cublas-cu12`) to the DLL search path; must run before CTranslate2 uses CUDA (done at `transcriber.py` import). `Transcriber` tries CUDA float16 with a warm-up, falls back to CPU int8 and reports `gpu_error`
- `_build()` rebuilds every page (theme/UI-language change) but keeps Toplevels (overlay caption, assistant). `ui_theme.py` = sv-ttk + palettes + Segoe Fluent icon glyphs
- `voice_typer/dictionary.py` — vocabulary → faster-whisper `hotwords`; replacements = case-insensitive whole-phrase regex after transcription
- `voice_typer/languages.py` — French and English only (`SUPPORTED`; the user's models are multilingual or FR/EN specialists, so no Languages page). `config.language` is None (auto) / fr / en, forced on load; `config.language_hotkey` toggles FR ↔ EN (set on Home). The full list only names old history entries
- History lives in `%APPDATA%\VoiceTyper\history.json` (separate from settings)
- Microphones are listed/opened through the DirectSound host API (MME truncates names)
- Dev machine: RTX 2080 Super 8 GB — GPU makes large models ~20× faster than CPU
- `voice_typer/recorder.py`, `transcriber.py`, `output.py`, `hotkey.py` — one concern each
- `media.py` (0.20.10, 0.20.11) — `config.dictation_audio` "off" | "mute" | "pause" (Réglages → Microphone): `Quiet.begin()` in `_start_recording` (pause: synchronous BEFORE the start beep — peak meter > 0.01 → VK_MEDIA_PLAY_PAUSE, never sent when nothing plays; mute (0.20.11): thread, `WindowsAudio.mute_others(os.getpid())` mutes every OTHER audio session (IAudioSessionManager2 → ISimpleAudioVolume, only those not muted yet, restored by `unmute`) so our beeps stay audible; if that fails, fallback = endpoint mute after `MUTE_DELAY_S`, only if not already muted), `Quiet.end()` synchronously right after `recorder.stop()` (before the end beep) and on cancel; atexit unmutes. Windows Core Audio through ctypes COM vtables (IMMDeviceEnumerator/IAudioEndpointVolume/IAudioMeterInformation, default render device), no extra package
- `sounds.py` — start/stop sounds: faded WAV tones built in memory, `winsound.PlaySound(SND_MEMORY)` on ONE worker thread (queue of 3, extras dropped). Never `winsound.Beep` (crackled / weird noises after a while or when overlapping)
- `voice_typer/writer.py` — AI writing presets: embedded LLM (CTranslate2 `Generator` + `tokenizers`, Qwen 2.5 Instruct int8, manual ChatML prompt with one few-shot example). **No Ollama / server software** — the user installs this on a work PC too. `Engine` keeps one `Hotkey` per preset (`config.presets`: id/name/hotkey/instructions, `None` = defaults), records with `_active_preset`, then `rewrite()`; on failure the raw text is typed. `writer_preload` keeps the LLM in memory. **Signature and subject are NOT left to the model** (`compose.py`): sentences about them are stripped from the instructions (`model_instructions`, keeps "Termine par « Merci, »" from "… suivie de cette signature : {signature}"); per-preset switches `add_signature` / `subject` (missing = guessed from the instructions by `preset_flags`, negation checked just before each mention); `finish_signature` appends `config.signature` (after an empty line if `config.signature_blank_line`) unless the text already ends with one (configured first line, or a short name after the closing formula, or "Merci, Hugo"); the subject is a 2nd request (`Writer.subject_for`: `compose.subject_source` = body without greeting/closing/signature + the raw dictation, `SUBJECT_SYSTEM` rules + `SUBJECT_SHOTS_FR/EN` worked examples, `compose.subject_ok` rejects < 3 or > 14 words / generic / mostly not from the email / copied example → one retry `SUBJECT_RETRY`) put ALONE on line 1, no "Objet :" label (user request, 0.20.4); `compose.strip_subject_line` removes an "Objet : …" first line the model writes itself. Last check on the laptop for EVERY rewrite (home or local, incl. rewrite-selection): `WriterMixin._final_check`: `compose.drop_subject_label` ("Objet : X" → "X"), `one_line_subject` on line 1 when the preset has a subject, `place_signature` for `signature`/`signature_en`, `strip_cjk` (a home PC may run older code). Subjects are ONE coherent phrase (0.20.8): no colon/dash/bar in `SUBJECT_SHOTS_*` or the rules, `subject_ok` rejects them (→ retry), `clean_subject(one_line=True)` turns « A : B » into « A, b » as a last resort. 0.20.18: subjects = the action or news as a noun phrase (« Demande de retrait pour les cartes Amex et Discover »; `SUBJECT_SHOTS_*` carry a « Destinataire (jamais dans l'objet) » line), never the recipient: `compose.recipient_names` (greeting line, titles dropped) is sent to the model, `subject_ok(names=)` rejects it (→ retry), `drop_names` removes it as a last resort and in `_final_check` (home PC on older code). Presets: « Courriel » (f2, no subject) + « Courriel avec objet » (`email_subject`, f3, same `EMAIL_INSTRUCTIONS`); « Message rapide » removed — settings v5 `config.migrate_email_presets` drops `message`, adds the e-mail's twin (other subject setting, user's instructions/signature kept, takes the old f3 if free), Teams/Slack rules → `fix` `finish_signature`: when the e-mail already holds the signature (the AI quoted it), `place_signature` puts it on its own line. 0.20.9: a signature whose first line is a sentence (`_paragraph_signature`: ≥ 4 words ending . ! ?) is ALWAYS its own paragraph (empty line), `signature_blank_line` adds it for name-only signatures; `trim_signature` drops signature lines whose phone number (`_phones`, last 10 digits) the e-mail already gives (place_signature too). Leaked notes like "(aucune signature)" are removed. Language: `compose.detect_language` (stop words) on the dictation picks SYSTEM_FR/SYSTEM_EN + matching few-shot example (EN adds `EN_RULES_NOTE`: French instructions still apply), one retry if an English dictation came back French, `config.signature_en` ("" = same signature). `drop_copied_example` removes sentences copied from the few-shot example that were not dictated. 0.20.22: `compose.drop_stock_phrases` (`_STOCK`: pattern + dictated words that allow it) removes stock sentences the model adds on its own (« J'espère que vous allez bien », « N'hésitez pas… », « Je vous remercie pour votre courriel »…), never the greeting (line 1) nor a line ending with « , », never empties the body; run in `Writer.rewrite` and in `_final_check` (dictation + signatures allowed); SYSTEM_FR/EN forbid undictated sentences and the few-shot examples add nothing Preset editor: tall scrollable instructions + "Ouvrir en grand" window; `common.ScrollFrame` leaves the wheel to text boxes / lists that can scroll
- Reading aloud (0.21): `reader.py` `Reader` (`clean` + `split` → one thread prepares sentences ahead, another plays
  50 ms blocks, so `stop()` is immediate; voice freed after 5 min; text never saved), `voices.py` (catalog: natural voices
  only, user request — Supertonic 3 (default, 5 F + 5 M, all speak FR and EN, `_Supertonic` adapter passes the
  language in `GenerationConfig.extra` and runs `spoken.numbers_as_words`: digits → words, « soissante », « dizuit » as they sound) and Kokoro; the light Piper voices were removed, `_REPLACED` maps their ids; `VOICES_DIR` = `%LOCALAPPDATA%\VoiceTyper\voices`, `.complete` marker, only FR/EN espeak files downloaded),
  `engine_reader.py` (`ReaderMixin`: `read_selection` = `copy_selection`, press again = stop; voice by
  `compose.detect_language`, `config.read_voice_fr/_en/read_speed/read_hotkey`), page `gui/pages/reading.py`, mic button
  menu. Processor only, never the home PC. `_start_recording` stops the reading first. `sherpa-onnx` PINNED to
  1.12.40: 2.x removed the espeak pronunciation (French words skipped in Kokoro). Any sound output must
  call `recorder.stream_opened/stream_closed` (a PortAudio re-scan would kill it)
- « Lecture en continu » (`config.read_continue`): `following.text_after_selection` = Windows UI Automation (ctypes
  COM vtables, focused element or its closest parent with a TextPattern, range selection end → document end), nothing
  typed nor scrolled; None after 2.5 s or when the app gives no text → only the selection (`read_no_rest`)
  PDF in Chrome: `_Pdf` — text in a document nested in the page, prepared page by page from page 1 once asked (~9
  pages/s), selection not reported meanwhile → the selected words are searched on the page shown in the toolbar (then
  its neighbours; first occurrence), pages collected by a thread, passed to `Reader.speak(more=iterator)`; pressing the
  shortcut again while « Préparation du texte… » cancels. `reader.clean` rejoins words cut at line ends (U+0002, "-")
- Correction shortcut (`config.correct_hotkey`, "" by default; `correct_auto` = no window): `fields.capture()` (UIA: the
  selection, else the whole focused field minus quoted e-mails / signature `own_part`; never a password field) →
  `Writer.correct` sentence by sentence (own prompt + shots, batches of 16, no forbidden-token list: 4× faster; home PC
  `/v1/correct` first, 404 on an older Home Connections → local) → `correction.check`: diff → `Change`s, `plausible`
  refuses other wording, numbers, names, dictionary words; changes beside a refused rewording and words only the Windows
  spell checker (`spelling.py`, ISpellChecker) flags are proposed unticked → `gui/review.py` → `fields.replace()`: selects
  each old word through UIA and types over it, last first (formatting kept), text re-read and compared before each one,
  `IsReadOnly` checked (typing in a web page would trigger its shortcuts); refused → corrected text on the clipboard.
  « Annuler la dernière dictée » undoes it (`_undo_correction`). Texts are never logged nor put in the history
- Highlight of the word being read (`config.read_trace`, on by default): `pacing.word_times` estimates when each word is
  said (letters + silences matched with commas, ~0.15 s off: the voices give no timing), `Reader.now()` = word heard now,
  `tracing.py` `Tracer` = one thread per reading: `_Page` (selection start, or the PDF page displayed; `align` compares
  letters and digits only; UIA rectangles, `ScrollIntoView` only when the reading leaves the visible part, never when the
  user scrolled away), `_Marker` = own Win32 layered windows (`UpdateLayeredWindow`, click-through, per-monitor DPI
  thread). Hidden when another window or browser tab covers the text. COM pointers never leave that thread
- Faithful e-mails (0.20.23): preset flag `faithful` (« Garder mes phrases exactes », settings v6 sets it on
  `email` / `email_subject`): `WriterMixin._faithful_email` = `compose.format_email` (dictated greeting or « Bonjour, »,
  paragraphs of 2 sentences, dictated closing or « Merci, ») + `finish_signature`, no AI on the body, instructions
  unused; the subject only (`_subject_only`): home `HomeClient.subject` → `/v1/subject` (Home Connections ≥ 1.6.5),
  else local `Writer.subject_for`; `wake_home` skips the writer for a faithful preset without subject
- `copies.py` (0.20.8) — two copies on one PC (installed `%LOCALAPPDATA%\Programs\Voice Typer` + portable `C:\Dev\VoiceTyper`, or one unzipped on the Desktop/Downloads/Documents) made a restart "go back" to an old version: Réglages → Mises à jour shows this copy's folder (installed/portable) and lists `other_copies()` oldest first with a warning; `repair_autostart()` at every start (main) points HKCU Run at THIS exe when it launched another (`autostart.registered_command`)
- `updater.py` + `gui/updates.py` — automatic updates. Manifest `latest.json` on the latest release of the PUBLIC repo `hugocodings-design/Voice-Typer-Releases` (installers only; source stays private). `validate()` only accepts download URLs under that repo's releases; `download()` checks SHA-256; `install()` runs the setup detached with `/VERYSILENT /CLOSEAPPLICATIONS /UPDATE=1` and the app quits; the .iss `[Run]` entry with `Check: IsUpdate` restarts it with `--updated` (tray notice + `cleanup()`). Only frozen builds install. `latest.json` carries an ed25519 `signature` (`installer/sign.py`, private key `%USERPROFILE%\.voice-typer\update-signing-key.pem`, never in the repo; public key `update_key.py`); `validate()` refuses unsigned / badly signed manifests (0.8.x ignores the field). Release = bump `__version__`, `installer\build.ps1`, `installer\publish.ps1 -Notes …` (uses `gh`). Or from the cloud: bump `__version__` AND `installer/release-notes.json` (version, fr, en, required) on master → `.github/workflows/release.yml` (windows-latest: venv from requirements.lock, Inno Setup, build.ps1, publish.ps1 with secrets `VT_UPDATE_SIGNING_KEY` → `VT_SIGNING_DIR`, `RELEASES_TOKEN` → `GH_TOKEN`); does nothing without the secrets or if the version is already released. Commits in the public repo use the GitHub noreply email
- Update restart (0.21.1): `updater.install_command` = cmd runs the setup `/SILENT` (progress window) with `/wait`, then
  starts the new exe itself. Never let Inno Setup start the app directly: children inherit its RedirectionGuard and
  can't follow the HF cache links (WinError 448) → the .iss `[Run]` entries go through `explorer.exe`, and
  `updater.just_updated()` recognises the update without `--updated`. `run.pyw` shows a plain message when an import
  fails in the packaged app (started while files are replaced). Title-bar icon = `tray.window_icons` (native Tk PNG,
  not `PIL.ImageTk`, which left Tk's feather in the 0.21.0 package). `Window._guarded`: a failing event is logged
  and never stops `_poll`
- `mic_button.py` — floating mic button (Voice Typer Mobile's bubble): WS_EX_NOACTIVATE + TOOLWINDOW (clickable,
  never focused), shown/hidden via alpha like the overlay. Click → `Engine.button_dictate()` (start/stop in any
  mode, `_down_key = BUTTON_KEY` so shortcut releases don't end it, safety stop also in hold mode); drag saves
  `config.mic_button_pos` (not exported); right-click → menu (presets, `set_app_preset`, language, paste_last,
  undo_last, hide), right-click while recording = cancel. The menu takes focus: the previous foreground window is
  restored (`SetForegroundWindow`) before the action. State is polled (`recorder.is_recording`, `Engine.busy`).
  `UndoTracker.ignore_click` = `MicButton.owns_click` so clicks on it/its menu don't invalidate undo
- `numerals.py` — `to_digits(text, language)`: numbers said in words → digits (FR incl. quatre-vingt/septante/
  « vingt et un », EN incl. "a hundred and five", years "nineteen eighty-four"); « virgule »/"point" decimals,
  « pour cent »/"percent" → %. Keeps "un/une/one", "mille", "zéro" alone, "neuf" = new, hyphenated words. Applied
  after fillers, before dictionary/commands (`config.numbers_as_digits`, Réglages)
- `cleanup.py` — shared with mobile `Text.kt`: `strip_hallucinations` (always, right after Whisper) and
  `remove_fillers` (`config.remove_fillers`), both before dictionary replacements
- `portable.py` — never %TEMP% (company ASR rules): `use_private_temp()` (first thing in run.pyw and `main()`)
  sets TEMP/TMP/TMPDIR + `tempfile.tempdir` to `<app>\tmp` if `portable.txt` sits next to the exe (portable zip,
  e.g. C:\Dev\VoiceTyper), else `%LOCALAPPDATA%\VoiceTyper\tmp`; the update installer inherits it (Inno unpacks
  its helper in TMP). `installer/make_portable.py` (build.ps1) → `dist/VoiceTyper-portable-<v>.zip` (folder build
  at the zip root + portable.txt); `sign.py --portable` adds signed `portable_url/_sha256/_size`; publish.ps1
  uploads it. Portable updates: `updater.asset()` picks the zip, `unpack_portable` (path-traversal check, keeps the
  marker) into tmp, `install_portable` → cmd `ping`, `robocopy new → app /E`, `rd`, restart `--updated`
- `report.py` — « Signaler un problème » (Réglages + tray): `diagnostic.export` to Downloads, then classic Outlook
  `/c ipm.note /m "<addr>&subject=…&body=…" /a <zip>` (App Paths registry), else `mailto:` + Explorer `/select`.
  `SUPPORT_EMAIL` = the developer's address. `diagnostic.PRIVATE_FIELDS` also strips `app_dictionaries`
- Required updates: `latest.json` `"required": true` (signed; `sign.py --required`, `publish.ps1 -Required`);
  `updater.is_required`. The 6-h check always runs; with `auto_update` off or a skipped version only a required
  update is acted on; it hides Later/Skip and `_upd_install_when_idle` installs when not recording/busy (30 s retry)
- Code signing: `build.ps1` also supports Microsoft Trusted Signing (`%USERPROFILE%\.voice-typer\trusted-signing.json`
  metadata + `Azure.CodeSigning.Dlib.dll`), besides PFX / thumbprint
- `config.suggest_app_presets` — "Ajouter les suggestions" on the AI writing page (never overrides user rules)
- `symbols.py` (0.20.12, 0.20.13 token-based & tolerant of Whisper's commas/periods/capitals: `_AT_FR` regex « A. Commercial », « à robas », « arroba »…, `_WWW` « w w w » / « double v… », `_chain` joins name (sep name)* with spoken or typed separators, "/" only after a domain, "." typed by Whisper only before a lowercase TLD / after www / inside the @ domain; mention "@Name" only before a capital) — spoken symbols, with `config.voice_commands`, right BEFORE `commands.apply`: « a commercial » / « arobase » → @ (EN "at sign", or "at" before "x dot y"), « esperluette » &, « barre oblique » /, « dièse » #…; « point » / « tiret » / « souligné » (dot/dash/underscore) are symbols only INSIDE an address: chain around an "@" (starts at the first non-`_STOP` word) or a name followed by « point <TLD> » (`TLDS`); addresses lowercased; no domain after "@" → mention "@Marie"; « point final / virgule… » never joined (`_COMMAND_AFTER_POINT`). 0.20.17 `_hyphens` (after `_assemble`): « tiret » / « trait d'union » / "hyphen" outside an address join the two words (Jean-Pierre); at a line start or after « à la ligne / paragraphe » → "- " list item; after an article (« un tiret ») kept as a word; after « virgule / point » → " - "; « tiret bas » stays "_". 0.20.23 `config.dash_spaced` (Réglages, exported): « tiret » between two words → " - " instead of joining (« trait d'union » / "hyphen" always join; addresses untouched). 0.20.24: on by default (settings v7 sets it once); `_space_glued_dash` (fr, only with it) turns a
  dash Whisper typed itself before a determiner + noun into " - " (« Prospection-le client »; not before a pronoun /
  preposition / « que »: « dis-le moi », « est-ce que »). 0.20.25 `_real_hyphen_or_space`: any Whisper dash between two words → " - " unless
  it looks like a real hyphen (`_HYPHEN_AFTER` pronoun/particle, `_HYPHEN_BEFORE` compound first part, first part < 4
  letters or ending in -o, proper noun, number word, inside an address). Rows added to the Aide page; SYSTEM_FR/EN also tell the writer to keep symbols/addresses exact
- `punctuation.py` (0.20.14) — missing sentence ends: `PAD_S` 0.5 s of silence appended to the audio before Whisper
  (local and home; VAD keeps 400 ms of it), `join_segments` (transcriber) puts a period between VAD pieces when the next
  starts with a capital and the previous doesn't end on a function word (`_OPEN_ENDINGS`), `finish` (after
  `commands.apply`, `config.end_punctuation`, Réglages) adds "." or "?" (FR " ?", only unambiguous questions: est-ce,
  pourquoi, inversion « peux-tu »…; EN aux + pronoun / wh-) when ≥ 3 words and not ending on an address. `uppercase()`
  keeps e-mail/web addresses. Preset flag `uppercase` (« MAJUSCULES », id `upper`, in defaults; settings v4 appends it
  to existing lists): no AI when the preset has no instructions (`WriterMixin.rewrite`, `wake_home` skips the writer)
- Shortcuts (0.20.14): ALL in one card « Raccourcis clavier » at the top of the page Écriture IA & raccourcis
  (`WritingPage._shortcuts_card`: dictation + mode, language, paste last, undo, rewrite selection, one row per preset);
  0.20.15: the dictation-language card moved there too (`lang_buttons`, right after the shortcuts card); Home = status hero + history only
- `commands.py` — voice commands applied after dictionary replacements (`config.voice_commands`); `reference()` feeds the Help page
- Esc cancels a recording (`keyboard.on_press_key("esc", suppress=True)` armed only while recording)
- `rewrite_hotkey` copies the selection (sentinel + Ctrl+C), rewrites it with `rewrite_preset`, pastes; `app_presets` map an exe (`winapp.foreground_exe()`) to a preset for the main hotkey
- Look: bright green + gray. `voice_typer/theme/` = Sun Valley ttk theme (sv-ttk, MIT) recoloured by `tools/make_theme.py` (sprite sheets hue-shifted, Tcl colours edited); `ui_theme.PALETTES` holds the matching tk colours. Never use `tkinter.messagebox`/`simpledialog`: `gui/dialogs.py` gives themed pop-ups with the same API (`from voice_typer.gui import dialogs as messagebox`)
- Settings migrations live in `Config.load()` (`settings_version`)
- Tests: `python -m pytest` (+ `python -m pyflakes voice_typer tests`); CI on GitHub Actions installs from `requirements.lock` with `--require-hashes`
- Installer: `installer/build.ps1` → PyInstaller onedir (`voice_typer.spec`) → `Voice Typer.exe --selftest` → Inno Setup (`VoiceTyper.iss`, per-user, no admin). In the frozen app `gpu.py` looks in `sys._MEIPASS/nvidia/*/bin` and `autostart.py` registers the exe itself. The mutex `VoiceTyper.SingleInstance` is also the installer's `AppMutex`

## Commands (PowerShell)
```powershell
venv\Scripts\activate
python -m voice_typer
```
Always run Python tools as `python -m <tool>` — `.exe` stubs (e.g. `uvicorn.exe`) are blocked on this machine.

## Conventions
- Never commit model files (`*.bin`, `*.gguf`, `models/`…) — see `.gitignore`.
- Model switching loads the new model in the background and swaps only on success (old model keeps working).
- Imported models must be CTranslate2 format (`model.bin` + `config.json`) or a HF repo id.
- The user speaks French: default UI language is `fr`.
- Bump `voice_typer/__init__.py` `__version__` before building a release installer.
