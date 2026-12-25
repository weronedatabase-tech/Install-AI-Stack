# Local AI Coding Stack Manager

Set up your own **free, 100% private AI coding assistant** directly on your computer — no monthly subscriptions, no cloud accounts, and no complicated configuration required.

Works automatically on **Windows, macOS, and Linux** across **NVIDIA, AMD, Apple Silicon (M1–M4), Intel, and CPU-only** PCs.

- **3 Coding Harnesses (Both GUI + CLI), 1 Shared Model Store:** Choose **OpenCode** (OpenCode Desktop + CLI), **Oppi** (`pi-gui` Desktop + `pi` CLI + HF Oppi), and/or **DeepSeek Harness** (DeepSeek Desktop GUI / Web UI + `dsh` CLI) — install one, two, or all three together on the exact same local Ollama & `llama.cpp` engines.
- **Tailored for Every Expertise Level:** Press **`m`** anytime (or pass `--mode beginner|standard|expert`) to switch between a calm **Beginner** dashboard, a balanced **Standard (Developer)** dashboard, and a full-telemetry **Expert** dashboard — plus full unattended CLI/CI automation (`--yes`, `--dry-run`, `--json`, `--export-report`).
- **Built for Reliability:** Atomic config & state writes (no corruption on `Ctrl+C`/power loss), non-destructive provider merging (preserves your custom cloud providers like NVIDIA NIM / OpenAI / Anthropic in `opencode.json`, `~/.pi/agent/models.json`, and `~/.dsh/cordis.patch.yml`), automatic backup rotation (keeps 5 latest), automatic download retry & SHA256 verification when published, atomic rollback on `llama.cpp` updates, persistent on-disk staging (never hits Linux `/tmp` RAM-disk limits), Zip-Slip-safe archive extraction, and `--no-remote-installers` supply-chain opt-out.
- **Automatic Memory Cleanup:** Automatically frees your GPU/RAM seconds after you close OpenCode, Oppi (`pi` / `pi-gui`), or DeepSeek Harness (`dsh` / Desktop) across Linux, macOS, and Windows (including Node/Electron-wrapped CLIs).
- **Zero Python Dependencies:** Single-file Python 3.8+ standard-library tool — nothing extra to `pip install`.

---

## Choose Your Track

| Who You Are | Recommended Path |
| :--- | :--- |
| **New to Local AI (Beginner)** | Double-click your OS launcher below -> press **`1`** -> press **Enter** for **1-Click Express Setup**. Press **`m`** -> **`1`** for the simplified Beginner dashboard or **`h`** for the plain-English glossary. |
| **Software Developer (Standard)** | Run `--express --harnesses all --ui both` to wire OpenCode, Oppi, and DeepSeek Harness side by side, then use `--status`, `--sync`, `--unload`, `--update`, and `--doctor` from your terminal. |
| **Power User / Sysadmin / CI (Expert)** | Use `--mode expert` for live binary paths, multi-GPU inventory, and RSS telemetry; use `--express --yes --dry-run --backend both --ctx 65536 --kv q8_0 --json` for reproducible scripting; export sanitized snapshots via `--export-report`. |

---

## Quick Start (3 Easy Steps)

### Step 1 — Download this folder
Click the green **`<> Code`** button at the top of this page and choose **Download ZIP** (then unzip it), **or** open a terminal and run:
```bash
git clone https://github.com/weronedatabase-tech/Install-AI-Stack.git
cd Install-AI-Stack
```

### Step 2 — Launch the Manager
| Your Operating System | Easiest Way (Double-Click / 1-Line) |
| :--- | :--- |
| **Windows 10 / 11** | Double-click **`Start-AI-Stack-Manager.bat`** *(automatically checks for Python and offers to install it for you if missing!)* |
| **macOS (Apple Silicon & Intel)** | Double-click **`Start-AI-Stack-Manager.command`** *(if macOS asks for permission, right-click -> Open)* |
| **Linux** | Open a terminal in this folder and run **`./start-ai-stack-manager.sh`** *(or `python3 ai_stack_manager.py`)* |

> **Prefer a 1-line download without cloning?**
> - **macOS / Linux:** `curl -fsSL https://raw.githubusercontent.com/weronedatabase-tech/Install-AI-Stack/main/ai_stack_manager.py -o ai_stack_manager.py && python3 ai_stack_manager.py`
> - **Windows (PowerShell):** `Invoke-WebRequest -Uri "https://raw.githubusercontent.com/weronedatabase-tech/Install-AI-Stack/main/ai_stack_manager.py" -OutFile "ai_stack_manager.py"; python .\ai_stack_manager.py`

### Step 3 — Press `1` for Express Setup
1. Choose **Option `1` (Quick Setup / Install AI Stack)**.
2. Press **Enter** to pick **Express Setup [Recommended for Beginners]**.
3. Pick your coding harness(es) — **OpenCode**, **Oppi**, **DeepSeek Harness**, or **4 (All 3 together)** — and choose **Both Desktop GUI + Terminal CLI** (or GUI-only / CLI-only, globally or per harness). The manager automatically installs & wires:
   - **OpenCode** (OpenCode Desktop GUI + terminal CLI `opencode`) — `~/.config/opencode/opencode.json`
   - **Oppi** (`pi-gui` Desktop GUI + Pi CLI `pi` + Hugging Face `git:github.com/huggingface/oppi`) — `~/.pi/agent/models.json` & `settings.json`
   - **DeepSeek Harness** (DeepSeek Harness Desktop GUI / Web UI launcher + `@deepseek-ai/dsh` CLI) — `~/.dsh/cordis.patch.yml` & `~/.dsh/.env`
   - **Ollama + llama.cpp** (the behind-the-scenes AI engines tuned for your exact GPU/CPU)
   - **Starter AI Models** matched to your PC's memory (with automatic disk-space checking)
   - **Automatic Memory Cleanup** so RAM/VRAM is freed whenever you close OpenCode, Oppi, or DeepSeek Harness

### How to Start Using Your AI After Setup
- **OpenCode:** Launch **OpenCode Desktop** from your Start Menu / Applications / App Launcher, or run `opencode` in any project folder (type `/models` to switch models).
- **Oppi (Pi + HF Oppi):** Launch **Oppi (`pi-gui`)** from your app menu / Applications, or open any project folder in a terminal and type `pi` (`Ctrl+L` or `/model` to switch local models).
- **DeepSeek Harness (`dsh`):** Launch **DeepSeek Harness** Desktop from your app menu / Applications, or run `dsh web` (`http://127.0.0.1:3080`), `ollama launch dsh --model <model>`, or `dsh --profile headless "<task>"`.

---

## Frequently Asked Questions (For Beginners)

- **Can I install both GUI and CLI for OpenCode, Oppi, and DeepSeek Harness together?**
  Yes! Select `4` (All 3 together) or a comma-separated combination like `1,2,3` during setup, and choose **Both GUI + CLI**, **Desktop GUI only**, **Terminal CLI only**, or customize GUI vs. CLI separately for each harness. All harnesses share your local Ollama and `llama.cpp` models with zero duplicate downloads.
- **Is it really free and private?**
  Yes! After the initial download, everything runs 100% locally on your own computer. Your code and prompts never leave your PC, and there are no subscription fees.
- **What kind of computer do I need?**
  Any PC with **8 GB of RAM or more** works! The manager inspects your PC and automatically recommends models that fit smoothly (fast compact 3B–4B models on everyday laptops, smart 12B–14B models on gaming PCs, and huge 30B–120B models on high-RAM Macs/workstations).
- **Will this slow down my PC when I'm not using AI?**
  No. The built-in **Auto-Unload** helper clears AI models out of your memory automatically a few seconds after you close OpenCode, Oppi (`pi`), or DeepSeek Harness (`dsh`).
- **Something isn't connecting — what do I do?**
  Re-open the manager and press **`8` (Fix Connection Issues)** — it automatically checks everything, repairs permissions/configs across all installed harnesses, restarts stopped engines, and runs a quick live test.
- **Can I uninstall everything cleanly if I change my mind?**
  Yes! Press **`9` (Uninstall / Remove AI Stack)** to cleanly remove individual harnesses/models or wipe the entire stack in one step.

---

## Quick CLI Shortcuts & Automation

Pass flags directly to `ai_stack_manager.py` for quick everyday actions or fully unattended scripts:

```bash
# Interactive & Beginner Modes
python3 ai_stack_manager.py --mode beginner                                # Launch calm, simplified Beginner dashboard
python3 ai_stack_manager.py --mode expert                                  # Launch full-telemetry Expert dashboard
python3 ai_stack_manager.py --express                                      # Jump straight into 1-Click Express Setup
python3 ai_stack_manager.py --express --harnesses all --ui both            # Express setup with OpenCode + Oppi + DeepSeek (GUI + CLI)

# Everyday Developer Commands
python3 ai_stack_manager.py --status                                       # Plain-English hardware & AI stack status
python3 ai_stack_manager.py --status --json                                # Machine-readable JSON status snapshot
python3 ai_stack_manager.py --sync                                         # Re-link shared models & resync all harness configs
python3 ai_stack_manager.py --unload                                       # Free all models from GPU/RAM (servers stay up)
python3 ai_stack_manager.py --update --yes                                 # Update all installed components in-place
python3 ai_stack_manager.py --doctor                                       # Run automatic connection check & repair
python3 ai_stack_manager.py --start                                        # Start configured AI engines
python3 ai_stack_manager.py --stop                                         # Stop running AI engines

# Power User / Unattended CI & Diagnostics
python3 ai_stack_manager.py --express --dry-run --harnesses all --json     # Preview full hardware plan as JSON (no changes)
python3 ai_stack_manager.py --express --yes --harnesses opencode,oppi --backend both --ctx 65536 --kv q8_0 --no-models
python3 ai_stack_manager.py --express --no-remote-installers                 # Block remote curl|sh scripts (package managers/archives only)
python3 ai_stack_manager.py --export-report                                # Save sanitized JSON diagnostics snapshot
```

---

## Table of Contents (Full Guide & Technical Reference)

1. [Interactive Menu Guide](#interactive-menu-guide)
2. [Hardware Auto-Adaptation](#hardware-auto-adaptation)
3. [Detailed Setup Notes by OS](#detailed-setup-notes-by-os)
4. [How Automatic Model Unloading Works](#how-automatic-model-unloading-works)
5. [Files, Services & Log Locations](#files-services--log-locations)
6. [Troubleshooting](#troubleshooting)
7. [Complete Function Reference (Technical)](#complete-function-reference-technical)

---

## Interactive Menu Guide

When launched, the dashboard shows your PC's rating, detected hardware, free disk space, live engine status, and a plain-English menu:

| Option | Action | What It Does |
| :---: | :--- | :--- |
| **1** | **Quick Setup / Install AI Stack** | Choose **1-Click Express Setup** or **Custom / Advanced Setup**, pick any combination of **OpenCode**, **Oppi**, and **DeepSeek Harness**, and choose **Both GUI + CLI**, **Desktop GUI only**, or **CLI only** (globally or per harness) alongside Ollama/`llama.cpp`, context size, KV cache, and starter models. |
| **2** | **Check for Updates / Add a Harness** | Safely updates the entire stack or installs/updates any single component (OpenCode CLI/Desktop, Oppi CLI/`pi-gui` Desktop, DeepSeek CLI/Desktop, Ollama, `llama.cpp`, or models) in-place without duplicates. |
| **3** | **Download More AI Models** | Browse newest/trending Ollama models or Hugging Face GGUFs live, search by keyword, pull curated hardware-matched packs (with disk-space check), or pull exact tags/repos. |
| **4** | **Clean Up Duplicates & Free Disk Space** | Finds and removes duplicate binary installations, broken/incompatible links, incomplete downloads, and duplicate model weights. |
| **5** | **Refresh & Sync Models with Harnesses** | Links compatible models between Ollama and `llama-server`, refreshes configs for **OpenCode** (`opencode.json`), **Oppi** (`~/.pi/agent/models.json`), and **DeepSeek Harness** (`~/.dsh/cordis.patch.yml`), and ensures Auto-Unload is active. |
| **6** | **Start / Stop Engines & Free Memory** | Switch live between Ollama-only, `llama.cpp`-only, or Both; change default provider; **unload all models from VRAM/RAM immediately**; toggle Auto-Unload; or stop engines. |
| **7** | **PC Hardware Info & Auto-Tuning** *(all PCs)* | Shows all detected GPUs, VRAM/unified memory, active accelerator (`CUDA`/`ROCm`/`Vulkan`/`Metal`/`SYCL`/`CPU`), driver warnings, and lets you re-apply hardware-recommended settings in one click. On Linux AMD unified APUs, also manages dynamic `ttm.pages_limit` + `4 GiB` pool cap & live drain; on NVIDIA shows `nvidia-smi` telemetry; on Apple Silicon shows Metal wired memory guidance. |
| **8** | **Fix Connection Issues (Auto-Repair)** | Automatically diagnoses and repairs `ECONNREFUSED`, cleans incompatible monolithic multimodal links, fixes permissions, resyncs all harness configs, runs live smoke tests, offers hardware-safe recovery, and verifies Auto-Unload. |
| **9** | **Uninstall / Remove AI Stack** | Full wipe (`REMOVE ALL` confirmation, including all harnesses, engines, models, and optional AMD TTM revert), selective component removal checklist, or individual model deletion. |
| **m** | **Switch View (Beginner / Standard / Expert)** | Switch anytime between the calm **Beginner** dashboard, balanced **Standard** developer view, and full-telemetry **Expert** view (persisted automatically). |
| **d** | **Export Diagnostics Report (JSON)** *(Expert view)* | Saves a sanitized JSON snapshot of detected hardware, component paths, live server health, and config presence (zero secrets) for debugging or support. |
| **h** | **Beginner’s Guide & Plain-English Help** | Built-in plain-English glossary explaining OpenCode, Oppi, DeepSeek Harness, Ollama, `llama.cpp`, models, context length, and Auto-Unload. |
| **0** | **Exit** | Exits the manager cleanly (`Ctrl+C` also cancels/exits safely without tracebacks). |

---

## Hardware Auto-Adaptation

On every launch, `ai_stack_manager.py` inspects your machine and tailors package selection, server flags, context window, KV cache, and recommended model packs automatically:

| Hardware Dimension | How the Script Adapts |
| :--- | :--- |
| **Multi-GPU / Hybrid PCs** | Enumerates all real GPUs across OSes (filtering out virtual display adapters like Microsoft Basic Display, VMware, Virtio, QXL) and automatically selects the highest-capability primary accelerator (e.g., discrete NVIDIA/AMD/Intel Arc over integrated iGPU). Detects hardware changes across runs via a saved hardware fingerprint. |
| **NVIDIA GPU** (Linux / Windows) | Verified via `nvidia-smi` (including standard Windows install paths) with 64-bit Windows registry VRAM fallback. Sums multi-GPU VRAM, parses max driver CUDA version (choosing CUDA 13 vs. CUDA 12 prebuilt `llama.cpp` builds safely, plus companion `cudart` DLLs on Windows when CUDA Toolkit isn't installed), installs `ollama-cuda` / `ggml-cuda` / `llama.cpp-cuda`, enables `-ngl 999` + Flash Attention + `--fit on` (on `< 48 GiB` dGPUs), and warns if an NVIDIA PCI GPU lacks a loaded driver. |
| **AMD GPU / APU** (Linux / Windows / macOS) | Detected via GPU PCI classes (word-boundary matched), vendor-filtered DRM `0x1002`, and 64-bit Windows registry VRAM (avoiding the 4 GiB `AdapterRAM` overflow). Accurately separates discrete AMD GPUs (RX / Radeon Pro / Instinct) from AMD unified-memory APUs (even with 8–64 GiB BIOS UMA carve-outs). Uses ROCm when installed (`ollama-rocm`, `ggml-hip`, ROCm builds) or out-of-the-box Vulkan otherwise, passes `--no-mmproj-offload`, and offers dynamic Linux AMD APU `ttm.pages_limit` + `4 GiB` pool cap & live drain. |
| **Apple Silicon & Intel Macs** (macOS) | Detects exact Apple Silicon chip (`M1`/`M2`/`M3`/`M4` via `SPHardwareDataType`) as unified memory (`~75%` RAM budget) with Metal acceleration, Homebrew/native `arm64` builds, LaunchAgents, and `iogpu.wired_limit_mb` inspection/guidance. On Intel Macs, parses discrete/integrated GPU VRAM from `SPDisplaysDataType`. |
| **Intel GPU / Arc** (Linux / Windows / macOS) | Detected via vendor-filtered DRM `0x8086`, `lspci`, and 64-bit Windows registry VRAM. Distinguishes discrete Intel Arc (`A`/`B`-series) GPUs from integrated Iris/UHD/Arc iGPUs. Selects SYCL when oneAPI is installed, or out-of-the-box Vulkan (`ollama-vulkan` + `vulkan-intel`, `ggml-vulkan`/`llama.cpp-vulkan`, Vulkan prebuilts). |
| **CPU-Only / Headless / ARM64** | Falls back cleanly to `cpu` on headless servers, VMs, or non-GPU PCs (`x64` & `arm64`). Selects pure CPU builds, sets `-ngl 0`, pins `-t` to physical CPU cores, disables Flash Attention and quantized KV cache (`f16` KV cache — preventing `llama-server` V-cache crashes without Flash Attention), and recommends the Ultra-Light pack. |

### Memory-Adaptive Context & Model Pack Scaling

Context defaults and `[Recommended]` model packs use **dedicated VRAM** on discrete GPUs (ensuring fast 100% GPU inference without accidental CPU spillover or KV-cache OOMs) and **system RAM** on unified-memory or CPU-only machines:

| Effective Memory Tier | Default Context (`ctx_size`) | Default KV Cache | Recommended Model Pack |
| :--- | :---: | :---: | :--- |
| `< 6 GiB` | `4,096` | `q8_0` (GPU) / `f16` (CPU) | Ultra-Light / Edge Pack (~4.5 GB) |
| `6 – 9.9 GiB` (8 GiB VRAM / RAM) | `8,192` | `q8_0` (GPU) / `f16` (CPU) | Ultra-Light / Edge Pack (~4.5 GB) |
| `10 – 15.9 GiB` (12 GiB VRAM / 16 GiB RAM) | `16,384` | `q8_0` (GPU) / `f16` (CPU) | Starter Local Pack (~10 GB) |
| `16 – 27.9 GiB` (16–24 GiB VRAM / RAM) | `32,768` | `q8_0` (GPU) / `f16` (CPU) | Enthusiast GPU Coding Pack (~16 GB) |
| `28 – 59.9 GiB` (32–48 GiB VRAM / RAM) | `65,536` | `q8_0` (GPU) / `f16` (CPU) | Midrange Coding Pack (~36 GB) |
| `60 – 95.9 GiB` | `65,536` (`131,072` unified) | `q8_0` | High-RAM MoE Frontier Pack (~133 GB) |
| `>= 96 GiB` (`>= 110 GiB` RAM) | `131,072` | `f16` (prompted) / `q8_0` | High-RAM MoE / Flagship 120B Pack |

You can override the recommended context length during **Option 1 (Setup)** at any time.

---

## Detailed Setup Notes by OS

### Prerequisites

- **Python 3.8 or newer** (`python3 --version` or `python --version`) — the Windows & macOS launchers can help install it automatically if missing
- Internet access for downloading engines and models (after setup, inference runs 100% locally)
- Administrator / `sudo` access when installing system packages, Ollama systemd overrides, or Linux kernel TTM settings

### Linux (Terminal / Bash / Zsh)

Supported distributions: **Arch / CachyOS / Manjaro / EndeavourOS**, **Debian / Ubuntu / Pop!_OS / Mint**, **Fedora / RHEL / Rocky / Alma**, **openSUSE**, and generic Linux (`x64` & `arm64`).

```bash
git clone https://github.com/weronedatabase-tech/Install-AI-Stack.git
cd Install-AI-Stack
./start-ai-stack-manager.sh
```
*(Do **not** run the whole script with `sudo` — run as your normal user so user-level configs in `~/.config/opencode` and `systemd --user` services belong to your account. The manager prompts for `sudo` only on specific system-level steps.)*

If `opencode` or `llama-server` isn't recognized in a new terminal, add this to `~/.bashrc` or `~/.zshrc`:
```bash
export PATH="$HOME/.opencode/bin:$HOME/.local/bin:$PATH"
```

### macOS (Apple Silicon & Intel)

Supported hardware: **Apple Silicon (`M1`/`M2`/`M3`/`M4` — `arm64`)** and **Intel Macs (`x64`)**.

- Double-click **`Start-AI-Stack-Manager.command`** in Finder, or run:
  ```zsh
  git clone https://github.com/weronedatabase-tech/Install-AI-Stack.git
  cd Install-AI-Stack
  python3 ai_stack_manager.py
  ```
- Background services use macOS LaunchAgents (`~/Library/LaunchAgents/com.opencode.llama-server.plist` and `com.opencode.model-reaper.plist`).

### Windows 10 / 11 (x64 & ARM64)

- Double-click **`Start-AI-Stack-Manager.bat`**, or run in PowerShell:
  ```powershell
  git clone https://github.com/weronedatabase-tech/Install-AI-Stack.git
  Set-Location Install-AI-Stack
  python .\ai_stack_manager.py
  ```
- Open a **new** terminal window after Setup finishes so updated User `PATH` entries take effect.
- On NVIDIA PCs without CUDA Toolkit installed, the manager automatically downloads the matching `cudart` runtime DLLs alongside `llama-server.exe`.
- The auto-unload watcher registers a silent Startup launcher at `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\opencode-model-reaper.vbs`.

---

## How Automatic Model Unloading Works

By default, Ollama keeps models pinned in VRAM/RAM after a session ends (`OLLAMA_KEEP_ALIVE`), and `llama-server` router mode keeps the last loaded model resident indefinitely. Setting `OLLAMA_KEEP_ALIVE=0` alone hurts performance because it reloads the model between every prompt during an active session.

Instead, `ai_stack_manager.py` solves this cleanly in two layers:

1. **Shorter Idle Fallback (`OLLAMA_KEEP_ALIVE=5m`):** Models stay warm during active coding sessions while never lingering for 15+ minutes if left idle.
2. **Lightweight Harness Exit Watcher (`~/.config/opencode/unload-on-exit.py`):**
   - Polls every 2 seconds (reads Linux `/proc` directly with zero subprocesses; `ps` on macOS; `tasklist` on Windows).
   - Tracks interactive sessions across **OpenCode** (`opencode`, `opencode-cli`, `opencode-desktop`, `OpenCode.app`, `OpenCode.exe`), **Oppi / Pi** (`pi`, `pi-gui`, `pi-coding-agent`, `huggingface/oppi`), and **DeepSeek Harness** (`dsh`, `deepseek-harness-desktop`, `dsh-desktop`, `@deepseek-ai/dsh`, `deepseek-harness`), while **ignoring** persistent headless daemons like `opencode serve --service` and the watcher itself.
   - When the last interactive harness session exits (plus a 3-second debounce grace period), it immediately sends:
     - **Ollama:** `POST /api/generate` with `keep_alive: 0` (with fallbacks to `/api/chat`, `/api/embed`, and `ollama stop`).
     - **`llama-server`:** `POST /models/unload` for every `"loaded"` model reported by `GET /models` (with automatic clean service restart fallback if an older build still holds `> 512 MiB` RSS).
   - Both server daemons stay listening on `:11434` and `:8080` at near-zero memory usage so your next harness session starts without `ECONNREFUSED`.

---

## Complete Function Reference (Technical)

<details>
<summary>Click to expand the technical breakdown of every subsystem in <code>ai_stack_manager.py</code></summary>

Below is a technical breakdown of the core functions in `ai_stack_manager.py`, grouped by subsystem.

### 1. State, Paths & Hardware Detection

| Function | How It Works |
| :--- | :--- |
| `load_state(default_ctx, default_kv)` | Loads `~/.config/opencode/.stack_manager.json` and merges it onto hardware-adaptive default settings (`backend`, `default_provider`, `ui`, `ctx_size`, `kv_type`, `local_only`, `auto_unload_on_exit`, `ollama_keep_alive`). |
| `save_state(state)` | Persists the current stack configuration dictionary as formatted JSON to `~/.config/opencode/.stack_manager.json`. |
| `detect_os()` | Identifies OS (`linux`, `darwin`, `windows`), normalized CPU architecture (`x64`, `arm64`), and on Linux parses `/etc/os-release` to classify the distro and package-manager family (`arch`, `debian`, `redhat`, `suse`, `generic`). |
| `get_ram_gb()` | Reads total physical memory in GiB using `/proc/meminfo` (Linux), `sysctl -n hw.memsize` (macOS), or `GlobalMemoryStatusEx` via `ctypes` (Windows). |
| `get_llama_models_dir()` | Returns the canonical shared `llama.cpp` models directory (`%LOCALAPPDATA%\llama-models` on Windows, `~/llama-models` on Linux/macOS). |
| `get_free_disk_gb()` | Uses `shutil.disk_usage()` on the models directory (or home directory if not yet created) to return available disk space in GiB. |
| `detect_gpu_vendor(sys_info)` | Detects the primary GPU accelerator (`apple_silicon`, `nvidia`, `amd`, `intel`, or `cpu`). On Linux, checks `nvidia-smi -L`, filters `lspci` strictly to GPU/graphics/accelerator PCI lines (preventing false AMD detection from Ryzen CPUs), and falls back to `/sys/class/drm/card*/device/vendor`. On macOS, detects Apple Silicon or parses `system_profiler SPDisplaysDataType`. On Windows, queries `nvidia-smi` and `Win32_VideoController`. |
| `detect_hardware_profile(sys_info, ram_gb, gpu_vendor)` | Builds a detailed hardware profile dictionary (`cpu_threads`, `vram_gb`, `is_unified`, `has_rocm`, `effective_mem_gb`, `gpu_label`) by querying `nvidia-smi`, Linux DRM `mem_info_vram_total`, `/opt/rocm` & `rocminfo`, or Windows `Win32_VideoController`. |
| `recommend_hardware_defaults(ram_gb, gpu_vendor, hw_profile)` | Computes safe default `ctx_size` (`8192` to `131072`) and `kv_type` (`q8_0`, or optional `f16` on `>= 110 GiB` unified/VRAM machines) based on dedicated VRAM (for dGPUs) or system RAM (for unified/CPU machines). |
| `get_amd_ttm_target_gib(ram_gb)` | Computes the dynamic Linux AMD GTT/TTM memory unlock target (`104 GiB` on `>= 118 GiB` systems, otherwise `max(8, int(ram_gb * 0.85))` GiB). |

---

### 2. Shell, Prompt & HTTP Utilities

| Function | How It Works |
| :--- | :--- |
| `run_cmd(cmd, check)` | Prints and executes an argument list via `subprocess.run`; raises `RuntimeError` if `check=True` and exit code is non-zero. |
| `run_shell(script, check)` | Prints and executes a shell command string (used for official installer pipelines such as `curl ... \| sh`). |
| `run_capture(cmd, timeout)` | Runs a command silently with `CREATE_NO_WINDOW` on Windows and returns stripped stdout (or `""` on error/timeout). |
| `prompt_yes_no(prompt, default)` | Standardizes interactive `[Y/n]` / `[y/N]` confirmation prompts across all menus. |
| `http_get_json(url, timeout)` | Sends an HTTP GET request with the custom `User-Agent` and `Accept: application/json` headers and parses the JSON response. |
| `http_get_text(url, timeout)` | Sends an HTTP GET request and returns the UTF-8 response body as text. |
| `download_file_resume(url, dest, expected_size)` | Downloads large binaries or multi-GB GGUF weights with HTTP `Range` resume support, `416` recovery, and live GiB/MB progress output. |
| `_http_post_json(url, payload, timeout)` | Sends a JSON `POST` request to local engine APIs (Ollama / `llama-server`) and returns `(success_bool, response_body)`. |

---

### 3. Component Detection, Deduplication & Safe Removal

| Function | How It Works |
| :--- | :--- |
| `find_all_executables(names, extra_paths)` | Searches `PATH` (`which -a` on Unix, `where.exe` on Windows) plus known fallback paths, deduplicating symlinks by resolved real path. |
| `classify_install_source(path, pkg_name, sys_info)` | Determines how a binary was installed (`pacman`, `apt/dpkg`, `rpm`, `brew`, `winget-or-installer`, `curl-opencode`, `npm`, `scoop`, `local-user`, `localappdata`, `app-bundle`, or `manual-or-curl`). |
| `detect_component_installs(sys_info)` | Scans the entire system for all installations of `opencode_cli`, `opencode_desktop`, `ollama`, and `llamacpp`, returning OS-scoped lists with paths and install sources. |
| `_is_safe_remove_path(p)` | Safety guardrail that refuses to delete filesystem roots, `/usr`, `/etc`, `/var`, `/home`, `C:\Windows`, or the user's home directory itself. |
| `_safe_remove_path(p, require_sudo_if_needed)` | Safely deletes a file, symlink, or directory tree after `_is_safe_remove_path()` validation, escalating to `sudo rm -rf` on Unix only if `PermissionError` occurs. |
| `remove_component_installation(comp_name, item, sys_info)` | Removes a single component installation using the matching package manager (`pacman -Rns`, `apt-get remove`, `dnf`/`rpm`, `brew uninstall`, `winget uninstall`, `npm uninstall -g`, `scoop uninstall`) or direct file/bundle removal. |
| `cleanup_duplicate_component(name, installs, sys_info)` | Prompts the user when multiple copies of a component are detected, lets them pick which copy to keep, and removes the duplicate copies via `remove_component_installation()`. |
| `get_tool_version(cmd, installs)` | Runs `<tool> --version` (injecting bundled `LD_LIBRARY_PATH` when probing user-local `llama-server` builds) and returns a concise version string for the status dashboard. |

---

### 4. Ollama Service & Environment Management

| Function | How It Works |
| :--- | :--- |
| `ollama_api_up()` | Probes `GET http://127.0.0.1:11434/api/tags` with a short timeout to verify Ollama is alive and responsive. |
| `ensure_ollama_running(sys_info)` | Starts Ollama via `systemctl` (Linux), `open -a Ollama` / `ollama serve` (macOS), or detached `ollama serve` (Windows), polling up to 15 seconds until the API responds. |
| `get_configured_ollama_keep_alive(sys_info)` | Reads the currently configured `OLLAMA_KEEP_ALIVE` value from `/etc/systemd/system/ollama.service.d/override.conf` (Linux), `launchctl getenv` (macOS), or user environment (Windows). |
| `configure_ollama_env(sys_info, gpu_vendor, ctx_size, kv_type, keep_alive)` | Applies `OLLAMA_CONTEXT_LENGTH`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE`, `OLLAMA_KEEP_ALIVE` (default `5m`), `OLLAMA_MAX_LOADED_MODELS=1`, plus `OLLAMA_VULKAN=1` and `OLLAMA_IGPU_ENABLE=1` on AMD. Writes a systemd drop-in with `UMask=0022` on Linux (so `llama-server` can read Ollama blobs), `launchctl setenv` on macOS, or `setx` on Windows. |
| `install_or_update_ollama(sys_info, gpu_vendor, existing, ctx_size, kv_type, keep_alive)` | Installs or updates Ollama in-place via `pacman` (including `ollama-vulkan` or `ollama-cuda` on Arch), official `install.sh` (other Linux), Homebrew / `Ollama-darwin.zip` (macOS), or `winget` / `OllamaSetup.exe` (Windows), then calls `configure_ollama_env()`. |
| `stop_ollama(sys_info)` | Cleanly disables/stops `ollama.socket` and `ollama.service` (Linux) or terminates Ollama processes (macOS/Windows) and waits for `:11434` to close. |

---

### 5. llama.cpp (`llama-server`) Installation & Startup

| Function | How It Works |
| :--- | :--- |
| `llama_server_up()` | Probes `http://127.0.0.1:8080/v1/models` and `/health` to verify `llama-server` is listening and healthy. |
| `fetch_latest_llamacpp_release_with_assets()` | Queries the GitHub Releases API for `ggml-org/llama.cpp` and selects the newest release containing downloadable prebuilt archives. |
| `add_windows_user_path(bin_dir)` | Appends a directory (such as `%LOCALAPPDATA%\llama.cpp`) to the Windows User `Path` environment variable if not already present. |
| `install_or_update_llamacpp(sys_info, gpu_vendor, existing, hw_profile)` | Installs or updates `llama.cpp` in-place: Arch uses `pacman` with hardware-matched backend (`ggml-hip`/`ggml-vulkan`, `ggml-cuda`, `ggml-sycl`/`ggml-vulkan`, or `ggml-blas`); macOS uses `brew`; Windows tries `winget`; universal fallback downloads the exact OS/arch/GPU prebuilt archive (ROCm only if ROCm is installed, Vulkan for AMD/Intel, CUDA for NVIDIA, pure CPU archive for CPU-only) into `~/.local/opt/llama.cpp` or `%LOCALAPPDATA%\llama.cpp`. |
| `_find_bundled_llama_lib_dir(llama_bin)` | Checks whether `libllama*.so*` or `libggml*.so*` live alongside the resolved `llama-server` binary so `LD_LIBRARY_PATH` can be injected automatically. |
| `_probe_llama_server_flags(llama_bin)` | Runs `llama-server --help` and inspects supported flags (`--models-dir`, `--models-max`, `--flash-attn on` vs. bare `--flash-attn`, `--cache-type-k/v`, `--jinja`, `--no-mmproj-offload`, `-ngl`) so version differences never cause silent crash loops. |
| `_build_llama_server_args(llama_bin, mdir, ctx_size, kv_type, gpu_vendor, safe_mode)` | Builds the launch command dynamically: uses router mode (`--models-dir` + `--models-max 1`) with single-model fallback on legacy builds, sets `-ngl 0` on CPU-only or `-ngl 99` on GPU systems, applies KV quantization and Flash Attention (GPU), and adds `--no-mmproj-offload` on AMD or Safe Mode. |
| `_verify_llama_models_readable(mdir)` | Scans all `.gguf` files/symlinks under `llama-models/` for broken symlinks or `EACCES` permission denials, automatically running `ensure_linux_ollama_store_readable()` to fix blob permissions when needed. |
| `_print_llama_server_recent_logs(sys_info, lines)` | Prints and returns the most recent lines from `journalctl --user -u llama-server` (Linux) or `~/.config/opencode/llama-server.log` for diagnostics. |
| `_check_port_in_use(host, port)` | Performs a raw TCP connect check to distinguish between a closed port and a port occupied by another non-`llama-server` service. |
| `configure_and_start_llama_server(sys_info, existing, ctx_size, kv_type, gpu_vendor, safe_mode)` | Validates readable models, builds CLI arguments, writes & starts a `systemd --user` unit (Linux, with detached fallback), LaunchAgent plist (macOS), or `start-llama-server.ps1` + hidden process (Windows), waits up to 15s for `:8080`, and offers Safe Mode retry on failure. |
| `stop_llama_server(sys_info)` | Stops and disables `llama-server` via `systemctl --user` (Linux), `launchctl unload` (macOS), or `taskkill` (Windows) and waits for `:8080` to close. |

---

### 6. Connection Diagnostics, Smoke Tests & Auto-Repair

| Function | How It Works |
| :--- | :--- |
| `test_chat_endpoint_inference(base_url, model_id, api_key, timeout)` | Sends a minimal OpenAI-compatible `POST /chat/completions` (`"Reply with only the number 15."`, `max_tokens=16`) to verify end-to-end model loading and inference. |
| `test_llama_server_inference(model_id, timeout)` | Wrapper around `test_chat_endpoint_inference()` targeting `http://127.0.0.1:8080/v1`. |
| `test_ollama_inference(model_id, timeout)` | Wrapper around `test_chat_endpoint_inference()` targeting `http://127.0.0.1:11434/v1`. |
| `diagnose_and_repair_connection(sys_info, gpu_vendor, installs, state)` | Full Option 8 auto-repair pipeline: inspects `opencode.json`, starts downed engines, purges incompatible monolithic multimodal GGUF symlinks, resyncs live model IDs, runs interactive smoke tests, classifies loader errors (`wrong number of tensors`, `unknown model architecture`, OOM/ROCm crashes) with targeted recovery options, ensures the Auto-Unload watcher is running, checks `OLLAMA_KEEP_ALIVE`, and offers to unload models currently pinned in memory. |

---

### 7. Model Memory Unloading & OpenCode Exit Watcher

| Function | How It Works |
| :--- | :--- |
| `get_loaded_ollama_models()` | Queries Ollama's `GET /api/ps` and returns the list of models currently resident in VRAM/RAM. |
| `get_loaded_llamacpp_models()` | Queries `llama-server`'s `GET /models` and returns all model IDs whose `status` is `"loaded"` or `"loading"`. |
| `_get_llama_server_total_rss_mib()` | Sums `VmRSS` across all `llama-server` processes (router + worker children) from `/proc/<pid>/status` on Linux to detect residual memory usage. |
| `unload_ollama_models()` | Immediately unloads all active Ollama models via `POST /api/generate` (`keep_alive: 0`), falling back to `/api/chat`, `/api/embed` (for embedding models), and `ollama stop <name>`. |
| `unload_llamacpp_models(sys_info, gpu_vendor, installs, state)` | Calls `POST /models/unload` for every loaded model in `llama-server`; if unloading is unsupported or memory remains > 512 MiB RSS, cleanly restarts `llama-server` so VRAM/RAM drops to idle while `:8080` stays open. |
| `unload_all_loaded_models(sys_info, gpu_vendor, installs, state)` | Orchestrates immediate unloading across both Ollama and `llama-server` and prints freed models (plus `free -h` on Linux). |
| `_build_reaper_script_source()` | Generates the standalone, stdlib-only Python source code for `~/.config/opencode/unload-on-exit.py` (including OS-specific process scanners, interactive-vs-daemon filtering, 3-second exit debounce, HTTP unload routines, and log rotation). |
| `opencode_reaper_running(sys_info)` | Checks whether the Auto-Unload watcher is active via `systemctl --user is-active` / `/proc` (Linux), `launchctl list` / `ps` (macOS), or `Win32_Process` (Windows). |
| `stop_and_remove_opencode_reaper(sys_info, delete_files)` | Stops the watcher service/process and optionally deletes its systemd unit / LaunchAgent plist / Windows Startup `.vbs`, `unload-on-exit.py`, and `model-reaper.log`. |
| `install_and_start_opencode_reaper(sys_info)` | Writes `~/.config/opencode/unload-on-exit.py` (`chmod 0755`) and registers + starts it as `opencode-model-reaper.service` (Linux systemd `--user`, or detached fallback), `com.opencode.model-reaper` LaunchAgent (macOS), or a hidden `pythonw.exe` process + Startup `.vbs` (Windows). |

---

### 8. OpenCode CLI, Desktop GUI & v2 Config Sync

| Function | How It Works |
| :--- | :--- |
| `fetch_latest_opencode_release()` | Fetches the latest `anomalyco/opencode` release metadata from GitHub. |
| `install_or_update_opencode_cli(sys_info, existing)` | Installs or updates OpenCode CLI in-place using its existing source (`pacman`, `brew`, `npm`, `scoop`, `winget`, or the official `opencode.ai/install` script / GitHub release archive). |
| `install_or_update_opencode_desktop(sys_info, existing)` | Installs or updates OpenCode Desktop GUI in-place via `brew --cask`, `winget`, Linux `.deb`/`.rpm`/`.AppImage` (writing a `.desktop` launcher), macOS `.dmg`, or Windows `.exe` installer. |
| `sync_opencode_v2_config(backend, ctx_limit, local_only, default_provider)` | Discovers live model IDs from running Ollama and `llama-server` instances, backs up any existing `~/.config/opencode/opencode.json`, writes a clean OpenCode v2 provider/model configuration (using `@ai-sdk/openai-compatible` endpoints), optionally disables cloud models (`local_only`), and returns `(chosen_provider, chosen_model)`. |

---

### 9. GGUF Validation, Zero-Copy Model Sharing & Downloads

| Function | How It Works |
| :--- | :--- |
| `_safe_ollama_chmod_target(path)` | Constrains Linux permission fixes strictly to the Ollama root directory (never touching `/var/lib` or `/usr/share`). |
| `find_ollama_model_stores(prompt_fix_permissions)` | Locates all active Ollama `models/` directories (`OLLAMA_MODELS`, `~/.ollama/models`, `/usr/share/ollama/.ollama/models`, `/var/lib/ollama/.ollama/models`, etc.) and handles permission checks on Linux. |
| `ensure_linux_ollama_store_readable(store)` | Grants read/traverse (`a+rX`) on an Ollama store on Linux so user-level `llama-server` can read zero-copy symlinked blobs without `EACCES`. |
| `is_gguf_file(path)` | Checks the 4-byte `GGUF` magic header to verify a file or blob is a valid GGUF weight file. |
| `inspect_gguf_for_llamacpp_compat(path)` | Pure-Python GGUF v2/v3 header and tensor-table parser (reads only metadata, never loads weights into RAM). Detects Ollama monolithic multimodal GGUF blobs containing embedded vision/audio tensors (`vision.*`, `mm.*`, `v.*`, `audio.*`) alongside language tensors so `llama-server` never crashes with tensor-count mismatch errors. |
| `create_zero_copy_link(src, dst)` | Creates a symlink (or NTFS hardlink fallback on Windows when symlink privileges are restricted) from an existing weight file to a shared destination without duplicating gigabytes on disk. |
| `scan_ollama_manifests(store)` | Parses Ollama's `manifests/` JSON trees to map each installed `model:tag` to its weight blob digest (`application/vnd.ollama.image.model`) and optional projector blob (`application/vnd.ollama.image.projector`). |
| `sync_shared_models_between_engines(backend)` | Bidirectional zero-copy sync: links compatible Ollama GGUF blobs into `llama-models/`, removes dangling or incompatible monolithic multimodal symlinks, and registers standalone `llama-models/` GGUFs (including multi-shard & `mmproj` pairs) into Ollama via `ollama create`. |
| `audit_and_cleanup_duplicates(sys_info, backend)` | Audits all four stack components for duplicate binaries, cleans up broken/incompatible symlinks, detects standalone GGUFs in `llama-models/` that duplicate existing Ollama blobs (converting them to zero-copy links), and reports reclaimed space. |
| `get_installed_ollama_models()` | Queries Ollama's `/api/tags` (falling back to `ollama list`) to return all locally installed model tags. |
| `get_installed_llamacpp_models()` | Queries `llama-server`'s `/v1/models` (falling back to scanning `llama-models/` on disk) to return available model IDs. |
| `fetch_hf_repo_files(repo)` | Queries the Hugging Face API (`siblings` / tree endpoint) to list `.gguf` files and sizes in a repository. |
| `download_and_link_model(sys_info, backend, ollama_tag, hf_repo, hf_quant, alias)` | Downloads a model once—via `ollama pull` when Ollama is enabled (then symlinking compatible blobs to `llama-models/`), or via resumable Hugging Face GGUF download (including multi-shard & `mmproj` files) when using `llama.cpp` or HF directly (and registering into Ollama if `backend == "both"`). |

---

### 10. Linux AMD Unified Memory (TTM) Tuning

| Function | How It Works |
| :--- | :--- |
| `get_current_ttm_pages()` | Reads live `/sys/module/ttm/parameters/pages_limit` (in 4 KiB pages) on Linux. |
| `get_current_ttm_pool_pages()` | Reads live `/sys/module/ttm/parameters/page_pool_size` (in 4 KiB pages) on Linux. |
| `_pages_to_gib(pages)` | Converts 4 KiB kernel page counts into human-readable GiB strings. |
| `_strip_comments(text)` | Removes `#` comment lines before parsing `/etc/modprobe.d` and bootloader configs. |
| `_inspect_ttm_persistent_configs(target_pages, target_pool_pages, target_mib)` | Audits `/etc/modprobe.d/ttm-amdgpu.conf`, `/etc/sdboot-manage.conf`, `/etc/default/limine`, and `/etc/default/grub` to detect missing unlocks or oversized `page_pool_size` settings that hoard RAM. |
| `_update_bootloader_kparams(raw_txt, key_pattern, append_line, kparams)` | Safely strips old `ttm.*` / `amdgpu.gttsize` parameters and injects updated values without corrupting bootloader quotes. |
| `_strip_bootloader_ttm_kparams(raw_txt)` | Cleanly removes all `ttm.pages_limit`, `ttm.page_pool_size`, and `amdgpu.gttsize` kernel parameters from bootloader config files during revert/uninstall. |
| `_has_linux_amd_ttm_tweaks()` | Returns `True` if `/etc/modprobe.d/ttm-amdgpu.conf` or any bootloader config currently contains TTM/amdgpu overrides. |
| `revert_linux_amd_ttm_config()` | Deletes `/etc/modprobe.d/ttm-amdgpu.conf`, strips TTM params from systemd-boot / Limine / GRUB (saving timestamped backups), regenerates bootloader configs, and rebuilds initramfs (`mkinitcpio`, `update-initramfs`, or `dracut`). |
| `_write_root_file_with_backup(dest, content, ts)` | Saves a timestamped `.bak.<ts>` backup and writes updated root-owned config files atomically via a temporary file and `sudo cp`. |
| `show_linux_amd_ttm_diagnostics()` | Prints `free -h` and `/sys/kernel/debug/ttm/page_pool` (or `/proc/meminfo` fallback if debugfs is unavailable). |
| `cap_and_drain_linux_amd_ttm_pool(target_pool_pages)` | Writes the `4 GiB` (`1048576` pages) cap to `/sys/module/ttm/parameters/page_pool_size` and loops `/sys/kernel/debug/ttm/page_pool_shrink` to release parked GPU memory back to `MemFree` without rebooting. |
| `configure_linux_amd_ttm_104gb(ram_gb, from_setup)` | Full interactive Option 7 workflow: compares live and persistent TTM limits against dynamic hardware targets (`get_amd_ttm_target_gib()`), drains oversized live pools immediately, updates `/etc/modprobe.d/ttm-amdgpu.conf` + bootloader + initramfs, or offers maintenance diagnostics and revert. |

---

### 11. Live Catalogs, Interactive Menus & Uninstaller

| Function | How It Works |
| :--- | :--- |
| `fetch_latest_ollama_models_live(query, sort_by)` | Queries `ollamadb.dev` (with HTML fallback to `ollama.com/search`) to display live newest/trending Ollama models. |
| `fetch_hf_gguf_repos(query, sort)` | Queries the Hugging Face Models API filtered by `gguf` sorted by trending score or last-modified date. |
| `get_curated_packs(ram_gb, backend, hw_profile)` | Builds hardware-matched model packs from 8 GiB Ultra-Light up to 120B Flagship tiers and dynamically tags `[Recommended]` on the pack that best fits the machine's memory budget. |
| `menu_install_stack(sys_info, ram_gb, gpu_vendor, state, hw_profile)` | Option 1 wizard: configures engines, UI, hardware-recommended context/KV cache, Auto-Unload watcher, optional AMD TTM unlock, curated model downloads, shared model linking, and `opencode.json`. |
| `menu_switch_engine(sys_info, gpu_vendor, installs, state)` | Option 6 service manager: live engine switching (Ollama-only, `llama.cpp`-only, Both), default provider switching, immediate model unloading, Auto-Unload toggle + Ollama keep-alive tuning, and stopping both engines. |
| `menu_update_stack(sys_info, gpu_vendor, state)` | Option 2 in-place updater for the full stack or individual components/models. |
| `menu_download_models(sys_info, ram_gb, gpu_vendor, state, hw_profile)` | Option 3 live model browser, search, curated packs, and direct tag/HF repo puller with automatic post-download syncing. |
| `_dir_size_bytes(path, count_symlinks)` | Recursively calculates directory size on disk (ignoring symlinks by default so zero-copy links aren't double-counted). |
| `_format_bytes(num_bytes)` | Formats byte counts into human-readable `B` / `KiB` / `MiB` / `GiB` / `TiB` strings. |
| `_get_opencode_data_dirs(sys_info)` | Returns all OS-specific OpenCode config, session, data, and cache directories (`~/.config/opencode`, `~/.local/share/opencode`, `~/.cache/opencode`, macOS `Application Support`, Windows `%APPDATA%`/`%LOCALAPPDATA%`). |
| `_get_all_ollama_storage_roots(sys_info)` | Discovers and deduplicates all Ollama data/model storage roots on disk, collapsing nested child paths under their parent root. |
| `uninstall_ollama_component(sys_info, installs)` | Stops Ollama and removes binaries, packages, systemd units/overrides, `launchctl` env vars, or Windows user env vars (preserving model blobs unless model removal is selected). |
| `uninstall_llamacpp_component(sys_info, installs)` | Stops `llama-server`, removes systemd/LaunchAgent/PowerShell service files, logs, packages, and `~/.local/opt/llama.cpp` or `%LOCALAPPDATA%\llama.cpp`. |
| `uninstall_opencode_cli_component(sys_info, installs)` | Removes all detected OpenCode CLI installations and `~/.opencode`. |
| `uninstall_opencode_desktop_component(sys_info, installs)` | Removes all detected OpenCode Desktop GUI installations and Linux `.desktop` entries. |
| `remove_ollama_model_stores(sys_info)` | Stops Ollama and deletes all discovered Ollama model blob/manifest directories. |
| `remove_llama_models_dir()` | Deletes `llama-models/` (standalone GGUFs and symlinks) and cleans any interrupted `dl-*` temp folders. |
| `remove_opencode_configs_and_cache(sys_info, state)` | Stops and removes the Auto-Unload watcher, deletes all OpenCode configs/caches/state directories, and resets in-memory state. |
| `menu_remove_specific_models(sys_info, gpu_vendor, state)` | Lists individual Ollama models and standalone `llama-models/` folders for selective deletion, then re-links remaining models and resyncs `opencode.json`. |
| `menu_uninstall_stack(sys_info, gpu_vendor, state)` | Option 9 uninstaller offering Full Stack Wipe (`REMOVE ALL`), a Selective Component Checklist (with automatic post-removal reconciliation), and Specific Model Removal. |
| `main()` | Entry point: parses CLI flags (`--express`, `--status`, `--doctor`, `--start`, `--stop`, `--version`), detects OS, RAM, multi-GPU hardware profile, and recommended defaults, then runs the live dashboard and interactive menu loop. |

</details>

---

## Files, Services & Log Locations

| Purpose | Linux | macOS | Windows |
| :--- | :--- | :--- | :--- |
| **OpenCode Config** | `~/.config/opencode/opencode.json` | `~/.config/opencode/opencode.json` | `%USERPROFILE%\.config\opencode\opencode.json` |
| **Oppi (Pi) Config** | `~/.pi/agent/models.json` & `settings.json` | `~/.pi/agent/models.json` & `settings.json` | `%USERPROFILE%\.pi\agent\models.json` & `settings.json` |
| **DeepSeek Harness Config** | `~/.dsh/cordis.patch.yml` & `.env` | `~/.dsh/cordis.patch.yml` & `.env` | `%USERPROFILE%\.dsh\cordis.patch.yml` & `.env` |
| **Manager State** | `~/.config/opencode/.stack_manager.json` | `~/.config/opencode/.stack_manager.json` | `%USERPROFILE%\.config\opencode\.stack_manager.json` |
| **Shared `llama.cpp` Models** | `~/llama-models/` | `~/llama-models/` | `%LOCALAPPDATA%\llama-models\` |
| **`llama-server` Service** | `systemctl --user status llama-server` | `~/Library/LaunchAgents/com.opencode.llama-server.plist` | `%LOCALAPPDATA%\llama-models\start-llama-server.ps1` |
| **Auto-Unload Watcher** | `systemctl --user status opencode-model-reaper` | `~/Library/LaunchAgents/com.opencode.model-reaper.plist` | `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\opencode-model-reaper.vbs` |
| **Watcher Script & Log** | `~/.config/opencode/unload-on-exit.py` & `model-reaper.log` | `~/.config/opencode/unload-on-exit.py` & `model-reaper.log` | `%USERPROFILE%\.config\opencode\unload-on-exit.py` & `model-reaper.log` |
| **Ollama Env Override** | `/etc/systemd/system/ollama.service.d/override.conf` | `launchctl getenv OLLAMA_*` | User Environment Variables (`setx`) |

---

## Troubleshooting

- **`ECONNREFUSED` inside OpenCode:** Run **Option 8 (Diagnose & Repair OpenCode Connection)** — it restarts stopped engines, checks port conflicts, repairs GGUF read permissions, and runs a live chat smoke test.
- **`done_getting_tensors: wrong number of tensors` (HTTP 500) on `llama-server`:** Some Ollama library models bundle vision/audio tensors monolithically in a single GGUF blob that `llama.cpp` cannot load directly. Run **Option 8** (or **Option 5**) to automatically remove the incompatible symlink from `llama-models/` (leaving your Ollama weights intact) and run that model via Ollama—or download its split Hugging Face GGUF via **Option 3 -> 2**.
- **Memory stays allocated after closing OpenCode:** Open **Option 6** to verify `Auto-Unload` is **ACTIVE** (press `6` to enable it and set `OLLAMA_KEEP_ALIVE` to `5m`), or press `5` to immediately unload all loaded models without stopping the servers.
- **Linux AMD APU shows high "Used RAM" even when idle:** Run **Option 7** to cap `ttm.page_pool_size` to `4 GiB` (`1048576` pages) and drain parked TTM pages live without rebooting.
