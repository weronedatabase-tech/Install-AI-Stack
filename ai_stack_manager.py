#!/usr/bin/env python3
"""
Cross-Platform AI Coding Stack Manager
Stack: OpenCode (v2 CLI / Desktop GUI), Oppi (Pi + Hugging Face Oppi), & DeepSeek Harness (dsh)
       + Ollama and/or llama.cpp (llama-server)
Features:
  - Choose one or multiple AI coding harnesses: OpenCode, Oppi (Pi + HF Oppi), and/or DeepSeek Harness (dsh)
  - Hardware-adaptive setup for any machine (8 GiB to 128+ GiB RAM; NVIDIA CUDA, AMD ROCm/Vulkan APU & dGPU, Apple Silicon Metal, Intel GPU, or CPU-only; x64 & ARM64)
  - Choose Ollama, llama.cpp, or Both (zero-duplication shared GGUF storage)
  - Cleanly switch between Ollama, llama.cpp, or Both (stops old engine, syncs models & all installed harnesses)
  - Update existing components in-place (never installs duplicate copies)
  - Detect & clean up duplicate binaries, duplicate model stores, and duplicate GGUFs
  - Live Hugging Face / Ollama model discovery + Linux AMD dynamic TTM memory unlock (with safe 4 GiB TTM page_pool_size cap & live pool drain)
  - Built-in harness / llama-server connection diagnostics, safe-mode recovery, GGUF header validation & live inference smoke test
  - Automatic model unloading from GPU/RAM when OpenCode, Oppi, or DeepSeek Harness exits (keeps engines listening with ~0 VRAM/RAM used) + manual unload anytime
  - Full or selective AI stack uninstaller (engines, harnesses, configs, downloaded models & optional AMD TTM revert)
Supports: Linux (Arch/CachyOS, Debian/Ubuntu, Fedora/RHEL, openSUSE, generic), macOS, Windows
Requires: Python 3.8+ (standard library only)
"""

import argparse
import ctypes
import datetime
import errno
import hashlib
import http.client
import json
import os
import platform
import plistlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple


APP_VERSION = "3.9"
USER_AGENT = f"AI-Stack-Manager/{APP_VERSION}"
LLAMA_PORT = 8080
LLAMA_HOST = "127.0.0.1"
OLLAMA_PORT = 11434
OLLAMA_HOST = "127.0.0.1"
OPENCODE_CONFIG_DIR = Path.home() / ".config" / "opencode"
PI_CONFIG_DIR = Path.home() / ".pi" / "agent"
OPPI_PACKAGE_SOURCE = "git:github.com/huggingface/oppi"
OPPI_GUI_REPO = "minghinmatthewlam/pi-gui"
DSH_CONFIG_DIR = Path(os.environ["DSH_HOME"]).expanduser() if os.environ.get("DSH_HOME") else (Path.home() / ".dsh")
DSH_GUI_REPO = "dsh-tauri/deepseek-harness-desktop"
VALID_HARNESSES = ("opencode", "oppi", "deepseek_harness")
VALID_UI_MODES = ("cli", "gui", "both")
VALID_EXPERIENCE_MODES = ("beginner", "standard", "expert")
EXPERIENCE_MODE_LABELS = {
    "beginner": "Beginner (Guided & Simple)",
    "standard": "Standard (Developer)",
    "expert": "Expert (Full Telemetry & Control)",
}
HARNESS_LABELS = {
    "opencode": "OpenCode (Desktop GUI + CLI)",
    "oppi": "Oppi (pi-gui Desktop + Pi CLI)",
    "deepseek_harness": "DeepSeek Harness (Desktop GUI + dsh CLI)",
}
UI_MODE_LABELS = {
    "cli": "CLI only",
    "gui": "Desktop GUI only",
    "both": "GUI + CLI",
}
STATE_FILE = OPENCODE_CONFIG_DIR / ".stack_manager.json"
LLAMA_LOG_FILE = OPENCODE_CONFIG_DIR / "llama-server.log"
REAPER_SCRIPT_FILE = OPENCODE_CONFIG_DIR / "unload-on-exit.py"
REAPER_LOG_FILE = OPENCODE_CONFIG_DIR / "model-reaper.log"
DEFAULT_OLLAMA_KEEP_ALIVE = "5m"
TTM_POOL_TARGET_GIB = 4
TTM_POOL_TARGET_PAGES = TTM_POOL_TARGET_GIB * 1024 * 256  # 1048576 pages (4 GiB)
_AUTO_YES = False
_NO_REMOTE_INSTALLERS = False


# ==============================================================================
# Friendly Terminal Styling, Pre-Flight Checks & Plain-English Helpers
# ==============================================================================

def _enable_ansi_colors() -> bool:
    if os.environ.get("NO_COLOR") is not None:
        return False
    if not sys.stdout.isatty():
        return False
    if platform.system().lower() == "windows":
        try:
            os.system("")  # Enables ANSI VT100 processing in Windows 10/11 terminals
        except Exception:
            return False
    return True


_USE_COLOR = _enable_ansi_colors()


def _c(text: str, code: str) -> str:
    if not _USE_COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


def ui_bold(text: str) -> str:
    return _c(text, "1")


def ui_dim(text: str) -> str:
    return _c(text, "2")


def ui_green(text: str) -> str:
    return _c(text, "32")


def ui_yellow(text: str) -> str:
    return _c(text, "33")


def ui_red(text: str) -> str:
    return _c(text, "31")


def ui_cyan(text: str) -> str:
    return _c(text, "36")


def get_pc_capability_summary(ram_gb: float, gpu_vendor: str, hw_profile: Dict) -> Tuple[str, str]:
    """Returns a friendly (tier_name, plain_english_description) describing what AI models this PC can run."""
    vram_gb = float(hw_profile.get("vram_gb", 0.0) or 0.0)
    is_unified = bool(hw_profile.get("is_unified", False))
    effective_gpu = gpu_vendor != "cpu" and not (
        gpu_vendor == "nvidia" and not hw_profile.get("has_cuda", True) and not hw_profile.get("has_vulkan", False)
    )
    mem = ram_gb if (is_unified or not effective_gpu or vram_gb <= 0) else vram_gb

    if not effective_gpu:
        if ram_gb >= 16:
            return "CPU Mode", "Runs private local AI on your CPU — best with fast, compact coding models."
        return "Light CPU Mode", "Runs lightweight AI models on your CPU — compact models keep your PC responsive."

    if mem >= 60:
        return "Workstation", "Excellent! Your PC can run large, frontier-grade coding AI models locally at full speed."
    if mem >= 28:
        return "High Performance", "Great! Your PC can run powerful midrange coding AI models with large memory smoothly."
    if mem >= 16:
        return "Enthusiast", "Strong GPU! Runs smart 12B–14B local coding assistants smoothly with zero cloud fees."
    if mem >= 10:
        return "Good", "Solid setup! Runs fast, everyday 9B–12B local AI coding models comfortably."
    return "Starter", "Ready for fast, compact 3B–4B local AI assistants that fit cleanly in your GPU memory."


def check_internet_connection(timeout: float = 4.0) -> bool:
    """Quick connectivity check before starting downloads/installs so offline users get a clear message."""
    for host, port in (("github.com", 443), ("ollama.com", 443), ("huggingface.co", 443)):
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def estimate_pack_size_gb(pack_label: str) -> float:
    """Extracts approximate download size in GB from a curated pack label (e.g. '(~16 GB)')."""
    m_gb = re.search(r'~(\d+(?:\.\d+)?)\s*GB', pack_label, re.I)
    if m_gb:
        return float(m_gb.group(1))
    return 0.0


def check_disk_space_for_pack(pack_label: str) -> bool:
    """Warns clearly in plain English if free disk space is lower than the selected model pack size."""
    est_gb = estimate_pack_size_gb(pack_label)
    if est_gb <= 0:
        return True
    free_gb = get_free_disk_gb()
    needed_gb = round(est_gb + 3.0, 1)  # Leave a safe 3 GiB buffer
    if free_gb < needed_gb:
        print(f"\n  {ui_yellow('[LOW DISK SPACE]')} This pack needs about {est_gb:.0f} GB (+ 3 GB buffer),")
        print(f"  but your drive currently has {free_gb} GiB free.")
        return prompt_yes_no("  Continue downloading anyway? (No lets you pick a smaller pack)", default=False)
    return True


def format_friendly_error(exc: Exception) -> str:
    """Translates raw Python exceptions into clear, plain-English guidance for non-technical users."""
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (403, 429) and "github" in str(getattr(exc, "url", "")).lower():
            return (
                "GitHub temporarily rate-limited anonymous download/release requests from this network.\n"
                "  Tip: Wait a few minutes and retry, OR set a free GITHUB_TOKEN environment variable for 5,000 req/hr.\n"
                f"  Details: HTTP {exc.code} ({exc.reason})"
            )
        return (
            f"The remote server returned an error (HTTP {exc.code}).\n"
            "  Tip: This is usually temporary — wait a moment and try again.\n"
            f"  Details: {exc}"
        )
    if isinstance(exc, urllib.error.URLError):
        return (
            "Could not reach the internet to download files.\n"
            "  Tip: Check your Wi-Fi/internet connection (or VPN/firewall) and try again.\n"
            f"  Details: {exc}"
        )
    if isinstance(exc, PermissionError):
        return (
            "Permission denied while accessing a file or system folder.\n"
            "  Tip: Re-run the option and enter your administrator/sudo password when prompted.\n"
            f"  Details: {exc}"
        )
    if isinstance(exc, OSError) and getattr(exc, "errno", None) == errno.ENOSPC:
        return (
            "Your disk ran out of free space during installation or model download.\n"
            "  Tip: Free up disk space (or use Option 4 / Option 9 -> 3 to remove unused models) and retry.\n"
            f"  Details: {exc}"
        )
    if isinstance(exc, FileNotFoundError):
        return (
            "A required program or file was not found on your system.\n"
            "  Tip: Try running Option 1 (Quick Setup) or Option 8 (Fix Connection Issues).\n"
            f"  Details: {exc}"
        )
    return str(exc)


def normalize_experience_mode(raw, default: str = "standard") -> str:
    """Normalizes an expertise mode into 'beginner', 'standard', or 'expert'."""
    tok = str(raw or "").strip().lower()
    if tok in ("beginner", "simple", "guided", "easy", "basic"):
        return "beginner"
    if tok in ("expert", "advanced", "pro", "power", "devops"):
        return "expert"
    if tok in ("standard", "normal", "dev", "developer", "intermediate"):
        return "standard"
    return default


def _atomic_write_text(dest: Path, content: str, encoding: str = "utf-8") -> None:
    """Writes text atomically via a same-directory temporary file + os.replace() to prevent corrupt configs."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as fh:
            fh.write(content)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(str(tmp_path), str(dest))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _backup_file_with_rotation(dest: Path, new_content: Optional[str] = None, keep: int = 5) -> Optional[Path]:
    """
    Creates a timestamped backup of dest only if dest exists and differs from new_content,
    then prunes older backups beyond `keep` so config directories stay clean.
    """
    if not dest.exists():
        return None
    if new_content is not None:
        try:
            if dest.read_text(encoding="utf-8", errors="ignore") == new_content:
                return None
        except Exception:
            pass
    ts = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    bak_path = dest.parent / f"{dest.name}.bak.{ts}"
    try:
        shutil.copy2(dest, bak_path)
    except Exception:
        return None
    try:
        baks = sorted(dest.parent.glob(f"{dest.name}.bak.*"), key=lambda p: p.name, reverse=True)
        for old in baks[keep:]:
            old.unlink(missing_ok=True)
    except Exception:
        pass
    return bak_path


def _safe_extract_archive(archive_path: Path, target_dir: Path) -> None:
    """Safely extracts a .zip or .tar.* archive into target_dir, guarding against path traversal (Zip Slip)."""
    target_dir.mkdir(parents=True, exist_ok=True)
    resolved_root = target_dir.resolve()

    def _assert_within_root(member_name: str) -> None:
        dest = (resolved_root / member_name).resolve()
        if dest != resolved_root and resolved_root not in dest.parents:
            raise RuntimeError(f"Blocked unsafe archive path outside target directory: {member_name!r}")

    name_low = archive_path.name.lower()
    if name_low.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            for info in zf.infolist():
                _assert_within_root(info.filename)
            zf.extractall(target_dir)
    else:
        with tarfile.open(archive_path, "r:*") as tf:
            for member in tf.getmembers():
                _assert_within_root(member.name)
            try:
                tf.extractall(target_dir, filter="data")
            except TypeError:
                # Python < 3.12 compatibility (filter parameter was added in 3.12)
                tf.extractall(target_dir)


def normalize_harnesses(raw) -> List[str]:
    """Normalizes a harness list/string into a deduplicated ordered list of valid harness keys."""
    if isinstance(raw, str):
        tokens = [t.strip().lower() for t in re.split(r"[,\s]+", raw) if t.strip()]
    elif isinstance(raw, (list, tuple, set)):
        tokens = [str(t).strip().lower() for t in raw if str(t).strip()]
    else:
        tokens = []

    alias_map = {
        "opencode": "opencode",
        "oc": "opencode",
        "oppi": "oppi",
        "pi": "oppi",
        "deepseek": "deepseek_harness",
        "deepseek-harness": "deepseek_harness",
        "deepseek_harness": "deepseek_harness",
        "dsh": "deepseek_harness",
    }
    if "all" in tokens:
        return list(VALID_HARNESSES)

    out: List[str] = []
    for tok in tokens:
        mapped = alias_map.get(tok)
        if mapped and mapped not in out:
            out.append(mapped)
    return out or ["opencode"]


def normalize_ui_mode(raw, default: str = "both") -> str:
    """Normalizes a UI mode value into one of 'cli', 'gui', or 'both'."""
    tok = str(raw or "").strip().lower()
    if tok in ("cli", "terminal", "tui"):
        return "cli"
    if tok in ("gui", "desktop", "app", "web"):
        return "gui"
    if tok in ("both", "all", "gui+cli", "cli+gui"):
        return "both"
    return default


def normalize_harness_ui_map(raw, fallback_ui: str = "both") -> Dict[str, str]:
    """Returns a per-harness UI mode dict mapping each valid harness key to 'cli', 'gui', or 'both'."""
    fb = normalize_ui_mode(fallback_ui, default="both")
    out = {h: fb for h in VALID_HARNESSES}
    if isinstance(raw, dict):
        for h in VALID_HARNESSES:
            if h in raw:
                out[h] = normalize_ui_mode(raw[h], default=fb)
    return out


def print_getting_started_guide(
    sys_info: Dict[str, str],
    ui: str,
    default_provider: str,
    default_model: str = "",
    harnesses: Optional[List[str]] = None,
    harness_ui: Optional[Dict[str, str]] = None,
) -> None:
    """Prints a friendly, jargon-free 'What To Do Next' card after setup completes."""
    os_name = sys_info["os"]
    selected = normalize_harnesses(harnesses or ["opencode"])
    ui_map = normalize_harness_ui_map(harness_ui, fallback_ui=ui)
    print("\n" + "=" * 80)
    print(f"  {ui_green('All Set! Your Private Local AI Coding Stack Is Ready')}")
    print("=" * 80)
    print("  How to start using your AI coding harness(es) right now:")
    if "opencode" in selected:
        oc_ui = ui_map["opencode"]
        if oc_ui in ("gui", "both"):
            if os_name == "windows":
                print("    • OpenCode Desktop     : Open your Start Menu and search for 'OpenCode'")
            elif os_name == "darwin":
                print("    • OpenCode Desktop     : Open Applications -> OpenCode (or press Cmd+Space -> OpenCode)")
            else:
                print("    • OpenCode Desktop     : Open your app launcher and search for 'OpenCode Desktop'")
        if oc_ui in ("cli", "both"):
            print("    • OpenCode Terminal    : Open any project folder and type:  opencode  (use /models to switch)")
    if "oppi" in selected:
        op_ui = ui_map["oppi"]
        if op_ui in ("gui", "both"):
            if os_name == "windows":
                print("    • Oppi Desktop (GUI)   : Open your Start Menu and search for 'pi-gui'")
            elif os_name == "darwin":
                print("    • Oppi Desktop (GUI)   : Open Applications -> pi-gui (or Cmd+Space -> pi-gui)")
            else:
                print("    • Oppi Desktop (GUI)   : Open your app launcher and search for 'Oppi (pi-gui)'")
        if op_ui in ("cli", "both"):
            print("    • Oppi Terminal (CLI)  : Open any project folder and type:  pi")
            print("                             (or explicit plugin: pi -e git:github.com/huggingface/oppi)")
            print("                             Inside Pi/Oppi, press Ctrl+L or type /model to switch local models.")
    if "deepseek_harness" in selected:
        ds_ui = ui_map["deepseek_harness"]
        if ds_ui in ("gui", "both"):
            if os_name == "windows":
                print("    • DeepSeek Desktop GUI : Open your Start Menu for 'DeepSeek Harness' (or run: dsh web)")
            elif os_name == "darwin":
                print("    • DeepSeek Desktop GUI : Open Applications -> DeepSeek Harness (or run: dsh web)")
            else:
                print("    • DeepSeek Desktop GUI : Open your app launcher for 'DeepSeek Harness' (or run: dsh web)")
        if ds_ui in ("cli", "both"):
            print("    • DeepSeek CLI / Web   : Launch local Web UI via:  dsh web  (opens http://127.0.0.1:3080)")
            if default_provider == "ollama" and default_model:
                print(f"                             Or launch via Ollama:  ollama launch dsh --model {default_model}")
            print("                             Headless CLI task:     dsh --profile headless \"<your task>\"")
    if default_model:
        print(f"    • Active AI Model      : {default_model} (via {default_provider})")
    print("\n  Good to know:")
    print("    • 100% Private & Free  : Your code and chats stay on your PC — no monthly fees.")
    print("    • Automatic Cleanup    : Memory is freed automatically seconds after closing OpenCode, Oppi, or DeepSeek Harness.")
    print("    • Need help later?     : Re-run this manager and press '8' (Auto-Fix) or 'h' (Beginner's Guide).")
    if os_name == "windows":
        print("    • Windows Tip          : Open a NEW terminal window if 'opencode', 'pi', or 'dsh' isn't recognized yet.")
    print("=" * 80)


def menu_beginners_guide(sys_info: Dict[str, str], ram_gb: float, hw_profile: Dict) -> None:
    """Plain-English Beginner's Guide & Glossary built directly into the CLI."""
    tier, desc = get_pc_capability_summary(ram_gb, hw_profile.get("gpu_vendor", "cpu"), hw_profile)
    print("\n" + "=" * 80)
    print(f"  {ui_bold('Beginner’s Guide & Plain-English Glossary')}")
    print("=" * 80)
    print(f"  Your PC Rating : {ui_cyan(tier)} — {desc}")
    print("\n  What are the pieces of this AI setup?")
    print("    1. Coding Harnesses (All 3 support BOTH Desktop GUI and Terminal CLI!)")
    print("       • OpenCode         : Visual Desktop App (OpenCode Desktop) + Terminal TUI (`opencode`).")
    print("       • Oppi (Pi + HF)   : Visual Desktop App (`pi-gui`) + Hugging Face Oppi Terminal CLI (`pi`).")
    print("       • DeepSeek Harness : Visual Desktop App (DeepSeek Harness Desktop) + Web UI (`dsh web`) + CLI (`dsh`).")
    print("    2. Ollama & llama.cpp (The Behind-the-Scenes AI Engines)")
    print("       These run AI models directly on your graphics card (GPU) or processor (CPU).")
    print("       All selected harnesses share the same local engines and model files with zero duplicates.")
    print("    3. AI Models (The AI 'Brains')")
    print("       Files you download once (e.g., 3B = compact & fast, 12B–14B = balanced,")
    print("       30B+ = very smart for PCs with lots of memory). Bigger models need more RAM/VRAM.")
    print("    4. Context Length (Short-Term Memory)")
    print("       How much code and chat history the AI can read at once. This tool picks a")
    print("       safe size automatically so your PC won't freeze or run out of memory.")
    print("    5. Auto-Unload (Automatic Memory Cleanup)")
    print("       AI models use GPU/RAM while you're coding. When you close OpenCode, Oppi (pi / pi-gui),")
    print("       or DeepSeek Harness (dsh / Desktop), our helper automatically clears that memory.")
    print("\n  Quick Tips:")
    print("    • First time here?     -> Pick Option 1 -> Express Setup (choose your harness & press Enter!).")
    print("    • Want more AI models? -> Pick Option 3 to browse & download free models.")
    print("    • Something not working? -> Pick Option 8 for automatic diagnosis & repair.")
    print("    • Want to remove everything cleanly? -> Pick Option 9.")
    print("=" * 80)
    input("  Press Enter to return to the main menu...")


# ==============================================================================
# State & System Detection
# ==============================================================================

def load_state(default_ctx: int = 32768, default_kv: str = "q8_0") -> Dict:
    defaults = {
        "backend": "both",
        "default_provider": "ollama",
        "harnesses": ["opencode"],
        "ui": "both",
        "harness_ui": {h: "both" for h in VALID_HARNESSES},
        "experience_mode": "standard",
        "ctx_size": default_ctx,
        "kv_type": default_kv,
        "local_only": False,
        "auto_unload_on_exit": True,
        "ollama_keep_alive": DEFAULT_OLLAMA_KEEP_ALIVE,
    }
    if STATE_FILE.exists():
        try:
            loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                defaults.update(loaded)
        except Exception:
            pass
    defaults["harnesses"] = normalize_harnesses(defaults.get("harnesses", ["opencode"]))
    defaults["ui"] = normalize_ui_mode(defaults.get("ui", "both"), default="both")
    defaults["harness_ui"] = normalize_harness_ui_map(defaults.get("harness_ui"), fallback_ui=defaults["ui"])
    defaults["experience_mode"] = normalize_experience_mode(defaults.get("experience_mode", "standard"))
    return defaults


def get_hardware_fingerprint(sys_info: Dict[str, str], ram_gb: float, hw_profile: Dict) -> str:
    """Produces a compact hardware signature to detect GPU/RAM/OS changes across runs."""
    return (
        f"{sys_info.get('os', '')}:{sys_info.get('arch', '')}:"
        f"{hw_profile.get('gpu_vendor', 'cpu')}:{hw_profile.get('gpu_name', '')}:"
        f"{round(float(hw_profile.get('vram_gb', 0.0) or 0.0), 1)}:"
        f"{int(round(ram_gb))}:{bool(hw_profile.get('is_unified', False))}"
    )


def save_state(state: Dict) -> None:
    _atomic_write_text(STATE_FILE, json.dumps(state, indent=2) + "\n")


def detect_os() -> Dict[str, str]:
    sys_name = platform.system().lower()
    arch = platform.machine().lower()
    if arch in ("x86_64", "amd64"):
        arch_norm = "x64"
    elif arch in ("aarch64", "arm64"):
        arch_norm = "arm64"
    else:
        arch_norm = arch

    distro = sys_name
    distro_family = sys_name
    if sys_name == "linux":
        os_rel = Path("/etc/os-release")
        if os_rel.exists():
            txt = os_rel.read_text(errors="ignore").lower()
            m_id = re.search(r'^id="?([^"\n]+)"?', txt, re.M)
            m_like = re.search(r'^id_like="?([^"\n]+)"?', txt, re.M)
            distro = m_id.group(1) if m_id else "linux"
            like = m_like.group(1) if m_like else ""
            combined = f"{distro} {like}"
            if any(k in combined for k in ("arch", "cachyos", "manjaro", "endeavouros")):
                distro_family = "arch"
            elif any(k in combined for k in ("debian", "ubuntu", "pop", "mint", "kali")):
                distro_family = "debian"
            elif any(k in combined for k in ("fedora", "rhel", "centos", "rocky", "alma")):
                distro_family = "redhat"
            elif any(k in combined for k in ("suse", "opensuse")):
                distro_family = "suse"
            else:
                distro_family = "generic"
    return {"os": sys_name, "arch": arch_norm, "distro": distro, "family": distro_family}


def _detect_linux_cgroup_ram_gb() -> Optional[float]:
    """Reads Linux container cgroup v2/v1 memory limit in GiB if constrained below host RAM."""
    for p in (Path("/sys/fs/cgroup/memory.max"), Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")):
        if p.exists():
            try:
                raw = p.read_text(encoding="utf-8", errors="ignore").strip()
                if raw.isdigit():
                    val = int(raw)
                    # Ignore kernel sentinel "unlimited" values (>= 1 TiB * 1024)
                    if 64 * 1024 * 1024 <= val < (1 << 50):
                        return round(val / (1024 ** 3), 1)
            except Exception:
                pass
    return None


def get_ram_gb() -> float:
    sys_name = platform.system().lower()
    try:
        if sys_name == "linux":
            host_gb = None
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        host_gb = round(int(line.split()[1]) / (1024 * 1024), 1)
                        break
            if host_gb is not None:
                cg_gb = _detect_linux_cgroup_ram_gb()
                return min(host_gb, cg_gb) if (cg_gb is not None and cg_gb > 0) else host_gb
        elif sys_name == "darwin":
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()
            return round(int(out) / (1024 ** 3), 1)
        elif sys_name == "windows":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return round(stat.ullTotalPhys / (1024 ** 3), 1)
    except Exception:
        pass
    print("  [WARNING] Could not detect physical RAM automatically — using conservative 8.0 GiB fallback.", file=sys.stderr)
    return 8.0


def get_llama_models_dir() -> Path:
    if platform.system().lower() == "windows":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "llama-models"
    return Path.home() / "llama-models"


def get_download_staging_dir() -> Path:
    """
    Returns a persistent on-disk staging directory for large multi-GB model downloads.
    Avoids /tmp (which on Arch/CachyOS/Fedora Linux is a RAM-backed tmpfs capped at 50% of RAM!).
    """
    if platform.system().lower() == "windows":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ai-stack-downloads"
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg_cache) if xdg_cache else (Path.home() / ".cache")
    return base / "ai-stack-downloads"


def get_free_disk_gb(path: Optional[Path] = None) -> float:
    d = path if path is not None else get_llama_models_dir()
    target = d
    while not target.exists() and target.parent != target:
        target = target.parent
    if not target.exists():
        target = Path.home()
    return round(shutil.disk_usage(target).free / (1024 ** 3), 1)


_VIRTUAL_GPU_KEYWORDS = (
    "microsoft basic display",
    "microsoft remote display",
    "vmware",
    "virtualbox",
    "vbox",
    "virtio",
    "qxl",
    "bochs",
    "cirrus",
    "llvmpipe",
    "parsec virtual",
    "citrix",
    "spacedesk",
    "idd sample",
    "matrox",
    "aspeed",
    "mgag200",
    "ast2",
)

_AMD_DGPU_RE = re.compile(
    r'\b(rx\s*\d+|radeon\s+pro\s+[wv]|instinct|firepro|navi\s*\d+|polaris|radeon\s+vii|vega\s*(?:56|64)|r[79]\s*\d+|w\d{3,4})\b',
    re.I,
)
_AMD_APU_RE = re.compile(
    r'\b(780m|880m|890m|8060s|8050s|8040s|680m|660m|610m|strix(?:\s*(?:halo|point))?\d*|phoenix\d*|rembrandt\d*|cezanne\d*|renoir\d*|picasso\d*|raven\d*|van\s*gogh\d*|hawk\s*point\d*|krackan\d*|raphael\d*|granite\s*ridge\d*|mendocino\d*|barcelo\d*|lucien\d*|gorgon\s*point\d*|yellow\s*carp|integrated|apu|radeon\(tm\)\s*graphics|radeon\s+graphics)\b',
    re.I,
)
_INTEL_DGPU_RE = re.compile(
    r'\b(arc\s+(?:pro\s+)?[ab]\d{3}[a-z]?|dg[12]|alchemist|battlemage|data\s+center\s+gpu|flex\s+\d+|max\s+\d+)\b',
    re.I,
)


def _is_virtual_gpu(name: str) -> bool:
    low = (name or "").lower()
    return any(k in low for k in _VIRTUAL_GPU_KEYWORDS)


def _find_nvidia_smi() -> Optional[str]:
    found = shutil.which("nvidia-smi")
    if found:
        return found
    if platform.system().lower() == "windows":
        for cand in (
            Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe",
        ):
            if cand.exists():
                return str(cand)
    return None


def _parse_cuda_version(nvidia_smi_bin: Optional[str]) -> Optional[Tuple[int, int]]:
    if not nvidia_smi_bin:
        return None
    out = run_capture([nvidia_smi_bin], timeout=8)
    m = re.search(r'CUDA Version:\s*(\d+)\.(\d+)', out)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def _detect_physical_cores(sys_info: Dict[str, str], cpu_threads: int) -> int:
    os_name = sys_info["os"]
    try:
        if os_name == "linux":
            cpuinfo = Path("/proc/cpuinfo")
            if cpuinfo.exists():
                txt = cpuinfo.read_text(encoding="utf-8", errors="ignore")
                pairs = set()
                phys_id = "0"
                for line in txt.splitlines():
                    if line.startswith("physical id"):
                        phys_id = line.split(":", 1)[1].strip()
                    elif line.startswith("core id"):
                        pairs.add((phys_id, line.split(":", 1)[1].strip()))
                if pairs:
                    return len(pairs)
        elif os_name == "darwin":
            out = run_capture(["sysctl", "-n", "hw.physicalcpu"])
            if out.isdigit() and int(out) > 0:
                return int(out)
        elif os_name == "windows":
            out = run_capture([
                "powershell", "-NoProfile", "-Command",
                "(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum",
            ])
            if out.isdigit() and int(out) > 0:
                return int(out)
    except Exception:
        pass
    return max(1, cpu_threads // 2) if cpu_threads >= 4 else max(1, cpu_threads)


def _classify_amd_is_unified(gpu_names: List[str], vram_gb: float, ram_gb: float) -> bool:
    joined = " | ".join(gpu_names)
    if _AMD_APU_RE.search(joined):
        return True
    if _AMD_DGPU_RE.search(joined):
        return False
    if vram_gb > 0 and vram_gb <= 4.0 and ram_gb >= 12:
        return True
    if vram_gb == 0 and ram_gb >= 12 and Path("/sys/module/ttm/parameters/pages_limit").exists():
        return True
    return False


def _classify_intel_is_unified(gpu_names: List[str], vram_gb: float) -> bool:
    joined = " | ".join(gpu_names)
    if _INTEL_DGPU_RE.search(joined):
        return False
    if vram_gb >= 3.5:
        return False
    return True


def _detect_windows_gpus() -> List[Dict]:
    """Queries Windows GPUs with 64-bit registry VRAM (avoids 4 GiB Win32_VideoController AdapterRAM overflow)."""
    ps_script = (
        "$regMap = @{}; "
        "Get-ItemProperty -Path 'HKLM:\\SYSTEM\\ControlSet001\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}\\0*' "
        "-ErrorAction SilentlyContinue | ForEach-Object { "
        "  $desc = $_.DriverDesc; $qw = $_.'HardwareInformation.qwMemorySize'; "
        "  if ($desc -and $qw) { $regMap[$desc] = [uint64]$qw } "
        "}; "
        "$res = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | ForEach-Object { "
        "  $nm = $_.Name; $ram = 0; "
        "  if ($nm -and $regMap.ContainsKey($nm)) { $ram = $regMap[$nm] } "
        "  elseif ($_.AdapterRAM) { $ram = [uint64]$_.AdapterRAM }; "
        "  [PSCustomObject]@{ Name = $nm; VRAMBytes = $ram } "
        "}); "
        "$res | ConvertTo-Json -Compress"
    )
    out = run_capture(["powershell", "-NoProfile", "-Command", ps_script], timeout=12)
    gpus: List[Dict] = []
    if not out:
        return gpus
    try:
        parsed = json.loads(out)
        if isinstance(parsed, dict):
            parsed = [parsed]
        for item in parsed:
            if not isinstance(item, dict):
                continue
            name = str(item.get("Name") or "").strip()
            if not name or _is_virtual_gpu(name):
                continue
            vbytes = int(item.get("VRAMBytes") or 0)
            vgb = round(vbytes / (1024 ** 3), 1) if vbytes > 0 else 0.0
            low = name.lower()
            if "nvidia" in low:
                vendor = "nvidia"
            elif re.search(r'\b(amd|ati|radeon)\b', low):
                vendor = "amd"
            elif "intel" in low:
                vendor = "intel"
            else:
                continue
            gpus.append({"vendor": vendor, "name": name, "vram_gb": vgb})
    except Exception:
        pass
    return gpus


def _detect_linux_gpus() -> List[Dict]:
    """Enumerates real Linux GPUs via nvidia-smi, lspci, and /sys/class/drm without CPU bridge false positives."""
    gpus: List[Dict] = []
    seen_vendors = set()

    # 1. Active NVIDIA GPUs via nvidia-smi (most accurate names + VRAM)
    smi = _find_nvidia_smi()
    if smi:
        nv_out = run_capture([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], timeout=8)
        for ln in nv_out.splitlines():
            parts = [p.strip() for p in ln.split(",")]
            if len(parts) >= 2 and parts[0]:
                vgb = round(int(parts[1]) / 1024.0, 1) if parts[1].isdigit() else 0.0
                gpus.append({"vendor": "nvidia", "name": parts[0], "vram_gb": vgb, "driver_ok": True})
                seen_vendors.add("nvidia")

    # 2. PCI GPU classes via lspci
    lspci_names: Dict[str, List[str]] = {"nvidia": [], "amd": [], "intel": []}
    if shutil.which("lspci"):
        out = run_capture(["lspci"], timeout=8)
        for ln in out.splitlines():
            low = ln.lower()
            if not any(k in low for k in ("vga compatible", "3d controller", "display controller", "processing accelerators")):
                continue
            if _is_virtual_gpu(low):
                continue
            desc = ln.split(":", 2)[-1].strip() if ":" in ln else ln.strip()
            if "nvidia" in low:
                lspci_names["nvidia"].append(desc)
            elif re.search(r'\b(amd|ati|radeon)\b', low):
                lspci_names["amd"].append(desc)
            elif "intel" in low:
                lspci_names["intel"].append(desc)

    # 3. Sysfs DRM cards (vendor-filtered VRAM inspection — works even without lspci)
    drm_vram_by_vendor: Dict[str, List[float]] = {"nvidia": [], "amd": [], "intel": []}
    vendor_hex_map = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}
    drm_root = Path("/sys/class/drm")
    if drm_root.exists():
        for card in sorted(drm_root.glob("card[0-9]*")):
            if "-" in card.name:
                continue
            dev_dir = card / "device"
            vfile = dev_dir / "vendor"
            if not vfile.exists():
                continue
            try:
                vhex = vfile.read_text(encoding="utf-8", errors="ignore").strip().lower()
            except Exception:
                continue
            vendor = vendor_hex_map.get(vhex)
            if not vendor:
                continue
            vbytes = 0
            for mem_file in (dev_dir / "mem_info_vram_total", dev_dir / "lmem_total_bytes"):
                if mem_file.exists():
                    try:
                        raw = mem_file.read_text(encoding="utf-8", errors="ignore").strip()
                        if raw.isdigit() and int(raw) > 0:
                            vbytes = max(vbytes, int(raw))
                    except Exception:
                        pass
            drm_vram_by_vendor[vendor].append(round(vbytes / (1024 ** 3), 1) if vbytes > 0 else 0.0)

    for vendor in ("nvidia", "amd", "intel"):
        if vendor == "nvidia" and "nvidia" in seen_vendors:
            continue
        names = lspci_names[vendor]
        vrams = drm_vram_by_vendor[vendor]
        count = max(len(names), len(vrams))
        for idx in range(count):
            nm = names[idx] if idx < len(names) else f"{vendor.upper()} GPU"
            vgb = vrams[idx] if idx < len(vrams) else 0.0
            gpus.append({
                "vendor": vendor,
                "name": nm,
                "vram_gb": vgb,
                "driver_ok": (vendor != "nvidia"),
            })

    return gpus


def _parse_macos_vram_str(raw: str) -> float:
    m = re.search(r'(\d+(?:\.\d+)?)\s*(GB|MB)', str(raw or ""), re.I)
    if not m:
        return 0.0
    val = float(m.group(1))
    return round(val if m.group(2).upper() == "GB" else (val / 1024.0), 1)


def _detect_macos_gpus(sys_info: Dict[str, str], ram_gb: float) -> List[Dict]:
    """Locale-independent macOS GPU detection via `system_profiler -xml` + `plistlib`, with text fallback."""
    if sys_info["arch"] == "arm64":
        chip = "Apple Silicon"
        try:
            xml_bytes = subprocess.check_output(["system_profiler", "-xml", "SPHardwareDataType"], stderr=subprocess.DEVNULL, timeout=10)
            plist = plistlib.loads(xml_bytes)
            for block in plist:
                for item in block.get("_items") or []:
                    cand = item.get("chip_type") or item.get("cpu_type")
                    if cand:
                        chip = str(cand).strip()
                        break
        except Exception:
            hw_out = run_capture(["system_profiler", "SPHardwareDataType"], timeout=10)
            m = re.search(r'Chip:\s*(.+)', hw_out)
            if m:
                chip = m.group(1).strip()
        return [{"vendor": "apple_silicon", "name": chip, "vram_gb": round(ram_gb * 0.75, 1), "is_discrete": False}]

    gpus: List[Dict] = []
    try:
        xml_bytes = subprocess.check_output(["system_profiler", "-xml", "SPDisplaysDataType"], stderr=subprocess.DEVNULL, timeout=10)
        plist = plistlib.loads(xml_bytes)
        for block in plist:
            for item in block.get("_items") or []:
                nm = str(item.get("sppci_model") or item.get("_name") or "").strip()
                if not nm:
                    continue
                vram_raw = item.get("spdisplays_vram") or item.get("spdisplays_vram_shared") or ""
                _append_macos_gpu(gpus, nm, _parse_macos_vram_str(str(vram_raw)))
        if gpus:
            return gpus
    except Exception:
        pass

    # Fallback: English text parsing if XML plist failed
    sp_out = run_capture(["system_profiler", "SPDisplaysDataType"], timeout=10)
    cur_name = ""
    cur_vram = 0.0
    for ln in sp_out.splitlines():
        s = ln.strip()
        m_chip = re.match(r'^Chipset Model:\s*(.+)$', s, re.I)
        if m_chip:
            if cur_name:
                _append_macos_gpu(gpus, cur_name, cur_vram)
            cur_name = m_chip.group(1).strip()
            cur_vram = 0.0
            continue
        m_vram = re.match(r'^VRAM.*:\s*(\d+(?:\.\d+)?)\s*(GB|MB)', s, re.I)
        if m_vram and cur_name:
            val = float(m_vram.group(1))
            unit = m_vram.group(2).upper()
            cur_vram = round(val if unit == "GB" else (val / 1024.0), 1)
    if cur_name:
        _append_macos_gpu(gpus, cur_name, cur_vram)
    return gpus


def _append_macos_gpu(gpus: List[Dict], name: str, vram_gb: float) -> None:
    if _is_virtual_gpu(name):
        return
    low = name.lower()
    if "apple" in low:
        vendor = "apple_silicon"
    elif re.search(r'\b(amd|ati|radeon)\b', low):
        vendor = "amd"
    elif "nvidia" in low:
        vendor = "nvidia"
    elif "intel" in low:
        vendor = "intel"
    else:
        return
    gpus.append({"vendor": vendor, "name": name, "vram_gb": vram_gb})


def _enumerate_all_gpus(sys_info: Dict[str, str], ram_gb: float) -> List[Dict]:
    os_name = sys_info["os"]
    if os_name == "darwin":
        raw_gpus = _detect_macos_gpus(sys_info, ram_gb)
    elif os_name == "linux":
        raw_gpus = _detect_linux_gpus()
    elif os_name == "windows":
        raw_gpus = _detect_windows_gpus()
        # Enrich Windows NVIDIA GPUs with exact nvidia-smi VRAM & driver status
        smi = _find_nvidia_smi()
        if smi:
            nv_out = run_capture([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], timeout=8)
            nv_list = []
            for ln in nv_out.splitlines():
                parts = [p.strip() for p in ln.split(",")]
                if len(parts) >= 2 and parts[0]:
                    vgb = round(int(parts[1]) / 1024.0, 1) if parts[1].isdigit() else 0.0
                    nv_list.append({"vendor": "nvidia", "name": parts[0], "vram_gb": vgb, "driver_ok": True})
            if nv_list:
                raw_gpus = nv_list + [g for g in raw_gpus if g["vendor"] != "nvidia"]
    else:
        raw_gpus = []

    enriched: List[Dict] = []
    for g in raw_gpus:
        vendor = g["vendor"]
        nm = g.get("name", vendor)
        vgb = float(g.get("vram_gb", 0.0) or 0.0)
        if vendor == "apple_silicon":
            is_unified = True
            is_discrete = False
        elif vendor == "nvidia":
            is_unified = False
            is_discrete = True
        elif vendor == "amd":
            is_unified = _classify_amd_is_unified([nm], vgb, ram_gb)
            is_discrete = not is_unified
        elif vendor == "intel":
            is_unified = _classify_intel_is_unified([nm], vgb)
            is_discrete = not is_unified
        else:
            is_unified = False
            is_discrete = False
        enriched.append({
            "vendor": vendor,
            "name": nm,
            "vram_gb": vgb,
            "is_unified": is_unified,
            "is_discrete": is_discrete,
            "driver_ok": g.get("driver_ok", True),
        })
    return enriched


def _select_primary_gpu(all_gpus: List[Dict]) -> Optional[Dict]:
    if not all_gpus:
        return None
    vendor_rank = {"apple_silicon": 5, "nvidia": 4, "amd": 3, "intel": 2, "cpu": 0}

    def _score(g: Dict) -> Tuple[int, int, float, int]:
        is_disc = 1 if g.get("is_discrete") else 0
        drv_ok = 1 if g.get("driver_ok", True) else 0
        vram = float(g.get("vram_gb", 0.0) or 0.0)
        # Prefer active discrete GPUs (ranked by VRAM & vendor), then Apple Silicon, then AMD/Intel iGPUs
        if g["vendor"] == "apple_silicon":
            return (2, 1, vram, vendor_rank["apple_silicon"])
        return (is_disc, drv_ok, vram if vram > 0 else (6.0 if is_disc else 0.0), vendor_rank.get(g["vendor"], 0))

    return max(all_gpus, key=_score)


def detect_gpu_vendor(sys_info: Dict[str, str]) -> str:
    """Detects primary GPU accelerator vendor (apple_silicon, nvidia, amd, intel, or cpu) across hybrid/multi-GPU PCs."""
    try:
        ram_gb = get_ram_gb()
        all_gpus = _enumerate_all_gpus(sys_info, ram_gb)
        primary = _select_primary_gpu(all_gpus)
        if primary:
            return primary["vendor"]
    except Exception:
        pass
    return "cpu"


def detect_hardware_profile(sys_info: Dict[str, str], ram_gb: float, gpu_vendor: str) -> Dict:
    """Builds a cross-platform hardware profile (all GPUs, VRAM, unified memory, CUDA/ROCm/Vulkan/SYCL/Metal, CPU cores, safe memory budget)."""
    os_name = sys_info["os"]
    cpu_threads = os.cpu_count() or 4
    physical_cores = _detect_physical_cores(sys_info, cpu_threads)
    all_gpus = _enumerate_all_gpus(sys_info, ram_gb)

    vendor_gpus = [g for g in all_gpus if g["vendor"] == gpu_vendor]
    primary = _select_primary_gpu(vendor_gpus) if vendor_gpus else _select_primary_gpu(all_gpus)

    vram_gb = 0.0
    is_unified = False
    gpu_name = ""
    gpu_count = len(vendor_gpus) if vendor_gpus else (1 if gpu_vendor != "cpu" else 0)
    driver_warning = ""

    smi = _find_nvidia_smi()
    cuda_version = _parse_cuda_version(smi) if (gpu_vendor == "nvidia" and smi) else None
    has_cuda = bool(gpu_vendor == "nvidia" and smi and any(g.get("driver_ok") for g in vendor_gpus))
    has_rocm = bool(
        gpu_vendor == "amd"
        and (
            (os_name == "linux" and (Path("/opt/rocm").exists() or shutil.which("rocminfo")))
            or (os_name == "windows" and bool(os.environ.get("HIP_PATH")))
        )
    )
    has_sycl = bool(
        gpu_vendor == "intel"
        and (
            shutil.which("sycl-ls")
            or Path("/opt/intel/oneapi").exists()
            or bool(os.environ.get("ONEAPI_ROOT"))
        )
    )
    has_vulkan = bool(
        shutil.which("vulkaninfo")
        or (os_name == "linux" and (Path("/usr/lib/libvulkan.so.1").exists() or Path("/usr/lib/x86_64-linux-gnu/libvulkan.so.1").exists() or Path("/usr/lib64/libvulkan.so.1").exists()))
        or (os_name == "windows" and (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "vulkan-1.dll").exists())
    )
    has_metal = bool(os_name == "darwin" and gpu_vendor in ("apple_silicon", "amd", "intel"))

    if gpu_vendor == "apple_silicon":
        is_unified = True
        vram_gb = round(ram_gb * 0.75, 1)
        gpu_name = primary["name"] if primary else "Apple Silicon"
    elif gpu_vendor == "nvidia":
        is_unified = False
        if vendor_gpus:
            gpu_name = vendor_gpus[0]["name"]
            vram_gb = round(sum(float(g.get("vram_gb", 0.0) or 0.0) for g in vendor_gpus), 1)
        if not has_cuda:
            driver_warning = "NVIDIA GPU detected, but `nvidia-smi` is unavailable — install/load NVIDIA drivers for CUDA acceleration."
    elif gpu_vendor == "amd":
        if vendor_gpus:
            # If both discrete AMD GPU and AMD iGPU exist, sum only discrete GPUs
            disc_amd = [g for g in vendor_gpus if g.get("is_discrete")]
            active_amd = disc_amd if disc_amd else vendor_gpus
            gpu_count = len(active_amd)
            gpu_name = active_amd[0]["name"]
            is_unified = all(g.get("is_unified", False) for g in active_amd)
            vram_gb = round(sum(float(g.get("vram_gb", 0.0) or 0.0) for g in active_amd), 1)
        else:
            is_unified = _classify_amd_is_unified([], 0.0, ram_gb)
    elif gpu_vendor == "intel":
        if vendor_gpus:
            disc_intel = [g for g in vendor_gpus if g.get("is_discrete")]
            active_intel = disc_intel if disc_intel else vendor_gpus
            gpu_count = len(active_intel)
            gpu_name = active_intel[0]["name"]
            is_unified = all(g.get("is_unified", False) for g in active_intel)
            vram_gb = round(sum(float(g.get("vram_gb", 0.0) or 0.0) for g in active_intel), 1)
        else:
            is_unified = True

    # Determine human-readable accelerator backend label
    if gpu_vendor == "apple_silicon":
        accel_backend = "Metal"
    elif gpu_vendor == "nvidia":
        if has_cuda and cuda_version:
            accel_backend = f"CUDA {cuda_version[0]}.{cuda_version[1]}"
        elif has_cuda:
            accel_backend = "CUDA"
        elif has_vulkan:
            accel_backend = "Vulkan (no NVIDIA driver)"
        else:
            accel_backend = "CPU fallback (install NVIDIA driver)"
    elif gpu_vendor == "amd":
        if os_name == "darwin":
            accel_backend = "Metal"
        elif has_rocm:
            accel_backend = "ROCm / Vulkan"
        else:
            accel_backend = "Vulkan"
    elif gpu_vendor == "intel":
        if os_name == "darwin":
            accel_backend = "Metal / CPU"
        elif has_sycl:
            accel_backend = "SYCL / Vulkan"
        else:
            accel_backend = "Vulkan"
    else:
        accel_backend = "CPU"

    # Compute safe fast-inference memory budget:
    # - Unified memory (Apple Silicon, AMD APU, Intel iGPU): ~75-80% of system RAM
    # - Discrete GPU (NVIDIA, AMD dGPU, Intel Arc dGPU): primarily VRAM (fast GPU path)
    # - CPU-only: ~75% of system RAM
    if gpu_vendor == "cpu":
        effective_mem_gb = round(ram_gb * 0.75, 1)
        fast_gpu_mem_gb = effective_mem_gb
        gpu_label = f"CPU-only ({physical_cores} cores / {cpu_threads} threads)"
    elif is_unified:
        effective_mem_gb = round(ram_gb * (0.75 if gpu_vendor == "apple_silicon" else 0.80), 1)
        fast_gpu_mem_gb = effective_mem_gb
        name_part = gpu_name or gpu_vendor
        gpu_label = f"{name_part} (Unified ~{ram_gb} GiB RAM, {accel_backend})"
    elif vram_gb > 0:
        fast_gpu_mem_gb = vram_gb
        # Hybrid CPU+GPU offload budget (slower than pure VRAM, used only for listing optional larger packs)
        effective_mem_gb = round(max(vram_gb, min(ram_gb * 0.70, vram_gb + ram_gb * 0.30)), 1)
        count_prefix = f"{gpu_count}x " if gpu_count > 1 else ""
        name_part = f"{count_prefix}{gpu_name}" if gpu_name else gpu_vendor
        gpu_label = f"{name_part} ({vram_gb} GiB VRAM, {accel_backend})"
    else:
        effective_mem_gb = round(ram_gb * 0.70, 1)
        fast_gpu_mem_gb = effective_mem_gb
        name_part = gpu_name or gpu_vendor
        gpu_label = f"{name_part} ({accel_backend})"

    return {
        "gpu_vendor": gpu_vendor,
        "gpu_name": gpu_name,
        "gpu_count": gpu_count,
        "all_gpus": all_gpus,
        "cpu_threads": cpu_threads,
        "physical_cores": physical_cores,
        "vram_gb": vram_gb,
        "is_unified": is_unified,
        "has_cuda": has_cuda,
        "cuda_version": cuda_version,
        "has_rocm": has_rocm,
        "has_sycl": has_sycl,
        "has_vulkan": has_vulkan,
        "has_metal": has_metal,
        "accel_backend": accel_backend,
        "driver_warning": driver_warning,
        "fast_gpu_mem_gb": fast_gpu_mem_gb,
        "effective_mem_gb": effective_mem_gb,
        "gpu_label": gpu_label,
    }


def recommend_hardware_defaults(ram_gb: float, gpu_vendor: str, hw_profile: Optional[Dict] = None) -> Dict:
    """Computes safe, hardware-matched default context size, KV cache, Flash Attention, and fallback model for any PC."""
    hw = hw_profile or {}
    vram_gb = float(hw.get("vram_gb", 0.0) or 0.0)
    is_unified = bool(hw.get("is_unified", gpu_vendor == "apple_silicon"))
    effective_gpu = gpu_vendor != "cpu" and not (gpu_vendor == "nvidia" and not hw.get("has_cuda", True) and not hw.get("has_vulkan", False))

    # Use dedicated VRAM for context sizing on discrete GPUs so KV cache fits cleanly in VRAM without OOM
    mem_for_ctx = ram_gb if (is_unified or not effective_gpu or vram_gb <= 0) else vram_gb

    if mem_for_ctx >= 96:
        ctx_size = 131072
    elif mem_for_ctx >= 60:
        ctx_size = 131072 if is_unified else 65536
    elif mem_for_ctx >= 28:
        ctx_size = 65536
    elif mem_for_ctx >= 16:
        ctx_size = 32768
    elif mem_for_ctx >= 10:
        ctx_size = 16384
    elif mem_for_ctx >= 6:
        ctx_size = 8192
    else:
        ctx_size = 4096

    # On CPU-only systems, llama-server disables --flash-attn and Ollama works best with f16 KV cache
    flash_attn = effective_gpu
    kv_type = "q8_0" if flash_attn else "f16"
    offer_f16_kv = bool(flash_attn and mem_for_ctx >= 96 and ram_gb >= 110)

    # Safe Mode context must NEVER exceed the hardware's recommended context
    safe_ctx_size = min(ctx_size, 32768) if ctx_size > 32768 else max(4096, ctx_size // 2)

    if mem_for_ctx >= 48:
        default_fallback_model = "qwen3.6:35b"
    elif mem_for_ctx >= 14:
        default_fallback_model = "gemma4:12b"
    else:
        default_fallback_model = "qwen2.5-coder:3b"

    return {
        "ctx_size": ctx_size,
        "safe_ctx_size": safe_ctx_size,
        "kv_type": kv_type,
        "flash_attn": flash_attn,
        "offer_f16_kv": offer_f16_kv,
        "mem_for_ctx": round(mem_for_ctx, 1),
        "default_fallback_model": default_fallback_model,
    }


def get_amd_ttm_target_gib(ram_gb: float) -> int:
    """Returns the safe dynamic AMD GTT/TTM memory unlock target in GiB for the current system RAM."""
    if ram_gb >= 118:
        return 104
    return max(8, int(ram_gb * 0.85))


def run_cmd(cmd: List[str], check: bool = True) -> int:
    print(f"  $ {' '.join(cmd)}")
    res = subprocess.run(cmd)
    if check and res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}")
    return res.returncode


def run_shell(script: str, check: bool = True) -> int:
    if _NO_REMOTE_INSTALLERS and ("curl " in script or "wget " in script) and ("| sh" in script or "| bash" in script):
        msg = f"Blocked remote shell installer due to --no-remote-installers: {script}"
        print(f"  [BLOCKED] {msg}")
        if check:
            raise RuntimeError(msg)
        return 1
    print(f"  $ {script}")
    res = subprocess.run(script, shell=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"Shell command failed ({res.returncode})")
    return res.returncode


def run_capture(cmd: List[str], timeout: int = 10) -> str:
    """Runs a command silently and returns stripped stdout (or empty string on failure)."""
    try:
        return subprocess.check_output(
            cmd,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if platform.system().lower() == "windows" else 0,
        ).strip()
    except Exception:
        return ""


def prompt_input(prompt: str, default: str = "") -> str:
    """Safe interactive text prompt that returns `default` immediately when --yes is set (prevents CI hangs)."""
    if _AUTO_YES:
        print(f"{prompt} [auto: {default or '(default)'}]")
        return default
    ans = input(prompt).strip()
    return ans if ans else default


def prompt_yes_no(prompt: str, default: bool = True) -> bool:
    """Consistent yes/no prompt accepting y/yes/n/no and Enter for default (auto-accepts default when --yes is set)."""
    if _AUTO_YES:
        ans_label = "Yes" if default else "No"
        print(f"{prompt} [auto: {ans_label}]")
        return default
    suffix = " [Y/n]: " if default else " [y/N]: "
    ans = input(f"{prompt}{suffix}").strip().lower()
    if not ans:
        return default
    return ans in ("y", "yes")


def _build_http_headers(url: str, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    headers: Dict[str, str] = {"User-Agent": USER_AGENT}
    if extra:
        headers.update(extra)
    # Use GITHUB_TOKEN / GH_TOKEN automatically for GitHub API requests to avoid 60 req/hr anonymous limits
    if "api.github.com" in url.lower() and "Authorization" not in headers:
        tok = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
    return headers


def _urlopen_with_retry(req_factory, timeout: int = 20, retries: int = 3):
    """Executes an HTTP request with exponential backoff on transient network/5xx/429 errors."""
    last_exc: Optional[Exception] = None
    for attempt in range(retries):
        try:
            return urllib.request.urlopen(req_factory(), timeout=timeout)
        except urllib.error.HTTPError as e:
            last_exc = e
            if e.code in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                time.sleep(1.5 * (2 ** attempt))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionResetError, http.client.HTTPException) as e:
            last_exc = e
            if attempt + 1 < retries:
                time.sleep(1.5 * (2 ** attempt))
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("HTTP request failed unexpectedly")


def http_get_json(url: str, timeout: int = 20, retries: int = 3):
    headers = _build_http_headers(url, {"Accept": "application/json"})
    with _urlopen_with_retry(lambda: urllib.request.Request(url, headers=headers), timeout=timeout, retries=retries) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def http_get_text(url: str, timeout: int = 15, retries: int = 3) -> str:
    headers = _build_http_headers(url)
    with _urlopen_with_retry(lambda: urllib.request.Request(url, headers=headers), timeout=timeout, retries=retries) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _get_asset_sha256(asset: Dict, all_assets: Optional[List[Dict]] = None) -> str:
    """Extracts expected SHA256 hex digest from GitHub release asset metadata (`digest`) or a `.sha256` sidecar asset."""
    digest = str(asset.get("digest") or "").strip().lower()
    if digest.startswith("sha256:"):
        cand = digest.split(":", 1)[1].strip()
        if re.fullmatch(r"[0-9a-f]{64}", cand):
            return cand
    if all_assets and asset.get("name"):
        sidecar_name = f"{asset['name'].lower()}.sha256"
        sidecar = next(
            (a for a in all_assets if isinstance(a, dict) and str(a.get("name", "")).lower() == sidecar_name and a.get("browser_download_url")),
            None,
        )
        if sidecar:
            try:
                txt = http_get_text(sidecar["browser_download_url"], timeout=10, retries=2)
                m_hex = re.search(r'\b([0-9a-fA-F]{64})\b', txt)
                if m_hex:
                    return m_hex.group(1).lower()
            except Exception:
                pass
    return ""


def download_file_resume(
    url: str,
    dest: Path,
    expected_size: int = 0,
    max_retries: int = 3,
    expected_sha256: str = "",
) -> Path:
    """Downloads a file with HTTP Range resume, mid-stream retry recovery, SHA256 verification, and CI-safe progress."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    expected_sha = (expected_sha256 or "").strip().lower()
    is_tty = bool(sys.stdout.isatty())

    def _verify_sha(p: Path) -> bool:
        if not expected_sha:
            return True
        actual = _compute_file_sha256(p)
        if actual == expected_sha:
            print(f"    SHA256 verified: {actual[:16]}...")
            return True
        print(f"    [CHECKSUM MISMATCH] {p.name}: expected {expected_sha[:16]}..., got {actual[:16]}...")
        return False

    for attempt in range(max_retries):
        existing = dest.stat().st_size if dest.exists() else 0
        if expected_size and existing == expected_size:
            if _verify_sha(dest):
                print(f"  Already complete: {dest.name}")
                return dest
            dest.unlink(missing_ok=True)
            existing = 0
        if expected_size and existing > expected_size:
            print(f"  Resetting corrupted partial file {dest.name} ({existing} > {expected_size} bytes)...")
            dest.unlink(missing_ok=True)
            existing = 0

        extra_headers: Dict[str, str] = {}
        mode = "wb"
        if existing > 0:
            extra_headers["Range"] = f"bytes={existing}-"
            mode = "ab"
            print(f"  Resuming {dest.name} from {existing // (1024*1024)} MB...")
        elif attempt == 0:
            print(f"  Downloading {dest.name}...")
        else:
            print(f"  Retrying {dest.name} (attempt {attempt + 1}/{max_retries})...")

        headers = _build_http_headers(url, extra_headers)
        req = urllib.request.Request(url, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=120)
        except urllib.error.HTTPError as e:
            if e.code == 416:
                if expected_size and existing == expected_size and _verify_sha(dest):
                    return dest
                dest.unlink(missing_ok=True)
                continue
            if e.code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                time.sleep(2.0 * (2 ** attempt))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionResetError, http.client.HTTPException):
            if attempt + 1 < max_retries:
                time.sleep(2.0 * (2 ** attempt))
                continue
            raise

        try:
            with resp, open(dest, mode) as f:
                cl = resp.headers.get("Content-Length")
                total = (
                    existing + int(cl)
                    if (cl and cl.isdigit() and resp.status == 206)
                    else (int(cl) if (cl and cl.isdigit()) else expected_size)
                )
                downloaded = existing if resp.status == 206 else 0
                if resp.status == 200 and mode == "ab":
                    f.seek(0)
                    f.truncate()
                last_print = 0.0
                next_milestone = 25
                while True:
                    chunk = resp.read(1024 * 512)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    now = time.time()
                    if is_tty:
                        if now - last_print > 0.25:
                            if total:
                                pct = min(100, int(downloaded * 100 / total))
                                print(f"\r    {pct:3d}% ({downloaded / (1024**3):.2f} / {total / (1024**3):.2f} GiB)", end="", flush=True)
                            else:
                                print(f"\r    {downloaded / (1024**2):.1f} MB", end="", flush=True)
                            last_print = now
                    elif total:
                        pct = min(100, int(downloaded * 100 / total))
                        if pct >= next_milestone and next_milestone < 100:
                            print(f"    {pct:3d}% ({downloaded / (1024**3):.2f} / {total / (1024**3):.2f} GiB)", flush=True)
                            next_milestone += 25
                f.flush()
            if expected_size and dest.stat().st_size < expected_size:
                if attempt + 1 < max_retries:
                    print(f"\n  Connection dropped at {dest.stat().st_size / (1024**3):.2f} GiB — resuming automatically...")
                    time.sleep(2.0 * (attempt + 1))
                    continue
                raise RuntimeError(
                    f"Download incomplete for {dest.name}: got {dest.stat().st_size} of {expected_size} bytes."
                )
            if not _verify_sha(dest):
                dest.unlink(missing_ok=True)
                if attempt + 1 < max_retries:
                    continue
                raise RuntimeError(f"SHA256 checksum verification failed for {dest.name}.")
            prefix = "\r" if is_tty else ""
            print(f"{prefix}    Done: {dest.name} ({downloaded / (1024**3):.2f} GiB)            ")
            return dest
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionResetError, http.client.HTTPException):
            if attempt + 1 < max_retries:
                print(f"\n  Network hiccup while downloading {dest.name} — resuming automatically...")
                time.sleep(2.0 * (attempt + 1))
                continue
            raise
    return dest


# ==============================================================================
# Duplicate & Existing Installation Detectors (All OSs)
# ==============================================================================

def find_all_executables(names: List[str], extra_paths: List[Path]) -> List[Path]:
    found: List[Path] = []
    seen_real = set()

    def add_if_valid(p: Path):
        try:
            if p.exists() and p.is_file():
                rp = str(p.resolve())
                if rp not in seen_real:
                    seen_real.add(rp)
                    found.append(p)
        except Exception:
            pass

    for n in names:
        if platform.system().lower() == "windows":
            try:
                out = subprocess.check_output(["where.exe", n], text=True, stderr=subprocess.DEVNULL)
                for line in out.splitlines():
                    add_if_valid(Path(line.strip()))
            except Exception:
                pass
        else:
            try:
                out = subprocess.check_output(["which", "-a", n], text=True, stderr=subprocess.DEVNULL)
                for line in out.splitlines():
                    add_if_valid(Path(line.strip()))
            except Exception:
                pass

    for ep in extra_paths:
        add_if_valid(ep)
    return found


def classify_install_source(path: Path, pkg_name: str, sys_info: Dict[str, str]) -> str:
    s = str(path).lower()
    os_name = sys_info["os"]
    if os_name == "linux":
        if sys_info["family"] == "arch" and str(path).startswith("/usr/bin"):
            if subprocess.run(["pacman", "-Qo", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                return "pacman"
        if sys_info["family"] == "debian" and str(path).startswith("/usr/bin"):
            if subprocess.run(["dpkg", "-S", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                return "apt/dpkg"
        if sys_info["family"] in ("redhat", "suse") and str(path).startswith("/usr/bin"):
            if subprocess.run(["rpm", "-qf", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                return "rpm"
        if "/home/" in s and "/.opencode/" in s:
            return "curl-opencode"
        if "/.pi/" in s:
            return "pi-installer"
        if "node_modules" in s or "/npm" in s:
            return "npm"
        if "/.local/" in s:
            return "local-user"
        if str(path).startswith("/usr/local/"):
            return "manual-or-curl (/usr/local)"
    elif os_name == "darwin":
        if "/homebrew/" in s or "/opt/homebrew/" in s or "/cellar/" in s:
            return "brew"
        if "/.opencode/" in s:
            return "curl-opencode"
        if "/.pi/" in s:
            return "pi-installer"
        if "node_modules" in s or "/npm" in s:
            return "npm"
        if "/applications/" in s:
            return "app-bundle"
    elif os_name == "windows":
        if "npm" in s:
            return "npm"
        if "scoop" in s:
            return "scoop"
        if "\\.pi\\" in s:
            return "pi-installer"
        if "program files" in s or "programs\\ollama" in s:
            return "winget-or-installer"
        if "appdata\\local" in s:
            return "localappdata"
    return f"other ({path})"


def detect_component_installs(sys_info: Dict[str, str]) -> Dict[str, List[Dict]]:
    os_name = sys_info["os"]
    la_env = os.environ.get("LOCALAPPDATA", "")
    pf_env = os.environ.get("ProgramFiles", "")
    la = Path(la_env) if la_env else None
    pf = Path(pf_env) if pf_env else None

    # 1. OpenCode CLI
    opencode_extras: List[Path] = [
        Path.home() / ".opencode" / "bin" / ("opencode.exe" if os_name == "windows" else "opencode"),
    ]
    if os_name == "linux":
        opencode_extras += [
            Path.home() / ".local" / "bin" / "opencode",
            Path("/usr/local/bin/opencode"),
            Path.home() / ".npm-global" / "bin" / "opencode",
        ]
    elif os_name == "darwin":
        opencode_extras += [
            Path("/opt/homebrew/bin/opencode"),
            Path("/usr/local/bin/opencode"),
            Path.home() / ".npm-global" / "bin" / "opencode",
        ]
    elif os_name == "windows" and la:
        opencode_extras.append(la / "OpenCode" / "bin" / "opencode.exe")

    cli_names = ["opencode", "opencode.cmd"] if os_name == "windows" else ["opencode"]
    cli_paths = find_all_executables(cli_names, opencode_extras)
    cli_list = [{"path": p, "source": classify_install_source(p, "opencode", sys_info)} for p in cli_paths]

    # 2. OpenCode Desktop GUI
    gui_list: List[Dict] = []
    seen_gui = set()

    def _add_gui(p: Path, src: str) -> None:
        key = str(p.resolve()) if p.exists() else str(p)
        if key not in seen_gui:
            seen_gui.add(key)
            gui_list.append({"path": p, "source": src})

    if os_name == "linux":
        for p in (Path("/usr/bin/opencode-desktop"), Path("/usr/bin/OpenCode")):
            if p.exists():
                _add_gui(p, classify_install_source(p, "opencode-desktop", sys_info))
        for p, src in [
            (Path.home() / ".local" / "bin" / "opencode-desktop.AppImage", "appimage"),
            (Path("/opt/OpenCode/opencode-desktop"), "opt-pkg"),
        ]:
            if p.exists():
                _add_gui(p, src)
        if shutil.which("flatpak"):
            out = subprocess.run(["flatpak", "list", "--app", "--columns=application"], text=True, capture_output=True).stdout
            for line in out.splitlines():
                app_id = line.strip()
                if app_id and "opencode" in app_id.lower():
                    _add_gui(Path(f"flatpak:{app_id}"), "flatpak")
    elif os_name == "darwin":
        for p in (Path("/Applications/OpenCode.app"), Path("/Applications/OpenCode Desktop.app"), Path.home() / "Applications" / "OpenCode.app"):
            if p.exists():
                _add_gui(p, "brew-cask-or-dmg")
    elif os_name == "windows":
        win_gui_candidates: List[Path] = []
        if la:
            win_gui_candidates += [la / "OpenCode" / "OpenCode.exe", la / "Programs" / "OpenCode" / "OpenCode.exe"]
        if pf:
            win_gui_candidates.append(pf / "OpenCode" / "OpenCode.exe")
        for p in win_gui_candidates:
            if p.exists():
                _add_gui(p, "windows-gui")

    # 3. Ollama
    ollama_extras: List[Path] = []
    if os_name == "linux":
        ollama_extras += [Path("/usr/bin/ollama"), Path("/usr/local/bin/ollama")]
    elif os_name == "darwin":
        ollama_extras += [
            Path("/opt/homebrew/bin/ollama"),
            Path("/usr/local/bin/ollama"),
            Path("/Applications/Ollama.app/Contents/Resources/ollama"),
        ]
    elif os_name == "windows":
        if la:
            ollama_extras.append(la / "Programs" / "Ollama" / "ollama.exe")
        if pf:
            ollama_extras.append(pf / "Ollama" / "ollama.exe")
    ollama_paths = find_all_executables(["ollama"], ollama_extras)
    ollama_list = [{"path": p, "source": classify_install_source(p, "ollama", sys_info)} for p in ollama_paths]
    if os_name == "darwin" and Path("/Applications/Ollama.app").exists() and not any("Ollama.app" in str(x["path"]) for x in ollama_list):
        ollama_list.append({"path": Path("/Applications/Ollama.app"), "source": "app-bundle"})

    # 4. llama.cpp (llama-server)
    llama_extras: List[Path] = []
    if os_name == "linux":
        llama_extras += [
            Path("/usr/bin/llama-server"),
            Path("/usr/local/bin/llama-server"),
            Path.home() / ".local" / "bin" / "llama-server",
            Path.home() / ".local" / "opt" / "llama.cpp" / "llama-server",
        ]
    elif os_name == "darwin":
        llama_extras += [
            Path("/opt/homebrew/bin/llama-server"),
            Path("/usr/local/bin/llama-server"),
            Path.home() / ".local" / "bin" / "llama-server",
            Path.home() / ".local" / "opt" / "llama.cpp" / "llama-server",
        ]
    elif os_name == "windows" and la:
        llama_extras.append(la / "llama.cpp" / "llama-server.exe")
    llama_paths = find_all_executables(["llama-server"], llama_extras)
    llama_list = [{"path": p, "source": classify_install_source(p, "llama-cpp", sys_info)} for p in llama_paths]

    # 5. Oppi (Pi coding agent CLI + Hugging Face Oppi extension)
    ap_env = os.environ.get("APPDATA", "")
    ap = Path(ap_env) if ap_env else None
    pi_extras: List[Path] = [
        Path.home() / ".pi" / "bin" / ("pi.exe" if os_name == "windows" else "pi"),
    ]
    if os_name == "linux":
        pi_extras += [
            Path.home() / ".local" / "bin" / "pi",
            Path("/usr/local/bin/pi"),
            Path.home() / ".npm-global" / "bin" / "pi",
        ]
    elif os_name == "darwin":
        pi_extras += [
            Path("/opt/homebrew/bin/pi"),
            Path("/usr/local/bin/pi"),
            Path.home() / ".local" / "bin" / "pi",
            Path.home() / ".npm-global" / "bin" / "pi",
        ]
    elif os_name == "windows" and ap:
        pi_extras += [ap / "npm" / "pi.cmd", ap / "npm" / "pi.exe"]
    pi_names = ["pi.cmd", "pi.exe", "pi"] if os_name == "windows" else ["pi"]
    pi_paths = find_all_executables(pi_names, pi_extras)
    oppi_list = [{"path": p, "source": classify_install_source(p, "pi", sys_info)} for p in pi_paths]

    # 6. DeepSeek Harness (dsh CLI / Web UI)
    dsh_extras: List[Path] = []
    if os_name == "linux":
        dsh_extras += [
            Path.home() / ".local" / "bin" / "dsh",
            Path("/usr/local/bin/dsh"),
            Path.home() / ".npm-global" / "bin" / "dsh",
        ]
    elif os_name == "darwin":
        dsh_extras += [
            Path("/opt/homebrew/bin/dsh"),
            Path("/usr/local/bin/dsh"),
            Path.home() / ".local" / "bin" / "dsh",
            Path.home() / ".npm-global" / "bin" / "dsh",
        ]
    elif os_name == "windows" and ap:
        dsh_extras += [ap / "npm" / "dsh.cmd", ap / "npm" / "dsh.exe"]
    dsh_names = ["dsh.cmd", "dsh.exe", "dsh"] if os_name == "windows" else ["dsh"]
    dsh_paths = find_all_executables(dsh_names, dsh_extras)
    dsh_list = [{"path": p, "source": classify_install_source(p, "dsh", sys_info)} for p in dsh_paths]

    # 7. Oppi Desktop GUI (pi-gui)
    oppi_gui_list: List[Dict] = []
    seen_oppi_gui = set()

    def _add_oppi_gui(p: Path, src: str) -> None:
        key = str(p.resolve()) if p.exists() else str(p)
        if key not in seen_oppi_gui:
            seen_oppi_gui.add(key)
            oppi_gui_list.append({"path": p, "source": src})

    if os_name == "linux":
        for p in (Path("/usr/bin/pi-gui"), Path("/usr/local/bin/pi-gui")):
            if p.exists():
                _add_oppi_gui(p, classify_install_source(p, "pi-gui", sys_info))
        for p, src in [
            (Path.home() / ".local" / "bin" / "pi-gui.AppImage", "appimage"),
            (Path("/opt/pi-gui/pi-gui"), "opt-pkg"),
        ]:
            if p.exists():
                _add_oppi_gui(p, src)
    elif os_name == "darwin":
        for p in (
            Path("/Applications/pi-gui.app"),
            Path("/Applications/Pi GUI.app"),
            Path.home() / "Applications" / "pi-gui.app",
        ):
            if p.exists():
                _add_oppi_gui(p, "brew-cask-or-dmg")
    elif os_name == "windows":
        pi_gui_win: List[Path] = []
        if la:
            pi_gui_win += [
                la / "Programs" / "pi-gui" / "pi-gui.exe",
                la / "pi-gui" / "pi-gui.exe",
            ]
        if pf:
            pi_gui_win.append(pf / "pi-gui" / "pi-gui.exe")
        for p in pi_gui_win:
            if p.exists():
                _add_oppi_gui(p, "windows-gui")

    # 8. DeepSeek Harness Desktop GUI (dsh-tauri / Web UI desktop launcher)
    dsh_gui_list: List[Dict] = []
    seen_dsh_gui = set()

    def _add_dsh_gui(p: Path, src: str) -> None:
        key = str(p.resolve()) if p.exists() else str(p)
        if key not in seen_dsh_gui:
            seen_dsh_gui.add(key)
            dsh_gui_list.append({"path": p, "source": src})

    if os_name == "linux":
        for p in (
            Path("/usr/bin/deepseek-harness-desktop"),
            Path("/usr/bin/dsh-desktop"),
            Path("/usr/local/bin/deepseek-harness-desktop"),
        ):
            if p.exists():
                _add_dsh_gui(p, classify_install_source(p, "deepseek-harness-desktop", sys_info))
        for p, src in [
            (Path.home() / ".local" / "bin" / "deepseek-harness-desktop.AppImage", "appimage"),
            (Path.home() / ".local" / "bin" / "dsh-web-gui", "web-launcher"),
            (Path("/opt/deepseek-harness-desktop/deepseek-harness-desktop"), "opt-pkg"),
        ]:
            if p.exists():
                _add_dsh_gui(p, src)
    elif os_name == "darwin":
        for p in (
            Path("/Applications/DeepSeek Harness.app"),
            Path("/Applications/DeepSeek Harness Desktop.app"),
            Path("/Applications/DSH Desktop.app"),
            Path.home() / "Applications" / "DeepSeek Harness.app",
            Path.home() / "Applications" / "DeepSeek Harness Web.command",
        ):
            if p.exists():
                _add_dsh_gui(p, "web-launcher" if p.suffix == ".command" else "brew-cask-or-dmg")
    elif os_name == "windows":
        dsh_gui_win: List[Path] = []
        if la:
            dsh_gui_win += [
                la / "DeepSeek Harness" / "deepseek-harness-desktop.exe",
                la / "DeepSeek Harness" / "DeepSeek Harness.exe",
                la / "Programs" / "DeepSeek Harness" / "DeepSeek Harness.exe",
                la / "Programs" / "dsh-desktop" / "dsh-desktop.exe",
                la / "DeepSeek Harness" / "DeepSeek-Harness-Web.bat",
            ]
        if pf:
            dsh_gui_win += [
                pf / "DeepSeek Harness" / "DeepSeek Harness.exe",
                pf / "DeepSeek Harness" / "deepseek-harness-desktop.exe",
            ]
        for p in dsh_gui_win:
            if p.exists():
                _add_dsh_gui(p, "web-launcher" if p.suffix == ".bat" else "windows-gui")

    return {
        "opencode_cli": cli_list,
        "opencode_desktop": gui_list,
        "oppi": oppi_list,
        "oppi_desktop": oppi_gui_list,
        "deepseek_harness": dsh_list,
        "deepseek_desktop": dsh_gui_list,
        "ollama": ollama_list,
        "llamacpp": llama_list,
    }


def _is_safe_remove_path(p: Path) -> bool:
    """Prevents catastrophic deletions of root, /usr, /etc, or home directory."""
    try:
        rp = p.resolve() if p.exists() else p
    except Exception:
        rp = p
    forbidden = {
        Path("/"),
        Path("/usr"),
        Path("/usr/bin"),
        Path("/usr/local"),
        Path("/usr/local/bin"),
        Path("/var"),
        Path("/var/lib"),
        Path("/etc"),
        Path("/opt"),
        Path("/Applications"),
        Path.home().resolve(),
        Path.home(),
    }
    if rp in forbidden or len(rp.parts) < 2:
        return False
    return True


def _safe_remove_path(p: Path, require_sudo_if_needed: bool = True) -> bool:
    """Safely removes a file, symlink (without following to external target), or directory."""
    if not p.exists() and not p.is_symlink():
        return True
    if not p.is_symlink() and not _is_safe_remove_path(p):
        print(f"  [SAFETY] Refusing to remove protected path: {p}")
        return False
    try:
        if p.is_symlink() or p.is_file():
            p.unlink(missing_ok=True)
        elif p.is_dir():
            shutil.rmtree(p)
        return True
    except PermissionError:
        if require_sudo_if_needed and not _AUTO_YES and platform.system().lower() != "windows":
            if p.is_symlink():
                return run_cmd(["sudo", "rm", "-f", str(p)], check=False) == 0
            return run_cmd(["sudo", "rm", "-rf", str(p)], check=False) == 0
        print(f"  [WARNING] Permission denied removing {p}" + (" (skipped in unattended --yes mode)" if _AUTO_YES else ""))
        return False
    except Exception as e:
        print(f"  [WARNING] Could not remove {p}: {e}")
        return False


def remove_component_installation(comp_name: str, item: Dict, sys_info: Dict[str, str]) -> bool:
    """
    Consistently removes a single installation of a component across package managers and OSes.
    Used by both duplicate cleanup (Option 4) and full/selective uninstall (Option 9).
    """
    p: Path = item["path"]
    src = item["source"]
    os_name = sys_info["os"]
    print(f"  Removing {comp_name}: {p} [{src}]...")

    try:
        if src == "pacman":
            pkgs: List[str] = []
            out = subprocess.run(["pacman", "-Qoq", str(p)], text=True, capture_output=True)
            if out.returncode == 0 and out.stdout.strip():
                pkgs.extend(out.stdout.strip().splitlines())
            if comp_name == "ollama":
                for extra in ("ollama-vulkan", "ollama-cuda", "ollama-rocm", "ollama"):
                    if extra not in pkgs and subprocess.run(["pacman", "-Qq", extra], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                        pkgs.append(extra)
            elif comp_name == "llamacpp":
                for extra in ("llama-cpp", "llama.cpp"):
                    if extra not in pkgs and subprocess.run(["pacman", "-Qq", extra], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                        pkgs.append(extra)
            if not pkgs:
                print(f"  [SAFETY] Could not verify owning pacman package for {p}; skipping package removal.")
                return False
            rc = run_cmd(["sudo", "pacman", "-Rns", "--noconfirm"] + pkgs, check=False)
            if rc != 0:
                run_cmd(["sudo", "pacman", "-R", "--noconfirm"] + pkgs, check=False)
            if comp_name == "llamacpp":
                for ggml_pkg in ("ggml-hip", "ggml-vulkan", "ggml-cuda", "ggml-sycl", "ggml-blas"):
                    if subprocess.run(["pacman", "-Qq", ggml_pkg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                        run_cmd(["sudo", "pacman", "-Rns", "--noconfirm", ggml_pkg], check=False)
            return True

        if src == "apt/dpkg":
            out = subprocess.run(["dpkg", "-S", str(p)], text=True, capture_output=True)
            pkg = out.stdout.split(":", 1)[0].strip() if (out.returncode == 0 and ":" in out.stdout) else ""
            if pkg:
                if run_cmd(["sudo", "apt-get", "purge", "-y", pkg], check=False) != 0:
                    run_cmd(["sudo", "dpkg", "-r", pkg], check=False)
                return True

        if src == "rpm":
            out = subprocess.run(["rpm", "-qf", "--qf", "%{NAME}\n", str(p)], text=True, capture_output=True)
            pkg = out.stdout.strip().splitlines()[0] if (out.returncode == 0 and out.stdout.strip()) else ""
            if pkg:
                pm = "dnf" if shutil.which("dnf") else ("zypper" if shutil.which("zypper") else "")
                if pm == "dnf":
                    run_cmd(["sudo", "dnf", "remove", "-y", pkg], check=False)
                elif pm == "zypper":
                    run_cmd(["sudo", "zypper", "remove", "-y", pkg], check=False)
                else:
                    run_cmd(["sudo", "rpm", "-e", pkg], check=False)
                return True

        if src == "npm":
            if comp_name == "oppi":
                _run_npm_global(sys_info, "uninstall", ["@mariozechner/pi-coding-agent", "@earendil-works/pi-coding-agent"], check=False, installed_path=p)
            elif comp_name == "deepseek_harness":
                _run_npm_global(sys_info, "uninstall", ["@deepseek-ai/dsh"], check=False, installed_path=p)
            else:
                _run_npm_global(sys_info, "uninstall", ["@opencode/cli", "opencode-ai"], check=False, installed_path=p)
            return True

        if src == "pi-installer":
            if p.exists() or p.is_symlink():
                _safe_remove_path(p)
            pi_bin_dir = Path.home() / ".pi" / "bin"
            if pi_bin_dir.exists():
                _safe_remove_path(pi_bin_dir)
            return True

        if src == "brew":
            if comp_name == "llamacpp":
                run_cmd(["brew", "uninstall", "llama.cpp"], check=False)
            elif comp_name == "ollama":
                run_cmd(["brew", "uninstall", "--cask", "ollama"], check=False)
                run_cmd(["brew", "uninstall", "ollama"], check=False)
            elif comp_name == "opencode_cli":
                run_cmd(["brew", "uninstall", "anomalyco/tap/opencode-v2"], check=False)
                run_cmd(["brew", "uninstall", "opencode"], check=False)
            elif comp_name == "opencode_desktop":
                run_cmd(["brew", "uninstall", "--cask", "opencode-desktop"], check=False)
            return True

        if src == "brew-cask-or-dmg":
            if shutil.which("brew"):
                if comp_name == "opencode_desktop":
                    run_cmd(["brew", "uninstall", "--cask", "opencode-desktop"], check=False)
                elif comp_name == "oppi_desktop":
                    run_cmd(["brew", "uninstall", "--cask", "pi-gui"], check=False)
            if p.exists():
                _safe_remove_path(p)
            return True

        if src == "flatpak":
            app_id = str(p).split("flatpak:", 1)[1] if str(p).startswith("flatpak:") else "io.opencode.Desktop"
            run_cmd(["flatpak", "uninstall", "-y", app_id], check=False)
            return True

        if src == "scoop":
            pkg = {"ollama": "ollama", "llamacpp": "llama.cpp", "opencode_cli": "opencode"}.get(comp_name, comp_name)
            run_cmd(["scoop", "uninstall", pkg], check=False)
            return True

        if src == "winget-or-installer" and os_name == "windows":
            winget_ids = {
                "ollama": "Ollama.Ollama",
                "llamacpp": "ggml.llamacpp",
            }
            if comp_name in winget_ids and shutil.which("winget"):
                run_cmd(["winget", "uninstall", "--id", winget_ids[comp_name], "-e", "--silent"], check=False)
            if p.exists():
                _safe_remove_path(p.parent if p.parent.name.lower() in ("ollama", "llama.cpp", "opencode") else p, require_sudo_if_needed=False)
            return True

        if src == "curl-opencode":
            oc_home = Path.home() / ".opencode"
            if oc_home.exists():
                _safe_remove_path(oc_home)
            if p.exists() or p.is_symlink():
                _safe_remove_path(p)
            return True

        if src in ("appimage", "web-launcher"):
            _safe_remove_path(p)
            desktop_map = {
                "opencode_desktop": "opencode-desktop.desktop",
                "oppi_desktop": "pi-gui.desktop",
                "deepseek_desktop": "deepseek-harness-desktop.desktop",
            }
            d_name = desktop_map.get(comp_name)
            if d_name:
                desktop_entry = Path.home() / ".local" / "share" / "applications" / d_name
                if desktop_entry.exists():
                    _safe_remove_path(desktop_entry)
            return True

        if src == "opt-pkg" and os_name == "linux":
            target = p.parent if p.parent.name.lower() == "opencode" else p
            _safe_remove_path(target)
            return True

        if src == "app-bundle" and os_name == "darwin":
            bundle = next((anc for anc in [p] + list(p.parents) if anc.name.endswith(".app")), p)
            _safe_remove_path(bundle)
            return True

        if str(p).startswith("/usr/local/") and os_name != "windows":
            _safe_remove_path(p)
            if comp_name == "ollama" and Path("/usr/local/lib/ollama").exists():
                _safe_remove_path(Path("/usr/local/lib/ollama"))
            return True

        # Fallback: direct user-local / Windows AppData removal
        if p.exists() or p.is_symlink():
            if os_name == "windows" and p.parent.name.lower() in ("llama.cpp", "opencode", "ollama"):
                _safe_remove_path(p.parent, require_sudo_if_needed=False)
            else:
                _safe_remove_path(p)
        if comp_name == "llamacpp" and src == "local-user":
            _safe_remove_path(Path.home() / ".local" / "opt" / "llama.cpp")
            for tool in ("llama-server", "llama-cli"):
                tp = Path.home() / ".local" / "bin" / tool
                if tp.exists() or tp.is_symlink():
                    _safe_remove_path(tp)
        return True
    except Exception as e:
        print(f"    Warning removing {p}: {e}")
        return False


def cleanup_duplicate_component(name: str, installs: List[Dict], sys_info: Dict[str, str]) -> None:
    if len(installs) <= 1:
        return
    print(f"\n  [DUPLICATES DETECTED] Multiple installations of {name}:")
    for idx, item in enumerate(installs, 1):
        print(f"    {idx}) {item['path']}  [{item['source']}]")
    if _AUTO_YES:
        print(f"  [auto] Unattended mode: skipping duplicate removal for {name} (run Option 4 interactively to clean up).")
        return
    ans = input(f"  Keep ONE and clean up duplicates for {name}? Enter number to KEEP (or Enter to skip): ").strip()
    if not ans.isdigit() or not (1 <= int(ans) <= len(installs)):
        return
    keep_idx = int(ans) - 1

    for idx, item in enumerate(installs):
        if idx == keep_idx:
            continue
        remove_component_installation(name, item, sys_info)


def get_tool_version(cmd: str, installs: Optional[List[Dict]] = None) -> str:
    path = None
    if installs:
        path = str(installs[0]["path"])
    else:
        path = shutil.which(cmd)
    if not path or not Path(path).exists():
        return "Not installed"
    try:
        env = dict(os.environ)
        if cmd == "llama-server":
            lib_dir = _find_bundled_llama_lib_dir(path)
            if lib_dir:
                env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
        out = subprocess.check_output([path, "--version"], text=True, stderr=subprocess.STDOUT, timeout=5, env=env).strip()
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if not lines:
            return "Installed"
        # Ollama prints a warning line before "client version is X.Y.Z" when the daemon is stopped
        for ln in lines:
            m_ver = re.search(r'(?:client\s+version\s+is|ollama\s+version\s+is)\s+([0-9][^\s]*)', ln, re.I)
            if m_ver:
                return f"v{m_ver.group(1)}"
        non_warn = [ln for ln in lines if not ln.lower().startswith("warning:")]
        chosen = non_warn[0] if non_warn else lines[-1]
        return chosen[:60]
    except Exception:
        return "Installed"


# ==============================================================================
# Ollama & llama-server Install / Update / Lifecycle
# ==============================================================================

def ollama_api_up() -> bool:
    try:
        http_get_json(f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/tags", timeout=2)
        return True
    except Exception:
        return False


def llama_server_up() -> bool:
    try:
        http_get_json(f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1/models", timeout=2)
        return True
    except Exception:
        return False


def ensure_ollama_running(sys_info: Dict[str, str]) -> bool:
    if ollama_api_up():
        return True
    os_name = sys_info["os"]
    if os_name == "linux":
        started = False
        if shutil.which("systemctl"):
            rc = run_cmd(["sudo", "systemctl", "enable", "--now", "ollama"], check=False)
            started = (rc == 0)
        if not started and shutil.which("ollama"):
            subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif os_name == "darwin":
        if Path("/Applications/Ollama.app").exists():
            run_cmd(["open", "-a", "Ollama"], check=False)
        elif shutil.which("ollama"):
            subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif os_name == "windows" and shutil.which("ollama"):
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    for _ in range(15):
        if ollama_api_up():
            return True
        time.sleep(1)
    return False


def get_configured_ollama_keep_alive(sys_info: Dict[str, str]) -> Optional[str]:
    """Reads the configured OLLAMA_KEEP_ALIVE override if present on the current OS."""
    os_name = sys_info["os"]
    if os_name == "linux":
        override = Path("/etc/systemd/system/ollama.service.d/override.conf")
        if override.exists():
            try:
                txt = override.read_text(encoding="utf-8", errors="ignore")
                m = re.search(r'OLLAMA_KEEP_ALIVE=([^"\s]+)', txt)
                if m:
                    return m.group(1)
            except Exception:
                pass
    elif os_name == "darwin":
        val = run_capture(["launchctl", "getenv", "OLLAMA_KEEP_ALIVE"])
        if val:
            return val
    elif os_name == "windows":
        val = os.environ.get("OLLAMA_KEEP_ALIVE")
        if val:
            return val
    return None


def _pacman_pkg_available(pkg: str) -> bool:
    if not shutil.which("pacman"):
        return False
    return subprocess.run(
        ["pacman", "-Si", pkg],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode == 0


def configure_ollama_env(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    ctx_size: int = 32768,
    kv_type: str = "q8_0",
    keep_alive: str = DEFAULT_OLLAMA_KEEP_ALIVE,
    hw_profile: Optional[Dict] = None,
) -> None:
    hw = hw_profile or {}
    is_cpu_only = (
        gpu_vendor == "cpu"
        or (gpu_vendor == "nvidia" and not hw.get("has_cuda", True) and not hw.get("has_vulkan", False))
    )
    use_flash_attn = not is_cpu_only
    eff_kv = kv_type if use_flash_attn else "f16"

    fa_label = "Flash Attention" if use_flash_attn else "CPU mode (no Flash Attention)"
    print(f"\n==> Configuring Ollama ({ctx_size} ctx, {fa_label}, {eff_kv} KV, keep_alive={keep_alive})...")
    env_vars = {
        "OLLAMA_CONTEXT_LENGTH": str(ctx_size),
        "OLLAMA_FLASH_ATTENTION": "1" if use_flash_attn else "0",
        "OLLAMA_KEEP_ALIVE": str(keep_alive),
        "OLLAMA_MAX_LOADED_MODELS": "1",
    }
    if use_flash_attn:
        env_vars["OLLAMA_KV_CACHE_TYPE"] = eff_kv

    if gpu_vendor == "amd":
        # Only force Vulkan when ROCm is not installed; only enable iGPU flag on unified APUs
        if not hw.get("has_rocm", False) and sys_info["os"] != "darwin":
            env_vars["OLLAMA_VULKAN"] = "1"
        if hw.get("is_unified", False):
            env_vars["OLLAMA_IGPU_ENABLE"] = "1"
    elif gpu_vendor == "intel" and sys_info["os"] != "darwin" and hw.get("has_vulkan", True):
        env_vars["OLLAMA_VULKAN"] = "1"
    elif is_cpu_only:
        env_vars["OLLAMA_NUM_PARALLEL"] = "1"

    os_name = sys_info["os"]
    if os_name == "linux" and shutil.which("systemctl"):
        # UMask=0022 ensures newly pulled Ollama blobs are readable by user-level llama-server
        lines = ["[Service]", "UMask=0022"] + [f'Environment="{k}={v}"' for k, v in env_vars.items()]
        content = "\n".join(lines) + "\n"
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".conf") as tf:
            tf.write(content)
            tmp = tf.name
        try:
            run_cmd(["sudo", "mkdir", "-p", "/etc/systemd/system/ollama.service.d"])
            run_cmd(["sudo", "cp", tmp, "/etc/systemd/system/ollama.service.d/override.conf"])
            run_cmd(["sudo", "systemctl", "daemon-reload"])
            run_cmd(["sudo", "systemctl", "enable", "--now", "ollama"])
            run_cmd(["sudo", "systemctl", "restart", "ollama"])
        finally:
            Path(tmp).unlink(missing_ok=True)
    elif os_name == "darwin":
        for k, v in env_vars.items():
            run_cmd(["launchctl", "setenv", k, v], check=False)
        if not use_flash_attn:
            run_cmd(["launchctl", "unsetenv", "OLLAMA_KV_CACHE_TYPE"], check=False)
    elif os_name == "windows":
        for k, v in env_vars.items():
            run_cmd(["setx", k, v], check=False)
        print("  Note: On Windows, open a NEW terminal window (and restart Ollama if running) so updated OLLAMA_* variables take effect.")


def install_or_update_ollama(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    existing: List[Dict],
    ctx_size: int = 32768,
    kv_type: str = "q8_0",
    keep_alive: str = DEFAULT_OLLAMA_KEEP_ALIVE,
    hw_profile: Optional[Dict] = None,
) -> None:
    is_update = len(existing) > 0
    hw = hw_profile if hw_profile is not None else detect_hardware_profile(sys_info, get_ram_gb(), gpu_vendor)
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} Ollama ({hw.get('accel_backend', gpu_vendor)})...")

    if len(existing) > 1:
        cleanup_duplicate_component("ollama", existing, sys_info)
        existing = detect_component_installs(sys_info)["ollama"]

    os_name = sys_info["os"]
    family = sys_info["family"]
    src = existing[0]["source"] if existing else ""

    if os_name == "linux":
        if src == "pacman" or (not existing and family == "arch"):
            pkgs = ["ollama"]
            if gpu_vendor == "amd":
                if hw.get("has_rocm") and _pacman_pkg_available("ollama-rocm"):
                    pkgs.append("ollama-rocm")
                elif _pacman_pkg_available("ollama-vulkan"):
                    pkgs += ["ollama-vulkan", "vulkan-radeon", "vulkan-tools"]
                elif _pacman_pkg_available("ollama-rocm"):
                    pkgs.append("ollama-rocm")
            elif gpu_vendor == "nvidia":
                if _pacman_pkg_available("ollama-cuda"):
                    pkgs.append("ollama-cuda")
            elif gpu_vendor == "intel":
                if _pacman_pkg_available("ollama-vulkan"):
                    pkgs += ["ollama-vulkan", "vulkan-intel", "vulkan-tools"]
            run_cmd(["sudo", "pacman", "-Syu" if is_update else "-S", "--needed"] + pkgs)
        else:
            run_shell("curl -fsSL https://ollama.com/install.sh | sh")
        configure_ollama_env(
            sys_info,
            gpu_vendor,
            ctx_size=ctx_size,
            kv_type=kv_type,
            keep_alive=keep_alive,
            hw_profile=hw,
        )

    elif os_name == "darwin":
        if src == "brew" or (not existing and shutil.which("brew")):
            if is_update:
                run_cmd(["brew", "upgrade", "--cask", "ollama"], check=False)
                run_cmd(["brew", "upgrade", "ollama"], check=False)
            elif run_cmd(["brew", "install", "--cask", "ollama"], check=False) != 0:
                run_cmd(["brew", "install", "ollama"])
        else:
            stage_dir = get_download_staging_dir() / "installers"
            tmp_zip = stage_dir / "Ollama-darwin.zip"
            download_file_resume("https://ollama.com/download/Ollama-darwin.zip", tmp_zip)
            if Path("/Applications/Ollama.app").exists():
                shutil.rmtree("/Applications/Ollama.app", ignore_errors=True)
            _safe_extract_archive(tmp_zip, Path("/Applications"))
            tmp_zip.unlink(missing_ok=True)
        configure_ollama_env(
            sys_info,
            gpu_vendor,
            ctx_size=ctx_size,
            kv_type=kv_type,
            keep_alive=keep_alive,
            hw_profile=hw,
        )

    elif os_name == "windows":
        if shutil.which("winget"):
            verb = "upgrade" if is_update else "install"
            rc = run_cmd(["winget", verb, "--id", "Ollama.Ollama", "-e", "--silent"], check=False)
            if rc != 0 and not is_update:
                tmp_exe = Path(tempfile.gettempdir()) / "OllamaSetup.exe"
                download_file_resume("https://ollama.com/download/OllamaSetup.exe", tmp_exe)
                run_cmd([str(tmp_exe), "/VERYSILENT", "/NORESTART"])
        else:
            tmp_exe = Path(tempfile.gettempdir()) / "OllamaSetup.exe"
            download_file_resume("https://ollama.com/download/OllamaSetup.exe", tmp_exe)
            run_cmd([str(tmp_exe), "/VERYSILENT", "/NORESTART"])
        configure_ollama_env(
            sys_info,
            gpu_vendor,
            ctx_size=ctx_size,
            kv_type=kv_type,
            keep_alive=keep_alive,
            hw_profile=hw,
        )


def fetch_latest_llamacpp_release_with_assets() -> Dict:
    rels = http_get_json("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10")
    for rel in rels:
        if rel.get("assets"):
            return rel
    raise RuntimeError("No ggml-org/llama.cpp release assets found.")


def add_windows_user_path(bin_dir: Path) -> None:
    ps = (
        f"$p = [Environment]::GetEnvironmentVariable('Path', 'User'); "
        f"if ($p -notlike '*{bin_dir}*') {{ "
        f"[Environment]::SetEnvironmentVariable('Path', \"$p;{bin_dir}\", 'User') }}"
    )
    run_cmd(["powershell", "-NoProfile", "-Command", ps], check=False)


def _select_llamacpp_release_asset(
    assets: List[Dict],
    os_name: str,
    arch: str,
    gpu_vendor: str,
    hw: Dict,
) -> Tuple[Optional[Dict], Optional[Dict]]:
    """
    Selects the best prebuilt ggml-org/llama.cpp archive for (os, arch, gpu_vendor, hw_profile).
    Returns (main_asset, extra_runtime_asset) where extra_runtime_asset is e.g. Windows cudart DLL bundle.
    """
    def pick_asset(kws_list: List[List[str]], exclude: Optional[List[str]] = None, allow_cudart: bool = False) -> Optional[Dict]:
        ex = exclude or []
        for kws in kws_list:
            for a in assets:
                n = a["name"].lower()
                if n.endswith(".sha256"):
                    continue
                if not allow_cudart and "cudart" in n:
                    continue
                if any(bad in n for bad in ex):
                    continue
                if all(k in n for k in kws):
                    return a
        return None

    cuda_ver = hw.get("cuda_version")
    cuda_major = cuda_ver[0] if isinstance(cuda_ver, (tuple, list)) and cuda_ver else 0
    has_cuda = bool(hw.get("has_cuda", False))
    has_rocm = bool(hw.get("has_rocm", False))
    has_sycl = bool(hw.get("has_sycl", False))
    has_vulkan = bool(hw.get("has_vulkan", False))

    asset = None
    extra_asset = None

    if os_name == "linux":
        if arch == "arm64":
            if gpu_vendor == "nvidia" and has_cuda:
                cuda_order = [["ubuntu", "cuda", "13", "arm64"], ["ubuntu", "cuda", "12", "arm64"], ["ubuntu", "cuda", "arm64"]] if cuda_major >= 13 else [["ubuntu", "cuda", "12", "arm64"], ["ubuntu", "cuda", "arm64"]]
                asset = pick_asset(cuda_order + [["ubuntu", "vulkan", "arm64"], ["ubuntu", "arm64"]])
            elif gpu_vendor == "cpu":
                asset = pick_asset([["ubuntu", "arm64"]], exclude=["vulkan", "cuda", "rocm", "sycl"]) or pick_asset([["ubuntu", "arm64"]])
            else:
                asset = pick_asset([["ubuntu", "vulkan", "arm64"], ["ubuntu", "arm64"]])
        elif gpu_vendor == "nvidia":
            if has_cuda:
                if cuda_major >= 13:
                    cuda_order = [["ubuntu", "cuda", "13", "x64"], ["ubuntu", "cuda", "12", "x64"], ["ubuntu", "cuda", "x64"]]
                else:
                    # Driver supports CUDA 12.x (or unknown): avoid CUDA 13 binary mismatch crashes
                    cuda_order = [["ubuntu", "cuda", "12", "x64"], ["ubuntu", "cuda", "x64"], ["ubuntu", "cuda", "13", "x64"]]
                asset = pick_asset(cuda_order + [["ubuntu", "vulkan", "x64"]])
            elif has_vulkan:
                asset = pick_asset([["ubuntu", "vulkan", "x64"], ["ubuntu", "x64"]])
            else:
                asset = pick_asset([["ubuntu", "x64"]], exclude=["cuda", "rocm", "vulkan", "sycl"]) or pick_asset([["ubuntu", "x64"]])
        elif gpu_vendor == "amd":
            if has_rocm:
                asset = pick_asset([["ubuntu", "rocm", "x64"], ["ubuntu", "hip", "x64"], ["ubuntu", "vulkan", "x64"]])
            else:
                asset = pick_asset([["ubuntu", "vulkan", "x64"], ["ubuntu", "rocm", "x64"]])
        elif gpu_vendor == "intel":
            if has_sycl:
                asset = pick_asset([["ubuntu", "sycl", "x64"], ["ubuntu", "vulkan", "x64"], ["ubuntu", "x64"]])
            else:
                asset = pick_asset([["ubuntu", "vulkan", "x64"], ["ubuntu", "sycl", "x64"], ["ubuntu", "x64"]])
        else:
            asset = pick_asset([["ubuntu", "x64"]], exclude=["cuda", "rocm", "vulkan", "sycl"]) or pick_asset([["ubuntu", "vulkan", "x64"], ["ubuntu", "x64"]])

    elif os_name == "darwin":
        asset = pick_asset([["macos", "arm64"]] if arch == "arm64" else [["macos", "x64"]])

    elif os_name == "windows":
        if gpu_vendor == "nvidia":
            if has_cuda:
                if cuda_major >= 13:
                    cuda_order = [["win", "cuda", "13", arch], ["win", "cuda", "12", arch], ["win", "cuda", arch]]
                else:
                    cuda_order = [["win", "cuda", "12", arch], ["win", "cuda", arch], ["win", "cuda", "13", arch]]
                asset = pick_asset(cuda_order + [["win", "vulkan", arch]])
                if asset and "cuda" in asset["name"].lower():
                    # Match the corresponding cudart runtime DLL zip so CUDA builds work even without full CUDA Toolkit
                    m_cv = re.search(r'cuda[-_]?(\d+(?:\.\d+)?)', asset["name"].lower())
                    if m_cv:
                        cv_tag = m_cv.group(1)
                        extra_asset = pick_asset([["cudart", "win", "cuda", cv_tag, arch], ["cudart", "win", cv_tag, arch]], allow_cudart=True)
                    if not extra_asset:
                        extra_asset = pick_asset([["cudart", "win", "cuda", arch]], allow_cudart=True)
            elif has_vulkan:
                asset = pick_asset([["win", "vulkan", arch], ["win", "cpu", arch]])
            else:
                asset = pick_asset([["win", "cpu", arch], ["win", "vulkan", arch]])
        elif gpu_vendor == "amd":
            if has_rocm:
                asset = pick_asset([["win", "hip", arch], ["win", "rocm", arch], ["win", "vulkan", arch]])
            else:
                asset = pick_asset([["win", "vulkan", arch], ["win", "hip", arch], ["win", "rocm", arch]])
        elif gpu_vendor == "intel":
            if has_sycl:
                asset = pick_asset([["win", "sycl", arch], ["win", "vulkan", arch], ["win", "cpu", arch]])
            else:
                asset = pick_asset([["win", "vulkan", arch], ["win", "sycl", arch], ["win", "cpu", arch]])
        else:
            asset = pick_asset([["win", "cpu", arch]], exclude=["cuda", "rocm", "hip", "vulkan", "sycl"]) or pick_asset([["win", "cpu", arch], ["win", "vulkan", arch]])
        if not asset:
            asset = pick_asset([["win", "vulkan", arch], ["win", "cpu", arch]])

    return asset, extra_asset


def install_or_update_llamacpp(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    existing: List[Dict],
    hw_profile: Optional[Dict] = None,
) -> None:
    is_update = len(existing) > 0
    hw = hw_profile if hw_profile is not None else detect_hardware_profile(sys_info, get_ram_gb(), gpu_vendor)
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} llama.cpp (llama-server — {hw.get('accel_backend', gpu_vendor)})...")

    if len(existing) > 1:
        cleanup_duplicate_component("llamacpp", existing, sys_info)
        existing = detect_component_installs(sys_info)["llamacpp"]

    os_name = sys_info["os"]
    family = sys_info["family"]
    arch = sys_info["arch"]
    src = existing[0]["source"] if existing else ""

    if os_name == "linux" and (src == "pacman" or (not existing and family == "arch")):
        # Support both CachyOS-style (`llama-cpp` + `ggml-*`) and standard Arch-style (`llama.cpp-*`) packages
        if _pacman_pkg_available("llama-cpp"):
            backend_pkg = "ggml-blas"
            if gpu_vendor == "amd":
                has_hip = subprocess.run(["pacman", "-Qi", "ggml-hip"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
                has_vk = subprocess.run(["pacman", "-Qi", "ggml-vulkan"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
                if has_hip:
                    backend_pkg = "ggml-hip"
                elif has_vk:
                    backend_pkg = "ggml-vulkan"
                elif _pacman_pkg_available("ggml-hip") and _pacman_pkg_available("ggml-vulkan"):
                    ram_hint = get_ram_gb()
                    t_gib = get_amd_ttm_target_gib(ram_hint)
                    default_b = "1" if hw.get("has_rocm") else "2"
                    print("\n  Select AMD GPU backend for llama-server on Arch/CachyOS:")
                    print(f"    1) ROCm (ggml-hip)      — Best for ROCm-installed / high-memory workloads (up to {t_gib} GiB GTT)")
                    print("    2) Vulkan (ggml-vulkan) — Lighter install, works out of the box on all AMD GPUs/APUs")
                    b_ch = prompt_input(f"  Choose [1/2] (default {default_b}): ", default=default_b)
                    backend_pkg = "ggml-hip" if b_ch == "1" else "ggml-vulkan"
                elif _pacman_pkg_available("ggml-vulkan"):
                    backend_pkg = "ggml-vulkan"
            elif gpu_vendor == "nvidia" and hw.get("has_cuda", True) and _pacman_pkg_available("ggml-cuda"):
                backend_pkg = "ggml-cuda"
            elif gpu_vendor == "intel":
                if hw.get("has_sycl") and _pacman_pkg_available("ggml-sycl"):
                    backend_pkg = "ggml-sycl"
                elif _pacman_pkg_available("ggml-vulkan"):
                    backend_pkg = "ggml-vulkan"

            pkgs = ["llama-cpp", backend_pkg]
            if gpu_vendor == "amd" and backend_pkg == "ggml-vulkan":
                pkgs.append("vulkan-radeon")
            elif gpu_vendor == "intel" and backend_pkg == "ggml-vulkan":
                pkgs.append("vulkan-intel")
            run_cmd(["sudo", "pacman", "-Syu" if is_update else "-S", "--needed"] + pkgs)
            return

        # Standard Arch repo package names (`llama.cpp-cuda`, `llama.cpp-vulkan`, `llama.cpp-hip`, `llama.cpp-sycl`, `llama.cpp`)
        arch_candidates: List[str] = []
        if gpu_vendor == "nvidia" and hw.get("has_cuda", True):
            arch_candidates = ["llama.cpp-cuda", "llama.cpp-vulkan", "llama.cpp"]
        elif gpu_vendor == "amd":
            arch_candidates = (["llama.cpp-hip", "llama.cpp-vulkan", "llama.cpp"] if hw.get("has_rocm") else ["llama.cpp-vulkan", "llama.cpp-hip", "llama.cpp"])
        elif gpu_vendor == "intel":
            arch_candidates = (["llama.cpp-sycl", "llama.cpp-vulkan", "llama.cpp"] if hw.get("has_sycl") else ["llama.cpp-vulkan", "llama.cpp-sycl", "llama.cpp"])
        else:
            arch_candidates = ["llama.cpp"]
        chosen_arch_pkg = next((p for p in arch_candidates if _pacman_pkg_available(p)), None)
        if chosen_arch_pkg:
            pkgs = [chosen_arch_pkg]
            if chosen_arch_pkg == "llama.cpp-vulkan":
                if gpu_vendor == "amd":
                    pkgs.append("vulkan-radeon")
                elif gpu_vendor == "intel":
                    pkgs.append("vulkan-intel")
            run_cmd(["sudo", "pacman", "-Syu" if is_update else "-S", "--needed"] + pkgs)
            return

    if os_name == "darwin" and (src == "brew" or (not existing and shutil.which("brew"))):
        run_cmd(["brew", "upgrade" if is_update else "install", "llama.cpp"], check=False)
        return

    # On Windows, winget's ggml.llamacpp may not match CUDA/ROCm/SYCL GPU backends; use winget only for CPU or existing winget installs
    if os_name == "windows" and ((src == "winget-or-installer") or (not existing and gpu_vendor == "cpu")) and shutil.which("winget"):
        verb = "upgrade" if is_update else "install"
        if run_cmd(["winget", verb, "--id", "ggml.llamacpp", "-e", "--silent"], check=False) == 0:
            return

    # Universal prebuilt binary install/update in-place (matched to OS, CPU arch, GPU vendor & driver capabilities)
    rel = fetch_latest_llamacpp_release_with_assets()
    assets = rel.get("assets", [])
    asset, extra_asset = _select_llamacpp_release_asset(assets, os_name, arch, gpu_vendor, hw)

    if not asset:
        raise RuntimeError(f"No matching prebuilt llama.cpp release asset found for {os_name}/{arch}/{gpu_vendor}.")

    print(f"  Selected release asset: {asset['name']}")
    stage_dir = get_download_staging_dir() / "installers"
    stage_dir.mkdir(parents=True, exist_ok=True)
    tmp_pkg = stage_dir / asset["name"]
    asset_sha = _get_asset_sha256(asset, assets)
    download_file_resume(asset["browser_download_url"], tmp_pkg, asset.get("size", 0), expected_sha256=asset_sha)

    if os_name == "windows":
        target = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "llama.cpp"
        target.mkdir(parents=True, exist_ok=True)
        _safe_extract_archive(tmp_pkg, target)
        tmp_pkg.unlink(missing_ok=True)
        if extra_asset and not shutil.which("nvcc"):
            print(f"  Downloading companion CUDA runtime DLLs: {extra_asset['name']}")
            tmp_extra = stage_dir / extra_asset["name"]
            extra_sha = _get_asset_sha256(extra_asset, assets)
            download_file_resume(extra_asset["browser_download_url"], tmp_extra, extra_asset.get("size", 0), expected_sha256=extra_sha)
            _safe_extract_archive(tmp_extra, target)
            tmp_extra.unlink(missing_ok=True)
        add_windows_user_path(target)
    else:
        # Atomic staging + rollback so a failed extract never destroys a working llama.cpp install
        opt_base = Path.home() / ".local" / "opt"
        opt_base.mkdir(parents=True, exist_ok=True)
        opt_dir = opt_base / "llama.cpp"
        opt_new = opt_base / "llama.cpp.new"
        opt_prev = opt_base / "llama.cpp.prev"
        if opt_new.exists():
            shutil.rmtree(opt_new, ignore_errors=True)
        if opt_prev.exists():
            shutil.rmtree(opt_prev, ignore_errors=True)
        try:
            opt_new.mkdir(parents=True, exist_ok=True)
            _safe_extract_archive(tmp_pkg, opt_new)
            if not any(exe.is_file() for exe in opt_new.rglob("llama-server")):
                raise RuntimeError(f"Extracted archive {asset['name']} did not contain a llama-server binary.")
            if opt_dir.exists():
                opt_dir.rename(opt_prev)
            opt_new.rename(opt_dir)
            bin_dir = Path.home() / ".local" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            for tool in ("llama-server", "llama-cli"):
                for exe in opt_dir.rglob(tool):
                    if exe.is_file():
                        exe.chmod(0o755)
                        link = bin_dir / tool
                        link.unlink(missing_ok=True)
                        link.symlink_to(exe)
                        break
            if opt_prev.exists():
                shutil.rmtree(opt_prev, ignore_errors=True)
            tmp_pkg.unlink(missing_ok=True)
        except Exception:
            if opt_new.exists():
                shutil.rmtree(opt_new, ignore_errors=True)
            if not opt_dir.exists() and opt_prev.exists():
                opt_prev.rename(opt_dir)
            raise


def _find_bundled_llama_lib_dir(llama_bin: str) -> Optional[str]:
    try:
        resolved_dir = Path(llama_bin).resolve().parent
        if any(resolved_dir.glob("libllama*.so*")) or any(resolved_dir.glob("libggml*.so*")):
            return str(resolved_dir)
    except Exception:
        pass
    return None


def _probe_llama_server_flags(llama_bin: str) -> Dict[str, object]:
    """Probes `llama-server --help` so incompatible CLI flags never cause silent startup crashes."""
    flags: Dict[str, object] = {
        "has_models_dir": True,
        "has_models_max": True,
        "flash_attn_mode": "on",
        "has_cache_type": True,
        "has_jinja": True,
        "has_no_mmproj_offload": False,
        "has_ngl": True,
        "has_fit": False,
        "has_threads": True,
    }
    try:
        env = dict(os.environ)
        lib_dir = _find_bundled_llama_lib_dir(llama_bin)
        if lib_dir:
            env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
        out = subprocess.check_output(
            [llama_bin, "--help"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=8,
            env=env,
        )
        flags["has_models_dir"] = "--models-dir" in out
        flags["has_models_max"] = "--models-max" in out
        if re.search(r'--flash-attn\s+[\[\{<]?on\b', out):
            flags["flash_attn_mode"] = "on"
        elif "--flash-attn" in out:
            flags["flash_attn_mode"] = "bare"
        else:
            flags["flash_attn_mode"] = "none"
        flags["has_cache_type"] = ("--cache-type-k" in out and "--cache-type-v" in out)
        flags["has_jinja"] = "--jinja" in out
        flags["has_no_mmproj_offload"] = "--no-mmproj-offload" in out
        flags["has_ngl"] = ("-ngl" in out or "--n-gpu-layers" in out)
        flags["has_fit"] = ("--fit " in out or "--fit\n" in out or "-fit" in out)
        flags["has_threads"] = ("-t," in out or "--threads" in out)
    except Exception:
        pass
    return flags


def _build_llama_server_args(
    llama_bin: str,
    mdir: Path,
    ctx_size: int = 32768,
    kv_type: str = "q8_0",
    gpu_vendor: str = "",
    safe_mode: bool = False,
    hw_profile: Optional[Dict] = None,
) -> Tuple[List[str], Optional[str]]:
    flags = _probe_llama_server_flags(llama_bin)
    hw = hw_profile or {}
    is_cpu_only = (
        gpu_vendor == "cpu"
        or (gpu_vendor == "nvidia" and not hw.get("has_cuda", True) and not hw.get("has_vulkan", False))
    )
    eff_ctx = min(ctx_size, 32768) if safe_mode else ctx_size
    if safe_mode and ctx_size <= 32768:
        eff_ctx = max(4096, ctx_size // 2)

    args: List[str] = [
        llama_bin,
        "--host", LLAMA_HOST,
        "--port", str(LLAMA_PORT),
    ]

    if flags["has_models_dir"]:
        args += ["--models-dir", str(mdir)]
        if flags["has_models_max"]:
            args += ["--models-max", "1"]
    else:
        # Fallback for older llama-server builds without router mode
        first_model: Optional[Path] = None
        first_mmproj: Optional[Path] = None
        for f in sorted(mdir.rglob("*.gguf")):
            if "mmproj" not in f.name.lower() and f.exists():
                first_model = f
                for p in f.parent.glob("*mmproj*.gguf"):
                    if p.exists():
                        first_mmproj = p
                        break
                break
        if first_model:
            print("  Note: Installed llama-server does not support --models-dir router mode; launching single model.")
            print("        Update llama.cpp via Option 2 -> 5 for multi-model router mode.")
            args += ["-m", str(first_model)]
            if first_mmproj:
                args += ["--mmproj", str(first_mmproj)]

    args += ["--ctx-size", str(eff_ctx)]

    # Flash Attention + KV cache quantization:
    # llama-server requires Flash Attention to be enabled when using quantized V cache (q8_0 / q4_0).
    fa_enabled = False
    if not is_cpu_only:
        if flags["flash_attn_mode"] == "on":
            args += ["--flash-attn", "on"]
            fa_enabled = True
        elif flags["flash_attn_mode"] == "bare":
            args += ["--flash-attn"]
            fa_enabled = True

    eff_kv = ("q8_0" if safe_mode else kv_type) if fa_enabled else "f16"
    if flags["has_cache_type"]:
        args += ["--cache-type-k", eff_kv, "--cache-type-v", eff_kv]

    if flags["has_ngl"]:
        args += ["-ngl", "0" if is_cpu_only else "999"]

    # On discrete GPUs with limited VRAM (< 48 GiB), enable --fit on (when supported) so oversized models auto-fit without OOM
    if not is_cpu_only and not hw.get("is_unified", False) and flags.get("has_fit"):
        vram = float(hw.get("vram_gb", 0.0) or 0.0)
        if 0 < vram < 48:
            args += ["--fit", "on"]

    # On CPU-only machines, pin threads to physical cores to prevent SMT contention
    if is_cpu_only and flags.get("has_threads"):
        phys = int(hw.get("physical_cores") or max(1, (os.cpu_count() or 4) // 2))
        args += ["-t", str(max(1, phys))]

    if flags["has_jinja"]:
        args += ["--jinja"]
    # Prevents AMD ROCm/HIP MUL_MAT crashes on multimodal models (e.g., devstral-small-2, gemma4)
    if (gpu_vendor == "amd" or (safe_mode and not is_cpu_only)) and flags["has_no_mmproj_offload"]:
        args += ["--no-mmproj-offload"]

    return args, _find_bundled_llama_lib_dir(llama_bin)


def _verify_llama_models_readable(mdir: Path) -> Tuple[int, List[str]]:
    """Checks GGUF files/symlinks in llama-models and repairs Ollama blob read permissions if needed."""
    issues: List[str] = []
    if not mdir.exists():
        return 0, [f"Models directory {mdir} does not exist"]

    unreadable_found = False
    for gguf in sorted(mdir.rglob("*.gguf")):
        if gguf.is_symlink() and not gguf.exists():
            issues.append(f"Broken symlink: {gguf}")
        elif not os.access(gguf, os.R_OK):
            unreadable_found = True
            issues.append(f"Unreadable GGUF (permission denied): {gguf}")

    if unreadable_found and platform.system().lower() == "linux":
        for st in find_ollama_model_stores():
            ensure_linux_ollama_store_readable(st)
        # Re-check after permission fix
        issues = []
        for gguf in sorted(mdir.rglob("*.gguf")):
            if gguf.is_symlink() and not gguf.exists():
                issues.append(f"Broken symlink: {gguf}")
            elif not os.access(gguf, os.R_OK):
                issues.append(f"Unreadable GGUF (permission denied): {gguf}")

    readable_models = [
        f for f in mdir.rglob("*.gguf")
        if "mmproj" not in f.name.lower() and f.exists() and os.access(f, os.R_OK)
    ]
    return len(readable_models), issues


def _print_llama_server_recent_logs(sys_info: Dict[str, str], lines: int = 25) -> str:
    os_name = sys_info["os"]
    if os_name == "linux" and shutil.which("journalctl"):
        print(f"\n  --- Last {lines} lines of `journalctl --user -u llama-server` ---")
        out = subprocess.run(
            ["journalctl", "--user", "-u", "llama-server", "-n", str(lines), "--no-pager"],
            text=True,
            capture_output=True,
        )
        if out.stdout.strip():
            text = out.stdout.rstrip()
            print(text)
            return text
    if LLAMA_LOG_FILE.exists():
        tail = LLAMA_LOG_FILE.read_text(errors="ignore").splitlines()[-lines:]
        if tail:
            text = "\n".join(tail)
            print(f"\n  --- Last {len(tail)} lines of {LLAMA_LOG_FILE} ---")
            print(text)
            return text
    return ""


def _check_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def configure_and_start_llama_server(
    sys_info: Dict[str, str],
    existing: List[Dict],
    ctx_size: int = 32768,
    kv_type: str = "q8_0",
    gpu_vendor: str = "",
    safe_mode: bool = False,
    hw_profile: Optional[Dict] = None,
) -> bool:
    llama_bin = str(existing[0]["path"]) if existing else shutil.which("llama-server")
    if not llama_bin:
        fb = Path.home() / ".local" / "bin" / "llama-server"
        llama_bin = str(fb) if fb.exists() else None
    if not llama_bin:
        print("  llama-server binary not found yet. Install llama.cpp via Option 1 or Option 2 first.")
        return False

    mdir = get_llama_models_dir()
    mdir.mkdir(parents=True, exist_ok=True)
    model_count, model_issues = _verify_llama_models_readable(mdir)
    for iss in model_issues:
        print(f"  [WARNING] {iss}")
    if model_count == 0:
        print(f"  Note: No readable .gguf models found in {mdir} yet (router mode will start empty until models are linked).")

    args, ld_lib_dir = _build_llama_server_args(
        llama_bin=llama_bin,
        mdir=mdir,
        ctx_size=ctx_size,
        kv_type=kv_type,
        gpu_vendor=gpu_vendor,
        safe_mode=safe_mode,
        hw_profile=hw_profile,
    )

    os_name = sys_info["os"]
    log_file = LLAMA_LOG_FILE
    log_file.parent.mkdir(parents=True, exist_ok=True)

    started_via_systemd = False
    if os_name == "linux" and shutil.which("systemctl"):
        unit_dir = Path.home() / ".config" / "systemd" / "user"
        unit_dir.mkdir(parents=True, exist_ok=True)
        unit_path = unit_dir / "llama-server.service"
        exec_line = " ".join(f'"{a}"' if " " in a else a for a in args)
        env_line = f'Environment="LD_LIBRARY_PATH={ld_lib_dir}"\n' if ld_lib_dir else ""
        unit_path.write_text(
            "[Unit]\n"
            "Description=llama-server (llama.cpp Router Mode for OpenCode)\n"
            "After=network-online.target\n"
            "StartLimitIntervalSec=0\n\n"
            "[Service]\n"
            "Type=simple\n"
            f"WorkingDirectory={mdir}\n"
            f"{env_line}"
            f"ExecStart={exec_line}\n"
            "Restart=on-failure\n"
            "RestartSec=3\n\n"
            "[Install]\n"
            "WantedBy=default.target\n",
            encoding="utf-8",
        )
        rc_reload = run_cmd(["systemctl", "--user", "daemon-reload"], check=False)
        if rc_reload == 0:
            run_cmd(["systemctl", "--user", "reset-failed", "llama-server"], check=False)
            run_cmd(["systemctl", "--user", "enable", "llama-server"], check=False)
            rc_start = run_cmd(["systemctl", "--user", "restart", "llama-server"], check=False)
            started_via_systemd = (rc_start == 0)

    if os_name == "linux" and not started_via_systemd:
        print("  Note: systemd --user unavailable; starting llama-server directly in background...")
        run_cmd(["pkill", "-x", "llama-server"], check=False)
        time.sleep(0.5)
        env = dict(os.environ)
        if ld_lib_dir:
            env["LD_LIBRARY_PATH"] = f"{ld_lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
        with open(log_file, "wb") as lf:
            subprocess.Popen(args, stdout=lf, stderr=lf, cwd=str(mdir), env=env, start_new_session=True)
    elif os_name == "darwin":
        plist_dir = Path.home() / "Library" / "LaunchAgents"
        plist_dir.mkdir(parents=True, exist_ok=True)
        plist_path = plist_dir / "com.opencode.llama-server.plist"
        arr = "\n".join(f"        <string>{a}</string>" for a in args)
        plist_path.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>\n'
            '    <key>Label</key><string>com.opencode.llama-server</string>\n'
            f'    <key>ProgramArguments</key><array>\n{arr}\n    </array>\n'
            '    <key>RunAtLoad</key><true/>\n    <key>KeepAlive</key><true/>\n'
            '</dict></plist>\n',
            encoding="utf-8",
        )
        run_cmd(["launchctl", "unload", str(plist_path)], check=False)
        run_cmd(["launchctl", "load", "-w", str(plist_path)])
    elif os_name == "windows":
        ps_script = mdir / "start-llama-server.ps1"
        arg_str = ", ".join(f'"{a}"' for a in args[1:])
        ps_script.write_text(f'Start-Process -FilePath "{llama_bin}" -ArgumentList @({arg_str}) -WindowStyle Hidden\n', encoding="utf-8")
        subprocess.run(["taskkill", "/F", "/IM", "llama-server.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    elif os_name != "linux":
        with open(log_file, "wb") as lf:
            subprocess.Popen(args, stdout=lf, stderr=lf, cwd=str(mdir))

    for _ in range(30):
        if llama_server_up():
            return True
        time.sleep(0.5)

    print(f"\n  [ERROR] llama-server did not answer on http://{LLAMA_HOST}:{LLAMA_PORT}/v1/models.")
    if _check_port_in_use(LLAMA_HOST, LLAMA_PORT):
        print(f"  Port {LLAMA_PORT} IS open, but did not return valid llama-server JSON (another app may be using port {LLAMA_PORT}).")
    _print_llama_server_recent_logs(sys_info, lines=25)

    if not safe_mode:
        safe_ctx = min(ctx_size, 32768) if ctx_size > 32768 else max(4096, ctx_size // 2)
        safe_desc = f"{safe_ctx} ctx, f16 KV, CPU" if gpu_vendor == "cpu" else f"{safe_ctx} ctx, q8_0 KV, --no-mmproj-offload"
        if prompt_yes_no(f"\n  Retry starting llama-server in Safe Mode ({safe_desc})?", default=True):
            return configure_and_start_llama_server(
                sys_info=sys_info,
                existing=existing,
                ctx_size=ctx_size,
                kv_type="f16" if gpu_vendor == "cpu" else "q8_0",
                gpu_vendor=gpu_vendor,
                safe_mode=True,
                hw_profile=hw_profile,
            )
    return False


def test_chat_endpoint_inference(
    base_url: str,
    model_id: str,
    api_key: str = "no-key",
    timeout: int = 90,
) -> Tuple[bool, str]:
    """Runs a tiny OpenAI-compatible chat completion smoke test against a local inference server."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = json.dumps({
        "model": model_id,
        "messages": [{"role": "user", "content": "Reply with only the number: 3*5="}],
        "max_tokens": 16,
        "temperature": 0,
    }).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            choices = body.get("choices") or []
            content = ""
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                content = (msg.get("content") or msg.get("reasoning_content") or "").strip()
            return True, content[:80] if content else "(empty response, HTTP 200 OK)"
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        return False, f"HTTP {e.code}: {err_body or e.reason}"
    except Exception as e:
        return False, str(e)


def test_llama_server_inference(model_id: str, timeout: int = 90) -> Tuple[bool, str]:
    """Runs a tiny chat completion smoke test against llama-server to verify model loading & inference."""
    return test_chat_endpoint_inference(
        f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1",
        model_id,
        api_key="no-key",
        timeout=timeout,
    )


def test_ollama_inference(model_id: str, timeout: int = 90) -> Tuple[bool, str]:
    """Runs a tiny chat completion smoke test against Ollama's OpenAI-compatible /v1 endpoint."""
    return test_chat_endpoint_inference(
        f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/v1",
        model_id,
        api_key="ollama",
        timeout=timeout,
    )


def diagnose_and_repair_connection(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    installs: Dict[str, List[Dict]],
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> None:
    """Diagnoses and fixes OpenCode ECONNREFUSED / GGUF mismatch / llama-server / Ollama issues."""
    ram_gb = get_ram_gb()
    hw = hw_profile if hw_profile is not None else detect_hardware_profile(sys_info, ram_gb, gpu_vendor)
    hw_rec = recommend_hardware_defaults(ram_gb, gpu_vendor, hw)
    backend = state.get("backend", "both")
    ctx_size = state.get("ctx_size", hw_rec["ctx_size"])
    kv_type = state.get("kv_type", hw_rec["kv_type"])
    local_only = state.get("local_only", False)
    default_provider = state.get("default_provider", "ollama")
    accel_label = hw.get("accel_backend", gpu_vendor)
    safe_ctx = min(ctx_size, 32768) if ctx_size > 32768 else max(4096, ctx_size // 2)

    print("\n" + "=" * 78)
    print("  AI Harnesses & Engine Connection Diagnostics / Auto-Repair")
    print("=" * 78)

    cfg_path = OPENCODE_CONFIG_DIR / "opencode.json"
    cfg_provider = None
    cfg_model = None
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            m = cfg.get("model")
            if isinstance(m, dict):
                cfg_provider = m.get("providerID")
                cfg_model = m.get("model")
            elif isinstance(m, str) and "/" in m:
                cfg_provider, cfg_model = m.split("/", 1)
            print(f"  OpenCode config : {cfg_path}")
            print(f"  Configured model: {cfg_provider}/{cfg_model}" if cfg_provider else "  Configured model: (not set)")
            provs = cfg.get("providers") or cfg.get("provider") or {}
            if isinstance(provs, dict):
                for pid, pdata in provs.items():
                    if isinstance(pdata, dict):
                        url = (pdata.get("settings") or pdata.get("options") or {}).get("baseURL", "(default)")
                        print(f"    Provider '{pid:<10}': {url}")
        except Exception as e:
            print(f"  [WARNING] Could not parse {cfg_path}: {e}")
    elif installs.get("opencode_cli") or installs.get("opencode_desktop"):
        print(f"  [WARNING] {cfg_path} does not exist yet.")

    pi_models_path = PI_CONFIG_DIR / "models.json"
    if installs.get("oppi") or pi_models_path.exists():
        print(f"  Oppi (Pi) config: {pi_models_path if pi_models_path.exists() else 'Not synced yet'} | Plugin: {'Configured' if is_oppi_extension_configured() else 'Not registered'}")

    dsh_patch_path = DSH_CONFIG_DIR / "cordis.patch.yml"
    if installs.get("deepseek_harness") or dsh_patch_path.exists():
        print(f"  DeepSeek (dsh)  : {dsh_patch_path if dsh_patch_path.exists() else 'Not synced yet'}")

    ol_up = ollama_api_up()
    lc_up = llama_server_up()
    print(f"\n  Live Endpoints  : Ollama {'UP' if ol_up else 'DOWN'} (:{OLLAMA_PORT}) | llama-server {'UP' if lc_up else 'DOWN'} (:{LLAMA_PORT})")

    needs_llama = (backend in ("llamacpp", "both") or cfg_provider == "llama.cpp")
    needs_ollama = (backend in ("ollama", "both") or cfg_provider == "ollama")

    if needs_ollama and not ol_up and installs["ollama"]:
        print("\n==> Ollama is DOWN — starting Ollama service...")
        ol_up = ensure_ollama_running(sys_info)
        print(f"  Ollama status: {'UP' if ol_up else 'STILL DOWN'}")

    sync_res: Dict[str, List[str]] = {"linked": [], "skipped_incompatible": [], "removed_incompatible": []}
    if needs_llama:
        if not installs["llamacpp"]:
            print("\n  [ISSUE] Configured for llama.cpp, but llama-server is not installed.")
            if ol_up:
                if prompt_yes_no("  Switch harnesses to Ollama instead?", default=True):
                    state["backend"] = "ollama"
                    state["default_provider"] = "ollama"
                    save_state(state)
                    sync_all_harness_configs(sys_info, state, backend="ollama", ctx_limit=ctx_size, local_only=local_only, default_provider="ollama", fallback_model=hw_rec["default_fallback_model"])
            return

        if not lc_up:
            print("\n  [ISSUE] llama-server is DOWN on :8080 — this is why OpenCode reports ECONNREFUSED.")
            _print_llama_server_recent_logs(sys_info, lines=15)
            print("\n==> Validating shared GGUFs, checking permissions, and starting hardened llama-server...")
            sync_res = sync_shared_models_between_engines("both" if installs["ollama"] else "llamacpp")
            lc_up = configure_and_start_llama_server(
                sys_info,
                installs["llamacpp"],
                ctx_size=ctx_size,
                kv_type=kv_type,
                gpu_vendor=gpu_vendor,
                hw_profile=hw,
            )
        else:
            print("\n  llama-server is listening on :8080.")
            # Verify readable symlinks & audit GGUF compatibility (removes Ollama monolithic multimodal symlinks)
            sync_res = sync_shared_models_between_engines("both" if installs["ollama"] else "llamacpp")
            if sync_res["removed_incompatible"] or sync_res["linked"]:
                print("\n==> Restarting llama-server so /v1/models reflects the updated compatible GGUF list...")
                lc_up = configure_and_start_llama_server(
                    sys_info,
                    installs["llamacpp"],
                    ctx_size=ctx_size,
                    kv_type=kv_type,
                    gpu_vendor=gpu_vendor,
                    hw_profile=hw,
                )

    removed_set = set(sync_res["removed_incompatible"])
    target_default_provider = cfg_provider if cfg_provider in ("ollama", "llama.cpp") else default_provider
    cfg_model_removed = bool(cfg_provider == "llama.cpp" and cfg_model and cfg_model in removed_set)

    if cfg_model_removed:
        print(f"\n  [ROOT CAUSE FIXED] '{cfg_model}' was an Ollama monolithic multimodal GGUF")
        print("  (embedded vision/audio tensors inside a single blob -> causes llama.cpp")
        print("  `done_getting_tensors: wrong number of tensors` HTTP 500 errors).")
        print("  Its incompatible symlink was removed from llama-models (your Ollama weights are untouched).")
        print("  Tip: To run this model in llama.cpp too, download its split Hugging Face GGUF via Option 3 -> 2.")
        if installs["ollama"]:
            if not ol_up:
                ol_up = ensure_ollama_running(sys_info)
            if ol_up:
                print("  Switching OpenCode default provider to Ollama so this model works immediately.")
                target_default_provider = "ollama"
                state["default_provider"] = "ollama"
                if backend == "llamacpp":
                    backend = "both"
                    state["backend"] = "both"
                save_state(state)

    # Resync opencode.json with LIVE model IDs from running servers
    eff_backend = backend
    if target_default_provider == "llama.cpp" and eff_backend == "ollama" and lc_up:
        eff_backend = "both"
    elif target_default_provider == "ollama" and eff_backend == "llamacpp" and ol_up:
        eff_backend = "both"

    active_provider, active_model = sync_all_harness_configs(
        sys_info,
        state,
        backend=eff_backend,
        ctx_limit=ctx_size,
        local_only=local_only,
        default_provider=target_default_provider,
        fallback_model=hw_rec["default_fallback_model"],
    )

    if active_provider == "ollama" and ol_up:
        ol_models = get_installed_ollama_models()
        print(f"\n  Live Ollama models ({len(ol_models)}): {', '.join(ol_models[:8]) or '(none)'}")
        if ol_models:
            test_ol_model = active_model if (active_model in ol_models) else ol_models[0]
            if prompt_yes_no(f"\n  Run live inference smoke test on Ollama '{test_ol_model}'?", default=True):
                print(f"  Loading & testing '{test_ol_model}' on http://{OLLAMA_HOST}:{OLLAMA_PORT}/v1 (first load can take 15-45s)...")
                ok_ol, detail_ol = test_ollama_inference(test_ol_model)
                if ok_ol:
                    print(f"  [PASS] Ollama model responded cleanly: {detail_ol!r}")
                else:
                    print(f"  [FAIL] Ollama inference failed: {detail_ol}")

    if needs_llama and lc_up:
        live_models = get_installed_llamacpp_models()
        print(f"\n  Live llama-server models ({len(live_models)}): {', '.join(live_models[:8]) or '(none)'}")
        if not live_models and sync_res["skipped_incompatible"]:
            print("  All currently installed Ollama models use Ollama's monolithic multimodal GGUF format (Ollama-only).")
            print("  Use Ollama in OpenCode now, or download a standard split Hugging Face GGUF via Option 3 -> 2 for llama.cpp.")
        elif live_models:
            test_model = active_model if (active_provider == "llama.cpp" and active_model in live_models) else (cfg_model if (cfg_model in live_models) else live_models[0])
            if prompt_yes_no(f"\n  Run live inference smoke test on llama.cpp '{test_model}' (catches loader/{accel_label} crashes)?", default=True):
                print(f"  Loading & testing '{test_model}' on http://{LLAMA_HOST}:{LLAMA_PORT}/v1 (first load can take 15-45s)...")
                ok, detail = test_llama_server_inference(test_model)
                if ok:
                    print(f"  [PASS] Model responded cleanly: {detail!r}")
                else:
                    print(f"  [FAIL] Inference failed: {detail}")
                    logs = _print_llama_server_recent_logs(sys_info, lines=25)
                    diag_text = f"{detail}\n{logs}".lower()
                    is_tensor_mismatch = "wrong number of tensors" in diag_text
                    is_unknown_arch = "unknown model architecture" in diag_text

                    if is_tensor_mismatch:
                        print("\n  [DIAGNOSIS] `wrong number of tensors`: This GGUF has extra embedded tensors")
                        print("  (typically an Ollama monolithic multimodal blob) or is corrupted/incompatible with llama.cpp.")
                        print("  Safe Mode will NOT fix a tensor-count mismatch; use Ollama or a split Hugging Face GGUF.")
                    elif is_unknown_arch:
                        print("\n  [DIAGNOSIS] `unknown model architecture`: Your installed llama-server build is too old")
                        print("  for this model architecture. Update llama.cpp in-place to add support.")
                    else:
                        if gpu_vendor == "nvidia":
                            print("\n  Common causes on NVIDIA: VRAM OOM (context/model too large for VRAM) or CUDA driver/runtime version mismatch.")
                        elif gpu_vendor == "amd":
                            print("\n  Common causes on AMD: multimodal mmproj offload crash, oversized context KV cache OOM, or Linux TTM limit.")
                        elif gpu_vendor == "apple_silicon":
                            print("\n  Common causes on Apple Silicon: model + KV cache exceeding Metal wired memory limit.")
                        elif gpu_vendor == "intel":
                            print("\n  Common causes on Intel GPU: VRAM/shared memory OOM or Vulkan/SYCL driver mismatch.")
                        else:
                            print("\n  Common causes on CPU: model + context exceeding available RAM or incompatible binary build.")

                    safe_kv = "f16" if gpu_vendor == "cpu" else "q8_0"
                    safe_hint = f"{safe_ctx} ctx, {safe_kv} KV" + ("" if gpu_vendor == "cpu" else ", --no-mmproj-offload")
                    print(f"    1) Restart llama-server in Safe Mode ({safe_hint}) & re-test")
                    if installs["ollama"]:
                        print("    2) Switch OpenCode default provider to Ollama & smoke-test")
                    print("    3) Update llama.cpp (llama-server) in-place & restart")
                    print(f"    4) Remove failing model link '{test_model}' from llama-models & restart llama-server")
                    print("    0) Skip")
                    default_rec = "2" if (is_tensor_mismatch and installs["ollama"]) else ("3" if is_unknown_arch else "1")
                    r_ch = input(f"  Choose recovery [0-4] (default {default_rec}): ").strip() or default_rec

                    if r_ch == "1":
                        state["ctx_size"] = safe_ctx
                        state["kv_type"] = safe_kv
                        save_state(state)
                        if configure_and_start_llama_server(
                            sys_info,
                            installs["llamacpp"],
                            ctx_size=ctx_size,
                            kv_type=safe_kv,
                            gpu_vendor=gpu_vendor,
                            safe_mode=True,
                            hw_profile=hw,
                        ):
                            sync_all_harness_configs(
                                sys_info,
                                state,
                                backend=eff_backend,
                                ctx_limit=safe_ctx,
                                local_only=local_only,
                                default_provider="llama.cpp",
                                fallback_model=hw_rec["default_fallback_model"],
                            )
                            ok2, detail2 = test_llama_server_inference(test_model)
                            print(f"  Safe Mode test: {'PASS -> ' + repr(detail2) if ok2 else 'FAIL -> ' + detail2}")
                    elif r_ch == "2" and installs["ollama"]:
                        ensure_ollama_running(sys_info)
                        state["default_provider"] = "ollama"
                        if eff_backend == "llamacpp":
                            eff_backend = "both"
                            state["backend"] = "both"
                        save_state(state)
                        sync_all_harness_configs(
                            sys_info,
                            state,
                            backend=eff_backend,
                            ctx_limit=ctx_size,
                            local_only=local_only,
                            default_provider="ollama",
                            fallback_model=hw_rec["default_fallback_model"],
                        )
                        ol_models2 = get_installed_ollama_models()
                        if ol_models2:
                            ok_ol2, detail_ol2 = test_ollama_inference(ol_models2[0])
                            print(f"  Ollama smoke test ({ol_models2[0]}): {'PASS -> ' + repr(detail_ol2) if ok_ol2 else 'FAIL -> ' + detail_ol2}")
                    elif r_ch == "3":
                        install_or_update_llamacpp(sys_info, gpu_vendor, installs["llamacpp"], hw_profile=hw)
                        refreshed_lc = detect_component_installs(sys_info)["llamacpp"]
                        if configure_and_start_llama_server(
                            sys_info,
                            refreshed_lc,
                            ctx_size=ctx_size,
                            kv_type=kv_type,
                            gpu_vendor=gpu_vendor,
                            hw_profile=hw,
                        ):
                            ok3, detail3 = test_llama_server_inference(test_model)
                            print(f"  Updated llama-server test: {'PASS -> ' + repr(detail3) if ok3 else 'FAIL -> ' + detail3}")
                    elif r_ch == "4":
                        mdir = get_llama_models_dir()
                        bad_dir = mdir / test_model
                        removed_any = False
                        if bad_dir.is_dir():
                            for gf in list(bad_dir.glob("*.gguf")):
                                if gf.is_symlink():
                                    gf.unlink(missing_ok=True)
                                    removed_any = True
                            if not any(bad_dir.iterdir()):
                                bad_dir.rmdir()
                            elif not removed_any:
                                print(f"  Note: '{bad_dir}' contains standalone files (not symlinks); leaving files on disk so nothing is lost.")
                        if removed_any:
                            print(f"  Removed symlinked model '{test_model}' from {mdir} (Ollama blob untouched).")
                            configure_and_start_llama_server(
                                sys_info,
                                installs["llamacpp"],
                                ctx_size=ctx_size,
                                kv_type=kv_type,
                                gpu_vendor=gpu_vendor,
                                hw_profile=hw,
                            )
                            sync_all_harness_configs(
                                sys_info,
                                state,
                                backend=eff_backend,
                                ctx_limit=ctx_size,
                                local_only=local_only,
                                default_provider="ollama" if installs["ollama"] else "llama.cpp",
                                fallback_model=hw_rec["default_fallback_model"],
                            )
    elif needs_llama and not lc_up:
        print("\n  [STILL DOWN] llama-server failed to stay up on :8080.")
        if installs["ollama"] and prompt_yes_no("  Switch harnesses to Ollama so you can use your models right away?", default=True):
            ensure_ollama_running(sys_info)
            state["backend"] = "ollama"
            state["default_provider"] = "ollama"
            save_state(state)
            sync_all_harness_configs(sys_info, state, backend="ollama", ctx_limit=ctx_size, local_only=local_only, default_provider="ollama", fallback_model=hw_rec["default_fallback_model"])

    # Check auto-unload exit watcher & Ollama idle keep-alive so memory doesn't stay stuck after exiting OpenCode
    if state.get("auto_unload_on_exit", True) and not opencode_reaper_running(sys_info):
        print("\n==> Enabling OpenCode exit auto-unload watcher (releases GPU/RAM when OpenCode closes)...")
        install_and_start_opencode_reaper(sys_info)

    if installs["ollama"]:
        cur_ka = get_configured_ollama_keep_alive(sys_info)
        target_ka = state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE)
        if cur_ka and cur_ka != target_ka and cur_ka in ("15m", "30m", "60m", "1h", "-1"):
            print(f"\n  [NOTE] Ollama OLLAMA_KEEP_ALIVE is set to '{cur_ka}' (holds models in memory after idle).")
            if prompt_yes_no(f"  Update Ollama keep-alive to '{target_ka}' (auto-unload watcher handles immediate exit unload)?", default=True):
                configure_ollama_env(sys_info, gpu_vendor, ctx_size=ctx_size, kv_type=kv_type, keep_alive=target_ka, hw_profile=hw)

    loaded_ol = get_loaded_ollama_models() if ollama_api_up() else []
    loaded_lc = get_loaded_llamacpp_models() if llama_server_up() else []
    if loaded_ol or loaded_lc:
        ol_names = [m.get("name", "") for m in loaded_ol if m.get("name")]
        summary_parts = []
        if ol_names:
            summary_parts.append(f"Ollama: {', '.join(ol_names)}")
        if loaded_lc:
            summary_parts.append(f"llama-server: {', '.join(loaded_lc)}")
        print(f"\n  Currently loaded in memory: {' | '.join(summary_parts)}")
        if prompt_yes_no("  Unload loaded model(s) from GPU/RAM now (keeps engines running)?", default=True):
            unload_all_loaded_models(sys_info, gpu_vendor, installs, state, hw_profile=hw)

    print("\n  Tip: Restart any open `opencode`, `pi` (Oppi), or `dsh` sessions (or run `/models` / `/model`) to pick up changes.")


def stop_llama_server(sys_info: Dict[str, str]) -> None:
    os_name = sys_info["os"]
    if os_name == "linux":
        if shutil.which("systemctl"):
            run_cmd(["systemctl", "--user", "disable", "--now", "llama-server"], check=False)
        if llama_server_up():
            run_cmd(["pkill", "-x", "llama-server"], check=False)
    elif os_name == "darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.opencode.llama-server.plist"
        if plist.exists():
            run_cmd(["launchctl", "unload", str(plist)], check=False)
        if llama_server_up():
            run_cmd(["pkill", "-x", "llama-server"], check=False)
    elif os_name == "windows":
        subprocess.run(["taskkill", "/F", "/IM", "llama-server.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    for _ in range(10):
        if not llama_server_up():
            break
        time.sleep(0.5)


def stop_ollama(sys_info: Dict[str, str]) -> None:
    os_name = sys_info["os"]
    if os_name == "linux":
        if shutil.which("systemctl"):
            run_cmd(["sudo", "systemctl", "disable", "--now", "ollama.socket"], check=False)
            run_cmd(["sudo", "systemctl", "disable", "--now", "ollama"], check=False)
        if ollama_api_up():
            run_cmd(["pkill", "-x", "ollama"], check=False)
    elif os_name == "darwin":
        run_cmd(["pkill", "-x", "Ollama"], check=False)
        run_cmd(["pkill", "-x", "ollama"], check=False)
    elif os_name == "windows":
        subprocess.run(["taskkill", "/F", "/IM", "ollama.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["taskkill", "/F", "/IM", "ollama app.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    for _ in range(10):
        if not ollama_api_up():
            break
        time.sleep(0.5)


# ==============================================================================
# Model Memory Management & Auto-Unload on OpenCode Exit
# ==============================================================================

def _http_post_json(url: str, payload: Dict, timeout: int = 10) -> Tuple[bool, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", errors="ignore")
            return (200 <= r.status < 300), body
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = str(e)
        return False, f"HTTP {e.code}: {body[:200]}"
    except Exception as e:
        return False, str(e)


def get_loaded_ollama_models() -> List[Dict]:
    """Returns currently loaded models from Ollama /api/ps (empty list if idle or down)."""
    if not ollama_api_up():
        return []
    try:
        data = http_get_json(f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/ps", timeout=3)
        models = data.get("models") or []
        return [m for m in models if isinstance(m, dict) and (m.get("name") or m.get("model"))]
    except Exception:
        return []


def get_loaded_llamacpp_models() -> List[str]:
    """Returns model IDs currently loaded in llama-server router mode (empty list if idle or down)."""
    if not llama_server_up():
        return []
    try:
        data = http_get_json(f"http://{LLAMA_HOST}:{LLAMA_PORT}/models", timeout=3)
        loaded: List[str] = []
        for entry in data.get("data") or []:
            if not isinstance(entry, dict):
                continue
            mid = entry.get("id")
            if not mid:
                continue
            status = entry.get("status")
            st_val = status.get("value") if isinstance(status, dict) else (status if isinstance(status, str) else "")
            if str(st_val).lower() in ("loaded", "loading"):
                loaded.append(str(mid))
        return loaded
    except Exception:
        return []


def _get_llama_server_total_rss_mib() -> float:
    """Returns combined RSS (MiB) of all llama-server processes on Linux (0.0 on other OSes)."""
    if platform.system().lower() != "linux":
        return 0.0
    total_kb = 0
    proc_root = Path("/proc")
    if not proc_root.exists():
        return 0.0
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip()
            if comm != "llama-server":
                continue
            status_txt = (entry / "status").read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"^VmRSS:\s+(\d+)\s+kB", status_txt, re.MULTILINE)
            if m:
                total_kb += int(m.group(1))
        except Exception:
            pass
    return total_kb / 1024.0


def unload_ollama_models() -> List[str]:
    """Immediately unloads every model currently resident in Ollama VRAM/RAM."""
    loaded = get_loaded_ollama_models()
    if not loaded:
        return []
    unloaded: List[str] = []
    for entry in loaded:
        name = str(entry.get("name") or entry.get("model") or "").strip()
        if not name:
            continue
        ok, _ = _http_post_json(
            f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/generate",
            {"model": name, "prompt": "", "keep_alive": 0},
            timeout=15,
        )
        if not ok:
            ok, _ = _http_post_json(
                f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/chat",
                {"model": name, "messages": [], "keep_alive": 0},
                timeout=15,
            )
        if not ok:
            ok, _ = _http_post_json(
                f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/embed",
                {"model": name, "input": "", "keep_alive": 0},
                timeout=15,
            )
        if not ok and shutil.which("ollama"):
            ok = (run_cmd(["ollama", "stop", name], check=False) == 0)
        if ok:
            unloaded.append(name)
    return unloaded


def unload_llamacpp_models(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    installs: Dict[str, List[Dict]],
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> List[str]:
    """Unloads loaded models from llama-server router mode (or restarts llama-server cleanly if fallback needed)."""
    if not llama_server_up():
        return []
    loaded = get_loaded_llamacpp_models()
    unloaded: List[str] = []
    need_restart_fallback = False

    for mid in loaded:
        ok, _ = _http_post_json(
            f"http://{LLAMA_HOST}:{LLAMA_PORT}/models/unload",
            {"model": mid},
            timeout=20,
        )
        if ok:
            unloaded.append(mid)
        else:
            need_restart_fallback = True

    # Wait briefly and verify memory actually released; if older build / single-model mode still holds >512 MiB, restart cleanly
    if loaded:
        time.sleep(1.0)
        still_loaded = get_loaded_llamacpp_models()
        if still_loaded:
            need_restart_fallback = True
    elif _get_llama_server_total_rss_mib() > 512.0:
        need_restart_fallback = True

    if need_restart_fallback:
        print("  llama-server still holds model memory — restarting service cleanly to release GPU/RAM...")
        if installs.get("llamacpp"):
            hw_rec = recommend_hardware_defaults(get_ram_gb(), gpu_vendor, hw_profile)
            configure_and_start_llama_server(
                sys_info,
                installs["llamacpp"],
                ctx_size=state.get("ctx_size", hw_rec["ctx_size"]),
                kv_type=state.get("kv_type", hw_rec["kv_type"]),
                gpu_vendor=gpu_vendor,
                hw_profile=hw_profile,
            )
        elif sys_info["os"] == "linux" and shutil.which("systemctl"):
            run_cmd(["systemctl", "--user", "restart", "llama-server"], check=False)
        for mid in loaded:
            if mid not in unloaded:
                unloaded.append(mid)
        if not unloaded:
            unloaded.append("(llama-server worker reset)")

    return unloaded


def unload_all_loaded_models(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    installs: Dict[str, List[Dict]],
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> None:
    """Unloads all models currently loaded in Ollama and llama-server while keeping both services listening."""
    print("\n==> Unloading all loaded models from GPU/RAM (engines stay listening)...")
    ol_freed = unload_ollama_models()
    lc_freed = unload_llamacpp_models(sys_info, gpu_vendor, installs, state, hw_profile=hw_profile)

    if ol_freed:
        print(f"  Ollama unloaded      : {', '.join(ol_freed)}")
    else:
        print("  Ollama               : no models were loaded.")

    if lc_freed:
        print(f"  llama-server unloaded: {', '.join(lc_freed)}")
    else:
        print("  llama-server         : no models were loaded.")

    if sys_info["os"] == "linux" and shutil.which("free"):
        print("  Current RAM usage:")
        run_cmd(["free", "-h"], check=False)


def _build_reaper_script_source() -> str:
    """Generates the standalone stdlib-only OpenCode exit watcher script written to ~/.config/opencode/unload-on-exit.py."""
    return f'''#!/usr/bin/env python3
"""
OpenCode Model Auto-Unload Watcher
Monitors interactive OpenCode sessions (CLI & Desktop GUI) and immediately unloads
all loaded Ollama and llama-server models when the last interactive session exits.
Both engine daemons stay running with ~0 VRAM/RAM so the next OpenCode launch works seamlessly.
"""

import csv
import datetime
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Set

LLAMA_HOST = {LLAMA_HOST!r}
LLAMA_PORT = {LLAMA_PORT!r}
OLLAMA_HOST = {OLLAMA_HOST!r}
OLLAMA_PORT = {OLLAMA_PORT!r}
POLL_SECONDS = 2.0
GRACE_SECONDS = 3.0
LOG_FILE = Path({str(REAPER_LOG_FILE)!r})
SELF_PID = os.getpid()
OS_NAME = platform.system().lower()


def _log(msg: str) -> None:
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{{ts}}] {{msg}}\\n"
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 512 * 1024:
            tail = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()[-100:]
            LOG_FILE.write_text("\\n".join(tail) + "\\n", encoding="utf-8")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def _is_interactive_opencode_argv(argv: List[str], comm: str = "") -> bool:
    """Returns True for interactive OpenCode, Oppi (Pi), or DeepSeek Harness (dsh) processes, excluding daemons & this watcher."""
    if not argv and not comm:
        return False
    joined_low = " ".join(argv).lower()
    if (
        "unload-on-exit.py" in joined_low
        or "opencode-model-reaper" in joined_low
        or "full_ai_stack_installer" in joined_low
        or "ai_stack_manager.py" in joined_low
    ):
        return False
    if "llama-server" in joined_low or "com.opencode.llama-server" in joined_low:
        return False

    exe_raw = argv[0] if argv else comm
    exe_base = os.path.basename(exe_raw.replace("\\\\", "/")).lower()
    comm_low = comm.lower().strip()
    args_rest = [a.lower() for a in argv[1:]]
    if any(tok in ("--version", "-v", "--help", "-h") for tok in args_rest):
        return False

    # Ignore persistent headless OpenCode background daemons (e.g. `opencode serve --service`)
    def _is_headless_daemon(rest: List[str]) -> bool:
        if "--service" in rest:
            return True
        skip_next = False
        flags_with_val = ("--port", "-p", "--hostname", "--host", "--log-level", "--config", "-c", "--model", "-m")
        for tok in rest:
            if skip_next:
                skip_next = False
                continue
            if tok in flags_with_val:
                skip_next = True
                continue
            if tok.startswith("-"):
                continue
            return tok in ("serve", "web", "acp", "mcp")
        return False

    direct_names = (
        "opencode",
        "opencode.exe",
        "opencode-cli",
        "opencode-cli.exe",
        "opencode-desktop",
        "opencode-desktop.exe",
    )
    if exe_base in direct_names or comm_low in direct_names:
        return not _is_headless_daemon(args_rest)

    # Interactive Oppi (Pi CLI & pi-gui Desktop) & DeepSeek Harness (dsh CLI & Desktop GUI) sessions
    if exe_base in ("pi", "pi.exe", "pi.cmd", "pi-gui", "pi-gui.exe", "pi-gui.appimage") or comm_low in ("pi", "pi.exe", "pi-gui", "pi-gui.exe"):
        return True
    if exe_base in (
        "dsh", "dsh.exe", "dsh.cmd",
        "dsh-desktop", "dsh-desktop.exe",
        "deepseek-harness-desktop", "deepseek-harness-desktop.exe", "deepseek-harness-desktop.appimage",
        "deepseek harness", "deepseek harness.exe",
    ) or comm_low in ("dsh", "dsh.exe", "dsh-desktop", "deepseek-harness-desktop"):
        return True

    if exe_base.startswith("opencode-desktop") or exe_base.startswith("opencode_"):
        return not _is_headless_daemon(args_rest)
    if exe_base.startswith("pi-gui") or exe_base.startswith("deepseek-harness-desktop") or exe_base.startswith("dsh-desktop"):
        return True

    exe_norm_low = exe_raw.replace("\\\\", "/").lower()
    if "/opencode.app/" in exe_norm_low or "/pi-gui.app/" in exe_norm_low or "/deepseek harness" in exe_norm_low:
        return True

    # Node / Bun / Electron / Deno wrappers launching OpenCode, Oppi (Pi), or DeepSeek Harness (dsh)
    if exe_base in ("node", "node.exe", "bun", "bun.exe", "electron", "electron.exe", "deno", "deno.exe"):
        for idx, tok in enumerate(args_rest):
            if tok.endswith(".py"):
                return False
            norm_tok = tok.replace("\\\\", "/")
            base_tok = os.path.basename(norm_tok)
            if (
                base_tok in ("opencode", "opencode.js", "opencode.mjs", "opencode.cjs", "opencode-cli", "opencode-desktop")
                or "/opencode-ai/" in norm_tok
                or "/.opencode/" in norm_tok
                or "/opencode-desktop" in norm_tok
            ):
                return not _is_headless_daemon(args_rest[idx + 1 :])
            if (
                base_tok in ("pi", "pi.js", "pi.mjs", "dsh", "dsh.js", "dsh.mjs")
                or "pi-coding-agent" in norm_tok
                or "/huggingface/oppi" in norm_tok
                or "@deepseek-ai/dsh" in norm_tok
                or "deepseek-harness" in norm_tok
            ):
                return True

    return False


def get_interactive_opencode_pids() -> Set[int]:
    pids: Set[int] = set()
    if OS_NAME == "linux":
        proc_root = Path("/proc")
        if not proc_root.exists():
            return pids
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            if pid == SELF_PID:
                continue
            try:
                raw_cmd = (entry / "cmdline").read_bytes()
                argv = [x.decode("utf-8", errors="ignore") for x in raw_cmd.split(b"\\x00") if x]
                comm = (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip()
                if _is_interactive_opencode_argv(argv, comm=comm):
                    pids.add(pid)
            except Exception:
                continue
    elif OS_NAME == "darwin":
        try:
            out = subprocess.check_output(["ps", "-ax", "-o", "pid=,command="], text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                parts = line.strip().split(None, 1)
                if len(parts) < 2 or not parts[0].isdigit():
                    continue
                pid = int(parts[0])
                if pid == SELF_PID:
                    continue
                argv = parts[1].split()
                if _is_interactive_opencode_argv(argv):
                    pids.add(pid)
        except Exception:
            pass
    elif OS_NAME == "windows":
        try:
            out = subprocess.check_output(
                ["tasklist", "/FO", "CSV", "/NH"],
                text=True,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            wrapper_pids: List[int] = []
            for row in csv.reader(io.StringIO(out)):
                if len(row) < 2 or not row[1].strip().isdigit():
                    continue
                pid = int(row[1].strip())
                if pid == SELF_PID:
                    continue
                img = row[0].strip()
                img_low = img.lower()
                if _is_interactive_opencode_argv([img], comm=img):
                    pids.add(pid)
                elif img_low in ("node.exe", "bun.exe", "electron.exe", "deno.exe"):
                    wrapper_pids.append(pid)
            # Only inspect full Windows command lines when Node/Bun/Electron is running (zero idle overhead)
            if wrapper_pids:
                ps_cmd = (
                    'Get-CimInstance Win32_Process -Filter '
                    '"Name=\\'node.exe\\' OR Name=\\'bun.exe\\' OR Name=\\'electron.exe\\' OR Name=\\'deno.exe\\'" '
                    '| ForEach-Object {{ "$($_.ProcessId)||$($_.CommandLine)" }}'
                )
                ps_out = subprocess.check_output(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                for line in ps_out.splitlines():
                    if "||" not in line:
                        continue
                    pid_s, cmdline = line.split("||", 1)
                    if not pid_s.strip().isdigit() or not cmdline.strip():
                        continue
                    pid = int(pid_s.strip())
                    if pid == SELF_PID:
                        continue
                    if _is_interactive_opencode_argv(cmdline.split()):
                        pids.add(pid)
        except Exception:
            pass
    return pids


def _http_get_json(url: str, timeout: int = 3) -> Dict:
    req = urllib.request.Request(url, headers={{"User-Agent": "OpenCode-Model-Reaper/1.0"}})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))


def _http_post_json(url: str, payload: Dict, timeout: int = 15) -> bool:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={{"User-Agent": "OpenCode-Model-Reaper/1.0", "Content-Type": "application/json"}},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read()
            return 200 <= r.status < 300
    except Exception:
        return False


def _llama_rss_mib() -> float:
    if OS_NAME != "linux":
        return 0.0
    total_kb = 0
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip() != "llama-server":
                continue
            st = (entry / "status").read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"^VmRSS:\\s+(\\d+)\\s+kB", st, re.MULTILINE)
            if m:
                total_kb += int(m.group(1))
        except Exception:
            continue
    return total_kb / 1024.0


def unload_ollama() -> List[str]:
    freed: List[str] = []
    try:
        data = _http_get_json(f"http://{{OLLAMA_HOST}}:{{OLLAMA_PORT}}/api/ps", timeout=3)
    except Exception:
        return freed
    for item in data.get("models") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "").strip()
        if not name:
            continue
        ok = _http_post_json(
            f"http://{{OLLAMA_HOST}}:{{OLLAMA_PORT}}/api/generate",
            {{"model": name, "prompt": "", "keep_alive": 0}},
        )
        if not ok:
            ok = _http_post_json(
                f"http://{{OLLAMA_HOST}}:{{OLLAMA_PORT}}/api/chat",
                {{"model": name, "messages": [], "keep_alive": 0}},
            )
        if not ok:
            ok = _http_post_json(
                f"http://{{OLLAMA_HOST}}:{{OLLAMA_PORT}}/api/embed",
                {{"model": name, "input": "", "keep_alive": 0}},
            )
        if not ok and shutil.which("ollama"):
            ok = (subprocess.run(["ollama", "stop", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0)
        if ok:
            freed.append(name)
    return freed


def unload_llamacpp() -> List[str]:
    freed: List[str] = []
    loaded: List[str] = []
    server_up = False
    try:
        data = _http_get_json(f"http://{{LLAMA_HOST}}:{{LLAMA_PORT}}/models", timeout=3)
        server_up = True
        for item in data.get("data") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            status = item.get("status")
            st_val = status.get("value") if isinstance(status, dict) else (status if isinstance(status, str) else "")
            if str(st_val).lower() in ("loaded", "loading"):
                loaded.append(str(item["id"]))
    except Exception:
        return freed

    need_restart = False
    for mid in loaded:
        if _http_post_json(f"http://{{LLAMA_HOST}}:{{LLAMA_PORT}}/models/unload", {{"model": mid}}, timeout=20):
            freed.append(mid)
        else:
            need_restart = True

    if loaded:
        time.sleep(1.0)
        try:
            data2 = _http_get_json(f"http://{{LLAMA_HOST}}:{{LLAMA_PORT}}/models", timeout=3)
            for item in data2.get("data") or []:
                status = item.get("status") if isinstance(item, dict) else None
                st_val = status.get("value") if isinstance(status, dict) else (status if isinstance(status, str) else "")
                if str(st_val).lower() in ("loaded", "loading"):
                    need_restart = True
                    break
        except Exception:
            pass
    elif server_up and _llama_rss_mib() > 512.0:
        need_restart = True

    if need_restart:
        if OS_NAME == "linux" and shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "restart", "llama-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            freed.append("(restarted llama-server)")
        elif OS_NAME == "darwin":
            plist = Path.home() / "Library" / "LaunchAgents" / "com.opencode.llama-server.plist"
            if plist.exists():
                subprocess.run(["launchctl", "unload", str(plist)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run(["launchctl", "load", "-w", str(plist)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                freed.append("(restarted llama-server)")
    return freed


def main() -> None:
    _log(f"Watcher started (pid={{SELF_PID}}, os={{OS_NAME}})")
    had_session = bool(get_interactive_opencode_pids())
    empty_since = None

    while True:
        try:
            pids = get_interactive_opencode_pids()
            if pids:
                if not had_session:
                    _log(f"OpenCode session detected (pids={{sorted(pids)}})")
                had_session = True
                empty_since = None
            elif had_session:
                now = time.monotonic()
                if empty_since is None:
                    empty_since = now
                elif (now - empty_since) >= GRACE_SECONDS:
                    if not get_interactive_opencode_pids():
                        ol_freed = unload_ollama()
                        lc_freed = unload_llamacpp()
                        if ol_freed or lc_freed:
                            _log(f"OpenCode exited -> unloaded Ollama={{ol_freed}}, llama-server={{lc_freed}}")
                        else:
                            _log("OpenCode exited -> engines already idle")
                        had_session = False
                        empty_since = None
        except Exception as exc:
            _log(f"Watcher error: {{exc}}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
'''


def opencode_reaper_running(sys_info: Dict[str, str]) -> bool:
    """Returns True if the OpenCode exit auto-unload watcher is currently active."""
    os_name = sys_info["os"]
    if os_name == "linux":
        if shutil.which("systemctl"):
            res = subprocess.run(
                ["systemctl", "--user", "is-active", "--quiet", "opencode-model-reaper"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if res.returncode == 0:
                return True
        # Fallback check for detached process (systems without systemd --user)
        proc_root = Path("/proc")
        if proc_root.exists():
            for entry in proc_root.iterdir():
                if not entry.name.isdigit():
                    continue
                try:
                    raw = (entry / "cmdline").read_bytes()
                    if b"unload-on-exit.py" in raw:
                        return True
                except Exception:
                    pass
        return False
    elif os_name == "darwin":
        out = run_capture(["launchctl", "list"])
        if "com.opencode.model-reaper" in out:
            return True
        ps_out = run_capture(["ps", "-ax", "-o", "command="])
        return "unload-on-exit.py" in ps_out
    elif os_name == "windows":
        out = run_capture([
            "powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -notlike 'powershell*' -and $_.CommandLine -like '*unload-on-exit.py*' } | Select-Object -ExpandProperty ProcessId",
        ])
        return bool(out.strip())
    return False


def stop_and_remove_opencode_reaper(sys_info: Dict[str, str], delete_files: bool = True) -> None:
    """Stops the OpenCode exit auto-unload watcher service/process and optionally removes its files."""
    os_name = sys_info["os"]
    reaper_pat = str(REAPER_SCRIPT_FILE)
    if os_name == "linux":
        if shutil.which("systemctl"):
            run_cmd(["systemctl", "--user", "disable", "--now", "opencode-model-reaper"], check=False)
        unit_path = Path.home() / ".config" / "systemd" / "user" / "opencode-model-reaper.service"
        if delete_files and unit_path.exists():
            unit_path.unlink(missing_ok=True)
            if shutil.which("systemctl"):
                run_cmd(["systemctl", "--user", "daemon-reload"], check=False)
                run_cmd(["systemctl", "--user", "reset-failed", "opencode-model-reaper"], check=False)
        run_cmd(["pkill", "-f", reaper_pat], check=False)
    elif os_name == "darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.opencode.model-reaper.plist"
        if plist.exists():
            run_cmd(["launchctl", "unload", str(plist)], check=False)
            if delete_files:
                plist.unlink(missing_ok=True)
        run_cmd(["pkill", "-f", reaper_pat], check=False)
    elif os_name == "windows":
        run_cmd([
            "powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -notlike 'powershell*' -and $_.CommandLine -like '*unload-on-exit.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }",
        ], check=False)
        appdata = os.environ.get("APPDATA", "")
        if delete_files and appdata:
            vbs = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "opencode-model-reaper.vbs"
            if vbs.exists():
                vbs.unlink(missing_ok=True)

    if delete_files:
        if REAPER_SCRIPT_FILE.exists():
            REAPER_SCRIPT_FILE.unlink(missing_ok=True)
        if REAPER_LOG_FILE.exists():
            REAPER_LOG_FILE.unlink(missing_ok=True)


def install_and_start_opencode_reaper(sys_info: Dict[str, str]) -> bool:
    """Installs and starts the lightweight background watcher that unloads models when OpenCode exits."""
    REAPER_SCRIPT_FILE.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(REAPER_SCRIPT_FILE, _build_reaper_script_source())
    try:
        os.chmod(REAPER_SCRIPT_FILE, 0o755)
    except Exception:
        pass

    py_bin = sys.executable or shutil.which("python3") or shutil.which("python") or "/usr/bin/python3"
    os_name = sys_info["os"]
    reaper_pat = str(REAPER_SCRIPT_FILE)

    if os_name == "linux":
        if shutil.which("systemctl"):
            unit_dir = Path.home() / ".config" / "systemd" / "user"
            unit_dir.mkdir(parents=True, exist_ok=True)
            unit_path = unit_dir / "opencode-model-reaper.service"
            unit_content = (
                "[Unit]\n"
                "Description=OpenCode Model Auto-Unload Watcher (frees GPU/RAM when OpenCode exits)\n"
                "After=network.target\n\n"
                "[Service]\n"
                "Type=simple\n"
                f"ExecStart={py_bin} {REAPER_SCRIPT_FILE}\n"
                "Restart=always\n"
                "RestartSec=5\n"
                "Nice=10\n\n"
                "[Install]\n"
                "WantedBy=default.target\n"
            )
            _atomic_write_text(unit_path, unit_content)
            # Stop any manually spawned detached instance before systemd takes over
            run_cmd(["pkill", "-f", reaper_pat], check=False)
            run_cmd(["systemctl", "--user", "daemon-reload"], check=False)
            run_cmd(["systemctl", "--user", "enable", "--now", "opencode-model-reaper"], check=False)
            run_cmd(["systemctl", "--user", "restart", "opencode-model-reaper"], check=False)
            time.sleep(0.5)
            if opencode_reaper_running(sys_info):
                print("  Auto-unload watcher active (systemd --user: opencode-model-reaper).")
                return True
        # Fallback: detached background process
        run_cmd(["pkill", "-f", reaper_pat], check=False)
        subprocess.Popen(
            [py_bin, str(REAPER_SCRIPT_FILE)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(0.5)
        ok = opencode_reaper_running(sys_info)
        print("  Auto-unload watcher active (background process)." if ok else "  Warning: Could not verify auto-unload watcher.")
        return ok

    elif os_name == "darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.opencode.model-reaper.plist"
        plist.parent.mkdir(parents=True, exist_ok=True)
        plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.opencode.model-reaper</string>
  <key>ProgramArguments</key><array>
    <string>{py_bin}</string>
    <string>{REAPER_SCRIPT_FILE}</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict></plist>
"""
        plist.write_text(plist_content, encoding="utf-8")
        run_cmd(["launchctl", "unload", str(plist)], check=False)
        run_cmd(["launchctl", "load", "-w", str(plist)], check=False)
        time.sleep(0.5)
        ok = opencode_reaper_running(sys_info)
        print("  Auto-unload watcher active (LaunchAgent: com.opencode.model-reaper)." if ok else "  Warning: Could not verify LaunchAgent.")
        return ok

    elif os_name == "windows":
        stop_and_remove_opencode_reaper(sys_info, delete_files=False)
        pyw = Path(py_bin).with_name("pythonw.exe")
        runner = str(pyw) if pyw.exists() else py_bin
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            vbs_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            vbs_dir.mkdir(parents=True, exist_ok=True)
            vbs = vbs_dir / "opencode-model-reaper.vbs"
            vbs_cmd = f'"{runner}" "{REAPER_SCRIPT_FILE}"'.replace('"', '""')
            vbs.write_text(f'Set WshShell = CreateObject("WScript.Shell")\nWshShell.Run "{vbs_cmd}", 0, False\n', encoding="utf-8")
        subprocess.Popen(
            [runner, str(REAPER_SCRIPT_FILE)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        time.sleep(0.5)
        print("  Auto-unload watcher started (and registered in Windows Startup).")
        return True

    return False


# ==============================================================================
# OpenCode CLI & Desktop Install / Update (In-Place, No Duplicates)
# ==============================================================================

def fetch_latest_opencode_release() -> Dict:
    return http_get_json("https://api.github.com/repos/anomalyco/opencode/releases/latest")


def install_or_update_opencode_cli(sys_info: Dict[str, str], existing: List[Dict]) -> None:
    is_update = len(existing) > 0
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} OpenCode CLI (v2)...")

    if len(existing) > 1:
        cleanup_duplicate_component("opencode_cli", existing, sys_info)
        existing = detect_component_installs(sys_info)["opencode_cli"]

    os_name = sys_info["os"]
    family = sys_info["family"]
    src = existing[0]["source"] if existing else ""

    if is_update:
        if src == "pacman":
            run_cmd(["sudo", "pacman", "-Syu", "opencode"])
            return
        if src == "brew":
            run_cmd(["brew", "upgrade", "anomalyco/tap/opencode-v2"], check=False)
            return
        if src == "npm":
            _run_npm_global(sys_info, "install", ["@opencode/cli@latest"], check=True)
            return
        if src == "curl-opencode":
            cli_bin = str(existing[0]["path"])
            if run_cmd([cli_bin, "upgrade", "--major"], check=False) == 0 or run_cmd([cli_bin, "upgrade"], check=False) == 0:
                return
            run_shell("curl -fsSL https://opencode.ai/v2/install | bash")
            return

    if os_name == "linux":
        if family == "arch" and _pacman_pkg_available("opencode"):
            run_cmd(["sudo", "pacman", "-S", "--needed", "opencode"])
        else:
            if run_shell("curl -fsSL https://opencode.ai/v2/install | bash", check=False) != 0 and shutil.which("npm"):
                _run_npm_global(sys_info, "install", ["@opencode/cli@latest"], check=True)
    elif os_name == "darwin":
        if shutil.which("brew"):
            if run_cmd(["brew", "install", "anomalyco/tap/opencode-v2"], check=False) != 0:
                run_shell("curl -fsSL https://opencode.ai/v2/install | bash")
        else:
            run_shell("curl -fsSL https://opencode.ai/v2/install | bash")
    elif os_name == "windows":
        if shutil.which("npm"):
            _run_npm_global(sys_info, "install", ["@opencode/cli@latest"], check=True)
        else:
            rel = fetch_latest_opencode_release()
            arch_tag = "arm64" if sys_info["arch"] == "arm64" else "x64"
            asset = next((a for a in rel.get("assets", []) if "windows" in a["name"].lower() and arch_tag in a["name"].lower() and a["name"].endswith(".zip")), None)
            if not asset:
                raise RuntimeError("Install Node.js or download Windows CLI from https://opencode.ai/download")
            stage_dir = get_download_staging_dir() / "installers"
            tmp_zip = stage_dir / asset["name"]
            download_file_resume(asset["browser_download_url"], tmp_zip, asset.get("size", 0))
            target_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "OpenCode" / "bin"
            target_dir.mkdir(parents=True, exist_ok=True)
            _safe_extract_archive(tmp_zip, target_dir)
            tmp_zip.unlink(missing_ok=True)
            add_windows_user_path(target_dir)


def install_or_update_opencode_desktop(sys_info: Dict[str, str], existing: List[Dict]) -> None:
    is_update = len(existing) > 0
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} OpenCode Desktop (GUI)...")

    if len(existing) > 1:
        cleanup_duplicate_component("opencode_desktop", existing, sys_info)
        existing = detect_component_installs(sys_info)["opencode_desktop"]

    os_name = sys_info["os"]
    family = sys_info["family"]
    arch = sys_info["arch"]
    src = existing[0]["source"] if existing else ""

    if src == "flatpak":
        run_cmd(["flatpak", "update", "-y", "io.opencode.Desktop"], check=False)
        return

    if os_name == "darwin" and shutil.which("brew"):
        verb = "upgrade" if is_update else "install"
        if run_cmd(["brew", verb, "--cask", "opencode-desktop"], check=False) == 0:
            return

    try:
        rel = fetch_latest_opencode_release()
        assets = rel.get("assets", [])
    except Exception as e:
        print(f"  Could not query GitHub releases ({e}). Visit https://opencode.ai/download")
        return

    def find_asset(*patterns: str) -> Optional[Dict]:
        for a in assets:
            if all(p.lower() in a["name"].lower() for p in patterns):
                return a
        return None

    tmp_dir = Path(tempfile.gettempdir())
    if os_name == "darwin":
        ap = "arm64" if arch == "arm64" else "x64"
        asset = find_asset("desktop", ap, ".dmg") or find_asset(ap, ".dmg")
        if asset:
            dmg = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            run_cmd(["open", str(dmg)])
    elif os_name == "windows":
        ap = "arm64" if arch == "arm64" else "x64"
        asset = find_asset("desktop", "win", ap, ".exe") or find_asset("desktop", ".exe")
        if asset:
            exe = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            run_cmd([str(exe)], check=False)
    elif os_name == "linux":
        pats = ["arm64", "aarch64"] if arch == "arm64" else ["x86_64", "amd64", "x64"]

        def find_lx(ext: str) -> Optional[Dict]:
            for p in pats:
                a = find_asset("desktop", p, ext) or find_asset(p, ext)
                if a:
                    return a
            return find_asset("desktop", ext)

        if (src == "appimage" or family not in ("debian", "redhat", "suse")) and (asset := find_lx(".AppImage")):
            app_dir = Path.home() / ".local" / "bin"
            app_dir.mkdir(parents=True, exist_ok=True)
            app_path = app_dir / "opencode-desktop.AppImage"
            download_file_resume(asset["browser_download_url"], app_path, asset.get("size", 0))
            app_path.chmod(0o755)
            d_dir = Path.home() / ".local" / "share" / "applications"
            d_dir.mkdir(parents=True, exist_ok=True)
            (d_dir / "opencode-desktop.desktop").write_text(
                f"[Desktop Entry]\nName=OpenCode Desktop\nExec={app_path} --no-sandbox\n"
                f"Type=Application\nCategories=Development;IDE;\nTerminal=false\n",
                encoding="utf-8",
            )
        elif family == "debian" and (asset := find_lx(".deb")):
            deb = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            if run_cmd(["sudo", "apt-get", "install", "-y", str(deb)], check=False) != 0:
                run_cmd(["sudo", "dpkg", "-i", str(deb)])
        elif family in ("redhat", "suse") and (asset := find_lx(".rpm")):
            rpm = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            pm = "dnf" if shutil.which("dnf") else "zypper"
            run_cmd(["sudo", pm, "install", "-y", str(rpm)])
        elif asset := find_lx(".AppImage"):
            app_dir = Path.home() / ".local" / "bin"
            app_dir.mkdir(parents=True, exist_ok=True)
            app_path = app_dir / "opencode-desktop.AppImage"
            download_file_resume(asset["browser_download_url"], app_path, asset.get("size", 0))
            app_path.chmod(0o755)


# ==============================================================================
# Oppi (Pi + Hugging Face Oppi) & DeepSeek Harness (dsh) Install / Update
# ==============================================================================

def _ensure_node_and_npm(sys_info: Dict[str, str], reason: str = "this coding harness") -> bool:
    """Ensures Node.js and npm are available (offers OS-native auto-install if missing)."""
    if shutil.which("npm") and shutil.which("node"):
        return True
    print(f"\n  Node.js & npm are required to install/update {reason}.")
    os_name = sys_info["os"]
    family = sys_info["family"]
    if not prompt_yes_no("  Attempt to install Node.js (LTS) & npm automatically now?", default=True):
        print("  Please install Node.js from https://nodejs.org/ and re-run.")
        return False
    try:
        if os_name == "linux":
            if family == "arch":
                run_cmd(["sudo", "pacman", "-S", "--needed", "nodejs", "npm"])
            elif family == "debian":
                run_cmd(["sudo", "apt-get", "update"], check=False)
                run_cmd(["sudo", "apt-get", "install", "-y", "nodejs", "npm"])
            elif family == "redhat":
                pm = "dnf" if shutil.which("dnf") else "yum"
                run_cmd(["sudo", pm, "install", "-y", "nodejs", "npm"])
            elif family == "suse":
                run_cmd(["sudo", "zypper", "install", "-y", "nodejs", "npm"])
            else:
                print("  Install Node.js from https://nodejs.org/ using your distro's package manager.")
        elif os_name == "darwin":
            if shutil.which("brew"):
                run_cmd(["brew", "install", "node"])
            else:
                print("  Install Homebrew (https://brew.sh) or Node.js from https://nodejs.org/.")
        elif os_name == "windows":
            if shutil.which("winget"):
                run_cmd(["winget", "install", "-e", "--id", "OpenJS.NodeJS.LTS", "--accept-package-agreements", "--accept-source-agreements"], check=False)
                # Refresh PATH for current process to pick up freshly installed Node.js
                for cand in (
                    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs",
                    Path(os.environ.get("APPDATA", "")) / "npm",
                ):
                    if cand.exists() and str(cand) not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = f"{cand};{os.environ.get('PATH', '')}"
            else:
                print("  Install Node.js LTS from https://nodejs.org/ and open a new terminal.")
    except Exception as e:
        print(f"  Warning: Could not auto-install Node.js ({e}). Install it from https://nodejs.org/.")
    ok = bool(shutil.which("npm") and shutil.which("node"))
    if not ok:
        print("  [NOTE] npm is still not in PATH. Open a new terminal after installing Node.js and re-run.")
    return ok


def _add_unix_user_path(bin_dir: Path) -> None:
    """Adds bin_dir to the current process PATH and persists it in common Unix shell rc files."""
    bin_str = str(bin_dir)
    cur_path = os.environ.get("PATH", "")
    parts = cur_path.split(os.pathsep) if cur_path else []
    if bin_str not in parts:
        os.environ["PATH"] = f"{bin_str}{os.pathsep}{cur_path}" if cur_path else bin_str

    home = Path.home()
    try:
        rel = bin_dir.relative_to(home)
        shell_expr = f"$HOME/{rel.as_posix()}"
    except ValueError:
        shell_expr = bin_str

    export_line = f'export PATH="{shell_expr}:$PATH"'
    rc_candidates = [home / ".bashrc", home / ".zshrc", home / ".profile"]
    touched = False
    for rc_file in rc_candidates:
        if rc_file.exists():
            try:
                content = rc_file.read_text(encoding="utf-8", errors="ignore")
                if bin_str not in content and shell_expr not in content:
                    with rc_file.open("a", encoding="utf-8") as fh:
                        if content and not content.endswith("\n"):
                            fh.write("\n")
                        fh.write(f"\n# Added by AI Coding Stack Manager (user-writable npm global bin)\n{export_line}\n")
                touched = True
            except Exception:
                pass
    if not touched:
        try:
            (home / ".profile").write_text(
                f"# Added by AI Coding Stack Manager (user-writable npm global bin)\n{export_line}\n",
                encoding="utf-8",
            )
        except Exception:
            pass

    fish_cfg = home / ".config" / "fish" / "config.fish"
    if fish_cfg.parent.exists():
        try:
            f_content = fish_cfg.read_text(encoding="utf-8", errors="ignore") if fish_cfg.exists() else ""
            fish_line = f'fish_add_path "{shell_expr}"'
            if bin_str not in f_content and shell_expr not in f_content:
                with fish_cfg.open("a", encoding="utf-8") as fh:
                    if f_content and not f_content.endswith("\n"):
                        fh.write("\n")
                    fh.write(f"\n# Added by AI Coding Stack Manager (user-writable npm global bin)\n{fish_line}\n")
        except Exception:
            pass


def _is_path_writable_by_user(target: Path) -> bool:
    """Returns True if target (or its nearest existing parent directory) is writable by the current user."""
    cur = target
    while not cur.exists() and cur != cur.parent:
        cur = cur.parent
    return os.access(str(cur), os.W_OK | os.X_OK)


def _ensure_writable_npm_prefix(sys_info: Dict[str, str]) -> Optional[Path]:
    """
    Prevents `npm error code EACCES` on Linux/macOS when system-installed npm points to root-owned `/usr`
    or `/usr/local` by switching npm's global prefix to `~/.npm-global` and adding `~/.npm-global/bin` to PATH.
    Returns the active user prefix Path if switched/managed, or None if the current prefix is already writable.
    """
    if sys_info.get("os") == "windows":
        return None
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return None
    if not shutil.which("npm"):
        return None

    raw_prefix = run_capture(["npm", "config", "get", "prefix"]).strip()
    cur_prefix = Path(raw_prefix).expanduser() if raw_prefix and raw_prefix.lower() != "undefined" else Path("/usr/local")

    # Check if both `<prefix>/lib/node_modules` and `<prefix>/bin` are writable without sudo
    nm_dir = cur_prefix / "lib" / "node_modules"
    bin_dir = cur_prefix / "bin"
    if _is_path_writable_by_user(nm_dir) and _is_path_writable_by_user(bin_dir):
        if bin_dir.exists() and str(bin_dir) not in os.environ.get("PATH", "").split(os.pathsep):
            _add_unix_user_path(bin_dir)
        return None

    user_prefix = Path.home() / ".npm-global"
    user_bin = user_prefix / "bin"
    (user_prefix / "lib" / "node_modules").mkdir(parents=True, exist_ok=True)
    user_bin.mkdir(parents=True, exist_ok=True)

    print(f"  [FIX] System npm prefix ({cur_prefix}) requires root — configuring user-writable prefix at {user_prefix}...")
    for env_k in ("NPM_CONFIG_PREFIX", "npm_config_prefix"):
        if env_k in os.environ and not _is_path_writable_by_user(Path(os.environ[env_k]).expanduser() / "lib" / "node_modules"):
            os.environ[env_k] = str(user_prefix)
    run_cmd(["npm", "config", "set", "prefix", str(user_prefix)], check=False)
    _add_unix_user_path(user_bin)
    print(f"  [OK] Global npm packages will install to {user_prefix} (no sudo needed) and {user_bin} was added to your shell PATH.")
    print('       (For this already-open terminal, run `export PATH="$HOME/.npm-global/bin:$PATH"` or open a new terminal.)')
    return user_prefix


def _run_npm_global(
    sys_info: Dict[str, str],
    action: str,
    packages: List[str],
    check: bool = False,
    installed_path: Optional[Path] = None,
) -> int:
    """Runs `npm install -g` or `npm uninstall -g` safely without root-prefix EACCES failures."""
    os_name = sys_info.get("os", "")
    is_root = hasattr(os, "geteuid") and os.geteuid() == 0

    if action == "install":
        managed_prefix = _ensure_writable_npm_prefix(sys_info)
        rc = run_cmd(["npm", "install", "-g", *packages], check=False)
        if rc != 0 and os_name != "windows" and not is_root:
            fallback_prefix = managed_prefix or (Path.home() / ".npm-global")
            (fallback_prefix / "lib" / "node_modules").mkdir(parents=True, exist_ok=True)
            (fallback_prefix / "bin").mkdir(parents=True, exist_ok=True)
            print(f"  [RETRY] Retrying npm global install explicitly into {fallback_prefix}...")
            rc = run_cmd(["npm", "install", "-g", "--prefix", str(fallback_prefix), *packages], check=False)
            if rc == 0:
                _add_unix_user_path(fallback_prefix / "bin")
        elif rc == 0 and os_name != "windows":
            raw_prefix = run_capture(["npm", "config", "get", "prefix"]).strip()
            if raw_prefix and raw_prefix.lower() != "undefined":
                p_bin = Path(raw_prefix).expanduser() / "bin"
                if p_bin.exists() and str(p_bin) not in os.environ.get("PATH", "").split(os.pathsep):
                    _add_unix_user_path(p_bin)
        if check and rc != 0:
            raise RuntimeError(f"Command failed ({rc}): npm install -g {' '.join(packages)}")
        return rc

    # action == "uninstall"
    if os_name != "windows" and not is_root and installed_path is not None:
        if not _is_path_writable_by_user(installed_path):
            return run_cmd(["sudo", "npm", "uninstall", "-g", *packages], check=check)
        user_prefix = Path.home() / ".npm-global"
        if str(installed_path).startswith(str(user_prefix)):
            return run_cmd(["npm", "uninstall", "-g", "--prefix", str(user_prefix), *packages], check=check)
    return run_cmd(["npm", "uninstall", "-g", *packages], check=check)


def _ensure_git(sys_info: Dict[str, str]) -> bool:
    """Ensures git is available (required for installing the Hugging Face Oppi package)."""
    if shutil.which("git"):
        return True
    os_name = sys_info["os"]
    family = sys_info["family"]
    print("  Git is required to fetch Hugging Face Oppi (git:github.com/huggingface/oppi).")
    if not prompt_yes_no("  Attempt to install git automatically now?", default=True):
        return False
    try:
        if os_name == "linux":
            if family == "arch":
                run_cmd(["sudo", "pacman", "-S", "--needed", "git"])
            elif family == "debian":
                run_cmd(["sudo", "apt-get", "install", "-y", "git"])
            elif family == "redhat":
                run_cmd(["sudo", "dnf" if shutil.which("dnf") else "yum", "install", "-y", "git"])
            elif family == "suse":
                run_cmd(["sudo", "zypper", "install", "-y", "git"])
        elif os_name == "darwin":
            if shutil.which("brew"):
                run_cmd(["brew", "install", "git"])
            else:
                run_cmd(["xcode-select", "--install"], check=False)
        elif os_name == "windows" and shutil.which("winget"):
            run_cmd(["winget", "install", "-e", "--id", "Git.Git", "--accept-package-agreements", "--accept-source-agreements"], check=False)
    except Exception as e:
        print(f"  Warning: Could not auto-install git ({e}).")
    return bool(shutil.which("git"))


def is_oppi_extension_configured() -> bool:
    """Returns True if Hugging Face Oppi is registered in ~/.pi/agent/settings.json."""
    settings_path = PI_CONFIG_DIR / "settings.json"
    if not settings_path.exists():
        return False
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
        pkgs = data.get("packages") or []
        for entry in pkgs:
            if isinstance(entry, str) and "huggingface/oppi" in entry.lower():
                return True
            if isinstance(entry, dict) and "huggingface/oppi" in str(entry.get("source", "")).lower():
                return True
    except Exception:
        pass
    return False


def _ensure_oppi_in_pi_settings() -> None:
    """Ensures git:github.com/huggingface/oppi is listed in ~/.pi/agent/settings.json packages."""
    PI_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    settings_path = PI_CONFIG_DIR / "settings.json"
    data: Dict = {}
    if settings_path.exists():
        try:
            loaded = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    pkgs = data.get("packages")
    if not isinstance(pkgs, list):
        pkgs = []
    already = any(
        (isinstance(x, str) and "huggingface/oppi" in x.lower())
        or (isinstance(x, dict) and "huggingface/oppi" in str(x.get("source", "")).lower())
        for x in pkgs
    )
    if not already:
        pkgs.append({"source": OPPI_PACKAGE_SOURCE})
        data["packages"] = pkgs
        settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _find_pi_binary(sys_info: Dict[str, str]) -> Optional[str]:
    installs = detect_component_installs(sys_info)["oppi"]
    if installs:
        return str(installs[0]["path"])
    return shutil.which("pi")


def install_or_update_oppi(sys_info: Dict[str, str], existing: List[Dict]) -> None:
    """Installs or updates the Pi coding agent CLI and registers Hugging Face Oppi (git:github.com/huggingface/oppi)."""
    is_update = len(existing) > 0
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} Oppi (Pi Coding Agent + Hugging Face Oppi)...")

    if len(existing) > 1:
        cleanup_duplicate_component("oppi", existing, sys_info)
        existing = detect_component_installs(sys_info)["oppi"]

    os_name = sys_info["os"]
    src = existing[0]["source"] if existing else ""

    installed_ok = False
    if src == "npm" or os_name == "windows":
        if _ensure_node_and_npm(sys_info, reason="Oppi (Pi coding agent)"):
            rc = _run_npm_global(sys_info, "install", ["@mariozechner/pi-coding-agent@latest"], check=False)
            installed_ok = (rc == 0)
    else:
        if shutil.which("curl") and run_shell("curl -fsSL https://pi.dev/install.sh | sh", check=False) == 0:
            installed_ok = True
        if not installed_ok or not _find_pi_binary(sys_info):
            if _ensure_node_and_npm(sys_info, reason="Oppi (Pi coding agent)"):
                rc = _run_npm_global(sys_info, "install", ["@mariozechner/pi-coding-agent@latest"], check=False)
                installed_ok = (rc == 0)

    pi_bin = _find_pi_binary(sys_info)
    if pi_bin:
        _ensure_git(sys_info)
        print(f"  Registering Hugging Face Oppi extension ({OPPI_PACKAGE_SOURCE})...")
        run_cmd([pi_bin, "install", OPPI_PACKAGE_SOURCE], check=False)
        _ensure_oppi_in_pi_settings()
        print("  Oppi (Pi + Hugging Face Oppi) is installed and registered in ~/.pi/agent/settings.json.")
    else:
        _ensure_oppi_in_pi_settings()
        print("  [WARNING] Could not locate `pi` binary on PATH yet. Registered Oppi in ~/.pi/agent/settings.json.")
        print("  Tip: Open a new terminal or run: npm install -g @mariozechner/pi-coding-agent")


def _configure_dsh_local_env(sys_info: Dict[str, str]) -> None:
    """Ensures placeholder API key env vars exist for DeepSeek Harness local OpenAI-compatible providers."""
    DSH_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    env_file = DSH_CONFIG_DIR / ".env"
    existing_lines: List[str] = []
    existing_keys = set()
    if env_file.exists():
        for ln in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            existing_lines.append(ln)
            if "=" in ln and not ln.lstrip().startswith("#"):
                existing_keys.add(ln.split("=", 1)[0].strip())
    changed = False
    for k, v in (("OLLAMA_API_KEY", "ollama"), ("LLAMACPP_API_KEY", "no-key")):
        if k not in existing_keys:
            existing_lines.append(f"{k}={v}")
            changed = True
        if not os.environ.get(k):
            os.environ[k] = v
    if changed or not env_file.exists():
        env_file.write_text("\n".join(existing_lines).strip() + "\n", encoding="utf-8")

    os_name = sys_info["os"]
    if os_name == "windows":
        for k, v in (("OLLAMA_API_KEY", "ollama"), ("LLAMACPP_API_KEY", "no-key")):
            run_cmd(
                ["powershell", "-NoProfile", "-Command", f"if (-not [Environment]::GetEnvironmentVariable('{k}', 'User')) {{ [Environment]::SetEnvironmentVariable('{k}', '{v}', 'User') }}"],
                check=False,
            )
    elif os_name == "darwin":
        for k, v in (("OLLAMA_API_KEY", "ollama"), ("LLAMACPP_API_KEY", "no-key")):
            if not run_capture(["launchctl", "getenv", k]):
                run_cmd(["launchctl", "setenv", k, v], check=False)


def install_or_update_deepseek_harness(sys_info: Dict[str, str], existing: List[Dict]) -> None:
    """Installs or updates DeepSeek Harness (@deepseek-ai/dsh) globally via npm."""
    is_update = len(existing) > 0
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} DeepSeek Harness (dsh — @deepseek-ai/dsh)...")

    if len(existing) > 1:
        cleanup_duplicate_component("deepseek_harness", existing, sys_info)
        existing = detect_component_installs(sys_info)["deepseek_harness"]

    if not _ensure_node_and_npm(sys_info, reason="DeepSeek Harness (dsh)"):
        return

    rc = _run_npm_global(sys_info, "install", ["@deepseek-ai/dsh@latest"], check=False)
    _configure_dsh_local_env(sys_info)
    if rc == 0:
        dsh_bin = shutil.which("dsh") or str(Path.home() / ".npm-global" / "bin" / "dsh")
        print("  DeepSeek Harness (dsh) installed/updated successfully! Run `dsh web` to open the Web UI.")
        if sys_info.get("os") != "windows" and not shutil.which("dsh") and Path(dsh_bin).exists():
            print('  Note: Open a new terminal (or run `export PATH="$HOME/.npm-global/bin:$PATH"`) to use `dsh`.')
    else:
        print("  [WARNING] `npm install -g @deepseek-ai/dsh@latest` did not complete cleanly.")
        print("  Tip: You can also run it directly anytime without global install via: npx @deepseek-ai/dsh web")


def _fetch_latest_github_release(repo: str) -> Dict:
    """Fetches the latest GitHub release metadata (falling back to recent releases if latest has no assets)."""
    try:
        rel = http_get_json(f"https://api.github.com/repos/{repo}/releases/latest")
        if isinstance(rel, dict) and rel.get("assets"):
            return rel
    except Exception:
        pass
    rels = http_get_json(f"https://api.github.com/repos/{repo}/releases?per_page=8")
    if isinstance(rels, list):
        for rel in rels:
            if isinstance(rel, dict) and rel.get("assets"):
                return rel
    raise RuntimeError(f"No release assets found for github.com/{repo}")


def _pick_desktop_release_asset(
    assets: List[Dict],
    os_name: str,
    arch: str,
    exts: List[str],
    prefer_keywords: Optional[List[str]] = None,
) -> Optional[Dict]:
    """Selects the best matching desktop release binary for (os_name, arch, exts)."""
    if os_name == "darwin":
        arch_pats = ["arm64", "aarch64", "apple"] if arch == "arm64" else ["x64", "x86_64", "amd64", "intel"]
    elif os_name == "windows":
        arch_pats = ["arm64", "aarch64"] if arch == "arm64" else ["x64", "x86_64", "amd64", "win"]
    else:
        arch_pats = ["arm64", "aarch64"] if arch == "arm64" else ["x86_64", "amd64", "x64", "linux"]

    valid = [
        a for a in assets
        if isinstance(a, dict)
        and a.get("name")
        and a.get("browser_download_url")
        and not a["name"].lower().endswith((".sha256", ".sig", ".blockmap", ".yml", ".yaml", ".json", ".txt"))
    ]
    prefs = [k.lower() for k in (prefer_keywords or [])]

    for ext in exts:
        ext_l = ext.lower()
        ext_matches = [a for a in valid if a["name"].lower().endswith(ext_l)]
        if not ext_matches:
            continue
        # 1) Match arch + prefer_keywords
        for p in arch_pats:
            for kw in prefs:
                hit = next((a for a in ext_matches if p in a["name"].lower() and kw in a["name"].lower()), None)
                if hit:
                    return hit
        # 2) Match arch
        for p in arch_pats:
            hit = next((a for a in ext_matches if p in a["name"].lower()), None)
            if hit:
                return hit
        # 3) Match prefer_keywords (avoiding opposite arch)
        opposite = ["x64", "x86_64", "amd64", "intel"] if arch == "arm64" else ["arm64", "aarch64"]
        safe = [a for a in ext_matches if not any(op in a["name"].lower() for op in opposite)]
        for kw in prefs:
            hit = next((a for a in safe if kw in a["name"].lower()), None)
            if hit:
                return hit
        if safe:
            return safe[0]
        return ext_matches[0]
    return None


def install_or_update_oppi_desktop(sys_info: Dict[str, str], existing: List[Dict]) -> None:
    """Installs or updates Oppi Desktop GUI (pi-gui) and ensures the Pi/Oppi runtime + extension are registered."""
    is_update = len(existing) > 0
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} Oppi Desktop GUI (pi-gui)...")

    if len(existing) > 1:
        cleanup_duplicate_component("oppi_desktop", existing, sys_info)
        existing = detect_component_installs(sys_info)["oppi_desktop"]

    # pi-gui wraps the Pi coding agent runtime & ~/.pi/agent settings; ensure Oppi extension is registered
    if not _find_pi_binary(sys_info):
        print("  Note: pi-gui uses the Pi + Hugging Face Oppi engine underneath — installing Pi runtime first...")
        install_or_update_oppi(sys_info, detect_component_installs(sys_info)["oppi"])
    else:
        _ensure_oppi_in_pi_settings()

    os_name = sys_info["os"]
    family = sys_info["family"]
    arch = sys_info["arch"]
    src = existing[0]["source"] if existing else ""

    if os_name == "darwin" and shutil.which("brew"):
        if not is_update:
            run_cmd(["brew", "tap", "minghinmatthewlam/tap"], check=False)
        verb = "upgrade" if is_update else "install"
        if run_cmd(["brew", verb, "--cask", "minghinmatthewlam/tap/pi-gui"], check=False) == 0:
            print("  Oppi Desktop GUI (pi-gui) installed/updated via Homebrew!")
            return

    try:
        rel = _fetch_latest_github_release(OPPI_GUI_REPO)
        assets = rel.get("assets", [])
    except Exception as e:
        print(f"  Could not query pi-gui GitHub releases ({e}). Download manually from https://github.com/{OPPI_GUI_REPO}/releases")
        return

    tmp_dir = Path(tempfile.gettempdir())
    if os_name == "darwin":
        asset = _pick_desktop_release_asset(assets, os_name, arch, [".dmg", ".zip"])
        if asset:
            pkg = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            run_cmd(["open", str(pkg)], check=False)
            print("  Opened pi-gui installer — drag pi-gui into Applications to finish.")
        else:
            print(f"  No macOS pi-gui binary matched ({arch}). Visit https://github.com/{OPPI_GUI_REPO}/releases")
    elif os_name == "windows":
        asset = _pick_desktop_release_asset(assets, os_name, arch, [".exe", ".msi"], prefer_keywords=["setup", "portable"])
        if asset:
            exe = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            if "portable" in asset["name"].lower():
                target_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "pi-gui"
                target_dir.mkdir(parents=True, exist_ok=True)
                dest = target_dir / "pi-gui.exe"
                shutil.copy2(exe, dest)
                print(f"  Installed Oppi Desktop GUI (portable) to: {dest}")
            else:
                run_cmd([str(exe)], check=False)
                print("  Launched pi-gui installer.")
        else:
            print(f"  No Windows pi-gui binary matched ({arch}). Visit https://github.com/{OPPI_GUI_REPO}/releases")
    elif os_name == "linux":
        use_deb = (family == "debian" and src != "appimage")
        deb_asset = _pick_desktop_release_asset(assets, os_name, arch, [".deb"]) if use_deb else None
        app_asset = _pick_desktop_release_asset(assets, os_name, arch, [".AppImage", ".appimage"])
        rpm_asset = _pick_desktop_release_asset(assets, os_name, arch, [".rpm"]) if family in ("redhat", "suse") else None

        if deb_asset:
            deb = download_file_resume(deb_asset["browser_download_url"], tmp_dir / deb_asset["name"], deb_asset.get("size", 0))
            if run_cmd(["sudo", "apt-get", "install", "-y", str(deb)], check=False) != 0:
                run_cmd(["sudo", "dpkg", "-i", str(deb)], check=False)
            print("  Oppi Desktop GUI (pi-gui) installed/updated!")
        elif app_asset:
            app_dir = Path.home() / ".local" / "bin"
            app_dir.mkdir(parents=True, exist_ok=True)
            app_path = app_dir / "pi-gui.AppImage"
            download_file_resume(app_asset["browser_download_url"], app_path, app_asset.get("size", 0))
            app_path.chmod(0o755)
            d_dir = Path.home() / ".local" / "share" / "applications"
            d_dir.mkdir(parents=True, exist_ok=True)
            (d_dir / "pi-gui.desktop").write_text(
                f"[Desktop Entry]\nName=Oppi (pi-gui)\nComment=Desktop GUI for Oppi / Pi Coding Agent\n"
                f"Exec={app_path} --no-sandbox\nType=Application\nCategories=Development;IDE;\nTerminal=false\n",
                encoding="utf-8",
            )
            print(f"  Oppi Desktop GUI (pi-gui) installed to {app_path} and added to your app launcher!")
        elif rpm_asset:
            rpm = download_file_resume(rpm_asset["browser_download_url"], tmp_dir / rpm_asset["name"], rpm_asset.get("size", 0))
            pm = "dnf" if shutil.which("dnf") else "zypper"
            run_cmd(["sudo", pm, "install", "-y", str(rpm)], check=False)
            print("  Oppi Desktop GUI (pi-gui) installed/updated!")
        else:
            print(f"  No Linux pi-gui binary matched ({arch}). Visit https://github.com/{OPPI_GUI_REPO}/releases")


def _install_dsh_web_desktop_launcher(sys_info: Dict[str, str]) -> None:
    """Creates an OS-native desktop launcher that opens DeepSeek Harness Web UI (`dsh web`) as a fallback GUI."""
    os_name = sys_info["os"]
    dsh_bin = shutil.which("dsh") or str(Path.home() / ".npm-global" / "bin" / "dsh")
    if os_name == "linux":
        app_dir = Path.home() / ".local" / "bin"
        app_dir.mkdir(parents=True, exist_ok=True)
        launcher = app_dir / "dsh-web-gui"
        launcher.write_text(
            "#!/usr/bin/env bash\n"
            'export PATH="$HOME/.npm-global/bin:$HOME/.local/bin:$PATH"\n'
            f'if command -v dsh >/dev/null 2>&1; then exec dsh web; elif [ -x "{dsh_bin}" ]; then exec "{dsh_bin}" web; else exec npx -y @deepseek-ai/dsh web; fi\n',
            encoding="utf-8",
        )
        launcher.chmod(0o755)
        d_dir = Path.home() / ".local" / "share" / "applications"
        d_dir.mkdir(parents=True, exist_ok=True)
        (d_dir / "deepseek-harness-desktop.desktop").write_text(
            f"[Desktop Entry]\nName=DeepSeek Harness\nComment=DeepSeek Harness Local Web GUI\n"
            f"Exec={launcher}\nType=Application\nCategories=Development;IDE;\nTerminal=true\n",
            encoding="utf-8",
        )
        print(f"  Created DeepSeek Harness GUI launcher: {launcher} (also added to your app menu).")
    elif os_name == "darwin":
        app_dir = Path.home() / "Applications"
        app_dir.mkdir(parents=True, exist_ok=True)
        launcher = app_dir / "DeepSeek Harness Web.command"
        launcher.write_text(
            "#!/bin/bash\n"
            'export PATH="$HOME/.npm-global/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"\n'
            'if command -v dsh >/dev/null 2>&1; then dsh web; else npx -y @deepseek-ai/dsh web; fi\n',
            encoding="utf-8",
        )
        launcher.chmod(0o755)
        print(f"  Created DeepSeek Harness GUI launcher: {launcher}")
    elif os_name == "windows":
        target_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DeepSeek Harness"
        target_dir.mkdir(parents=True, exist_ok=True)
        launcher = target_dir / "DeepSeek-Harness-Web.bat"
        launcher.write_text(
            "@echo off\r\n"
            "where dsh >nul 2>&1 && (dsh web) || (npx -y @deepseek-ai/dsh web)\r\n",
            encoding="utf-8",
        )
        print(f"  Created DeepSeek Harness GUI launcher: {launcher}")


def install_or_update_deepseek_desktop(sys_info: Dict[str, str], existing: List[Dict]) -> None:
    """Installs or updates DeepSeek Harness Desktop GUI (with automatic Web UI desktop launcher fallback)."""
    is_update = len(existing) > 0
    print(f"\n==> {'Updating existing' if is_update else 'Installing'} DeepSeek Harness Desktop (GUI)...")

    if len(existing) > 1:
        cleanup_duplicate_component("deepseek_desktop", existing, sys_info)
        existing = detect_component_installs(sys_info)["deepseek_desktop"]

    _configure_dsh_local_env(sys_info)
    os_name = sys_info["os"]
    family = sys_info["family"]
    arch = sys_info["arch"]
    src = existing[0]["source"] if existing else ""

    try:
        rel = _fetch_latest_github_release(DSH_GUI_REPO)
        assets = rel.get("assets", [])
    except Exception as e:
        print(f"  Could not query DeepSeek Harness Desktop releases ({e}).")
        print("  Setting up a native desktop launcher for DeepSeek Harness Web UI (`dsh web`) instead...")
        _install_dsh_web_desktop_launcher(sys_info)
        return

    tmp_dir = Path(tempfile.gettempdir())
    installed_native = False
    if os_name == "darwin":
        asset = _pick_desktop_release_asset(assets, os_name, arch, [".dmg", ".zip"])
        if asset:
            pkg = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            run_cmd(["open", str(pkg)], check=False)
            print("  Opened DeepSeek Harness Desktop installer — drag the app into Applications to finish.")
            installed_native = True
    elif os_name == "windows":
        asset = _pick_desktop_release_asset(assets, os_name, arch, [".exe", ".msi"], prefer_keywords=["setup", "nsis", "x64"])
        if asset:
            exe = download_file_resume(asset["browser_download_url"], tmp_dir / asset["name"], asset.get("size", 0))
            if asset["name"].lower().endswith(".msi"):
                run_cmd(["msiexec", "/i", str(exe)], check=False)
            else:
                run_cmd([str(exe)], check=False)
            print("  Launched DeepSeek Harness Desktop installer.")
            installed_native = True
    elif os_name == "linux":
        use_deb = (family == "debian" and src != "appimage")
        deb_asset = _pick_desktop_release_asset(assets, os_name, arch, [".deb"]) if use_deb else None
        app_asset = _pick_desktop_release_asset(assets, os_name, arch, [".AppImage", ".appimage"])
        rpm_asset = _pick_desktop_release_asset(assets, os_name, arch, [".rpm"]) if family in ("redhat", "suse") else None

        if deb_asset:
            deb = download_file_resume(deb_asset["browser_download_url"], tmp_dir / deb_asset["name"], deb_asset.get("size", 0))
            if run_cmd(["sudo", "apt-get", "install", "-y", str(deb)], check=False) != 0:
                run_cmd(["sudo", "dpkg", "-i", str(deb)], check=False)
            print("  DeepSeek Harness Desktop (GUI) installed/updated!")
            installed_native = True
        elif app_asset:
            app_dir = Path.home() / ".local" / "bin"
            app_dir.mkdir(parents=True, exist_ok=True)
            app_path = app_dir / "deepseek-harness-desktop.AppImage"
            download_file_resume(app_asset["browser_download_url"], app_path, app_asset.get("size", 0))
            app_path.chmod(0o755)
            d_dir = Path.home() / ".local" / "share" / "applications"
            d_dir.mkdir(parents=True, exist_ok=True)
            (d_dir / "deepseek-harness-desktop.desktop").write_text(
                f"[Desktop Entry]\nName=DeepSeek Harness\nComment=DeepSeek Harness Desktop GUI\n"
                f"Exec={app_path} --no-sandbox\nType=Application\nCategories=Development;IDE;\nTerminal=false\n",
                encoding="utf-8",
            )
            print(f"  DeepSeek Harness Desktop (GUI) installed to {app_path} and added to your app launcher!")
            installed_native = True
        elif rpm_asset:
            rpm = download_file_resume(rpm_asset["browser_download_url"], tmp_dir / rpm_asset["name"], rpm_asset.get("size", 0))
            pm = "dnf" if shutil.which("dnf") else "zypper"
            run_cmd(["sudo", pm, "install", "-y", str(rpm)], check=False)
            print("  DeepSeek Harness Desktop (GUI) installed/updated!")
            installed_native = True

    if not installed_native:
        print(f"  No native DeepSeek Harness Desktop binary matched ({os_name}/{arch}).")
        print("  Creating a native desktop launcher for DeepSeek Harness Web UI (`dsh web`) instead...")
        _install_dsh_web_desktop_launcher(sys_info)


# ==============================================================================
# Zero-Duplication Shared Model Store (Ollama Blobs <-> llama-models Links)
# ==============================================================================

def _safe_ollama_chmod_target(path: Path) -> Path:
    """Never chmod /var/lib or /usr/share; scope strictly to the ollama root directory."""
    p = path.resolve() if path.exists() else path
    for root in (Path("/var/lib/ollama"), Path("/usr/share/ollama")):
        if p == root or root in p.parents:
            return root
    if p.name == "models" and p.parent.name == ".ollama":
        return p.parent
    return p


def find_ollama_model_stores(prompt_fix_permissions: bool = True) -> List[Path]:
    # On Linux/Arch/CachyOS, open 0700 /var/lib/ollama first so subpaths are visible without false duplicates
    if prompt_fix_permissions and platform.system().lower() == "linux":
        for sys_root in (Path("/var/lib/ollama"), Path("/usr/share/ollama")):
            try:
                if sys_root.exists() and sys_root.is_dir() and not os.access(sys_root, os.R_OK | os.X_OK):
                    print(f"\n  [PERMISSION] {sys_root} is owned by 'ollama' and unreadable by your user.")
                    if prompt_yes_no(f"  Grant read/execute access (sudo chmod -R a+rX {sys_root}) so llama-server can share blobs?", default=True):
                        run_cmd(["sudo", "chmod", "-R", "a+rX", str(sys_root)], check=False)
            except Exception:
                pass

    candidates: List[Path] = []
    if env_dir := os.environ.get("OLLAMA_MODELS"):
        candidates.append(Path(env_dir))
    candidates += [
        Path.home() / ".ollama" / "models",
        Path("/var/lib/ollama/.ollama/models"),
        Path("/var/lib/ollama/models"),
        Path("/var/lib/ollama"),
        Path("/usr/share/ollama/.ollama/models"),
        Path("/usr/share/ollama/models"),
    ]
    found: List[Path] = []
    seen = set()
    for c in candidates:
        try:
            if c.exists() and c.is_dir():
                rp = str(c.resolve())
                if rp not in seen and ((c / "blobs").exists() or (c / "manifests").exists()):
                    seen.add(rp)
                    found.append(c)
        except Exception:
            pass
    return found


def ensure_linux_ollama_store_readable(store: Path) -> bool:
    blobs = store / "blobs"
    manifests = store / "manifests"
    needs_chmod = False
    try:
        if manifests.exists():
            list(manifests.rglob("*"))
        if blobs.exists():
            for b in blobs.iterdir():
                if b.is_file() and not os.access(b, os.R_OK):
                    needs_chmod = True
                    break
    except PermissionError:
        needs_chmod = True

    if not needs_chmod:
        return True

    if platform.system().lower() == "linux":
        target = _safe_ollama_chmod_target(store)
        print(f"\n  [PERMISSION] Some Ollama blobs/manifests in {target} are not readable by your user.")
        if prompt_yes_no(f"  Grant read/execute access (sudo chmod -R a+rX {target}) so llama-server can share blobs?", default=True):
            run_cmd(["sudo", "chmod", "-R", "a+rX", str(target)], check=False)
            return True
    return False


def is_gguf_file(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"GGUF"
    except Exception:
        return False


_GGUF_SCALAR_SIZES = {
    0: 1,   # UINT8
    1: 1,   # INT8
    2: 2,   # UINT16
    3: 2,   # INT16
    4: 4,   # UINT32
    5: 4,   # INT32
    6: 4,   # FLOAT32
    7: 1,   # BOOL
    10: 8,  # UINT64
    11: 8,  # INT64
    12: 8,  # FLOAT64
}

_GGUF_LLM_TENSOR_PREFIXES = (
    "blk.",
    "token_embd.",
    "output.",
    "output_norm.",
)

_GGUF_EMBEDDED_MM_PREFIXES = (
    "v.",
    "mm.",
    "vision.",
    "visual.",
    "vision_tower.",
    "vision_model.",
    "model.visual.",
    "multi_modal_projector.",
    "mmproj.",
    "a.",
    "audio.",
    "audio_tower.",
    "mtmd.",
)


def inspect_gguf_for_llamacpp_compat(path: Path) -> Tuple[bool, str]:
    """
    Fast pure-Python GGUF v2/v3 header + tensor-table inspector (reads only the metadata/header).
    Detects Ollama-native monolithic multimodal GGUFs (e.g., devstral-small-2, gemma3/4,
    mistral-small3, qwen2.5vl/3.5, llama4) where vision/audio tensors are embedded inside
    the main LLM blob. llama.cpp requires model + mmproj in separate GGUFs and otherwise
    aborts with `done_getting_tensors: wrong number of tensors`.
    """
    def _read_exact(f, n: int) -> bytes:
        buf = f.read(n)
        if len(buf) != n:
            raise EOFError("Truncated GGUF header")
        return buf

    def _skip_bytes(f, n: int) -> None:
        if n <= 0:
            return
        if n <= 4096:
            if len(f.read(n)) != n:
                raise EOFError("Truncated GGUF payload")
        else:
            f.seek(n, os.SEEK_CUR)

    def _skip_gguf_value(f, vtype: int, depth: int = 0) -> None:
        if depth > 4:
            raise ValueError("Nested GGUF array too deep")
        sz = _GGUF_SCALAR_SIZES.get(vtype)
        if sz is not None:
            _skip_bytes(f, sz)
            return
        if vtype == 8:  # STRING
            (slen,) = struct.unpack("<Q", _read_exact(f, 8))
            _skip_bytes(f, slen)
            return
        if vtype == 9:  # ARRAY
            elem_type, count = struct.unpack("<IQ", _read_exact(f, 12))
            if count > 50_000_000:
                raise ValueError("Unreasonable GGUF array count")
            elem_sz = _GGUF_SCALAR_SIZES.get(elem_type)
            if elem_sz is not None:
                _skip_bytes(f, elem_sz * count)
            elif elem_type == 8:
                for _ in range(count):
                    (slen,) = struct.unpack("<Q", _read_exact(f, 8))
                    _skip_bytes(f, slen)
            else:
                for _ in range(count):
                    _skip_gguf_value(f, elem_type, depth + 1)
            return
        raise ValueError(f"Unknown GGUF value type {vtype}")

    try:
        with open(path, "rb") as f:
            magic = f.read(4)
            if magic != b"GGUF":
                return False, "not a GGUF file"
            version, tensor_count, kv_count = struct.unpack("<IQQ", _read_exact(f, 20))
            if version not in (2, 3) or tensor_count > 100_000 or kv_count > 100_000:
                return True, f"unverified GGUF v{version}"

            arch = "unknown"
            for _ in range(kv_count):
                (klen,) = struct.unpack("<Q", _read_exact(f, 8))
                if klen > 65536:
                    return True, "unverified (oversized key)"
                key = _read_exact(f, klen).decode("utf-8", errors="ignore")
                (vtype,) = struct.unpack("<I", _read_exact(f, 4))
                if key == "general.architecture" and vtype == 8:
                    (slen,) = struct.unpack("<Q", _read_exact(f, 8))
                    if slen <= 256:
                        arch = _read_exact(f, slen).decode("utf-8", errors="ignore")
                    else:
                        _skip_bytes(f, slen)
                else:
                    _skip_gguf_value(f, vtype)

            n_llm = 0
            n_mm = 0
            for _ in range(tensor_count):
                (nlen,) = struct.unpack("<Q", _read_exact(f, 8))
                if nlen > 4096:
                    return True, "unverified (oversized tensor name)"
                tname = _read_exact(f, nlen).decode("utf-8", errors="ignore")
                (n_dims,) = struct.unpack("<I", _read_exact(f, 4))
                if n_dims > 16:
                    return True, "unverified (invalid tensor dims)"
                # Skip dimensions (n_dims * uint64) + ggml_type (uint32) + offset (uint64)
                _skip_bytes(f, n_dims * 8 + 12)

                if tname.startswith(_GGUF_EMBEDDED_MM_PREFIXES):
                    n_mm += 1
                elif tname.startswith(_GGUF_LLM_TENSOR_PREFIXES):
                    n_llm += 1

            if n_llm > 0 and n_mm > 0:
                return (
                    False,
                    f"Ollama monolithic multimodal GGUF ({arch}, {tensor_count} tensors: {n_llm} text + {n_mm} embedded vision/audio) — llama.cpp requires separate model + mmproj GGUFs",
                )
            return True, f"OK ({arch}, {tensor_count} tensors)"
    except Exception:
        # Fail open on unexpected/permission errors so valid GGUFs are never mistakenly blocked
        return True, "unverified"


def create_zero_copy_link(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        try:
            if dst.resolve() == src.resolve():
                return "exists"
        except Exception:
            pass
        dst.unlink(missing_ok=True)

    try:
        os.symlink(src, dst)
        return "symlink"
    except OSError:
        # Windows unprivileged fallback: NTFS hardlink (same volume, 0 extra bytes!)
        os.link(src, dst)
        return "hardlink"


def scan_ollama_manifests(store: Path) -> List[Dict]:
    manifests_dir = store / "manifests"
    blobs_dir = store / "blobs"
    results = []
    if not manifests_dir.exists():
        return results

    for mf in manifests_dir.rglob("*"):
        if not mf.is_file():
            continue
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            continue
        rel = mf.relative_to(manifests_dir).parts
        if len(rel) >= 4:
            reg, ns, model, tag = rel[0], rel[1], rel[2], rel[3]
            if reg == "registry.ollama.ai" and ns == "library":
                friendly = f"{model}:{tag}"
            elif reg == "hf.co":
                friendly = f"hf.co/{ns}/{model}:{tag}"
            else:
                friendly = f"{ns}/{model}:{tag}"
        else:
            friendly = "/".join(rel)

        model_blob = None
        proj_blob = None
        total_size = 0
        for layer in data.get("layers", []):
            mt = layer.get("mediaType", "")
            dg = layer.get("digest", "").replace(":", "-")
            total_size += layer.get("size", 0)
            bp = blobs_dir / dg
            if mt == "application/vnd.ollama.image.model" and bp.exists():
                model_blob = bp
            elif mt == "application/vnd.ollama.image.projector" and bp.exists():
                proj_blob = bp

        if model_blob and is_gguf_file(model_blob):
            results.append({
                "name": friendly,
                "safe_dir": re.sub(r'[^a-zA-Z0-9._-]', '-', friendly.replace(":", "-")),
                "model_blob": model_blob,
                "proj_blob": proj_blob,
                "size": total_size,
            })
    return results


def sync_shared_models_between_engines(backend: str) -> Dict[str, List[str]]:
    """
    Ensures every compatible local model exists ONCE on disk and is linked cleanly to enabled engines.
    Automatically skips and unlinks Ollama monolithic multimodal GGUF blobs that llama.cpp cannot load.
    """
    summary: Dict[str, List[str]] = {
        "linked": [],
        "skipped_incompatible": [],
        "removed_incompatible": [],
    }
    stores = find_ollama_model_stores()
    mdir = get_llama_models_dir()
    mdir.mkdir(parents=True, exist_ok=True)

    ollama_entries: List[Dict] = []
    for st in stores:
        ensure_linux_ollama_store_readable(st)
        ollama_entries.extend(scan_ollama_manifests(st))

    if backend in ("llamacpp", "both") and ollama_entries:
        print(f"\n==> Checking & linking {len(ollama_entries)} Ollama GGUF model(s) into {mdir} (0 extra disk space)...")
        for item in ollama_entries:
            compat, reason = inspect_gguf_for_llamacpp_compat(item["model_blob"])
            d = mdir / item["safe_dir"]
            dst_model = d / f"{item['safe_dir']}.gguf"
            if not compat:
                summary["skipped_incompatible"].append(item["safe_dir"])
                cleaned_existing = False
                if d.exists():
                    for candidate in list(d.glob("*.gguf")):
                        if candidate.is_symlink():
                            candidate.unlink(missing_ok=True)
                            cleaned_existing = True
                    if d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
                if cleaned_existing:
                    summary["removed_incompatible"].append(item["safe_dir"])
                    print(f"  [CLEANED] Removed incompatible llama.cpp link '{item['safe_dir']}' ({reason})")
                else:
                    print(f"  [OLLAMA-ONLY] Skipped linking '{item['name']}' to llama.cpp ({reason})")
                print("                -> Use via Ollama provider, or download a split Hugging Face GGUF (Option 3 -> 2) for llama.cpp.")
                continue

            d.mkdir(parents=True, exist_ok=True)
            kind = create_zero_copy_link(item["model_blob"], dst_model)
            if item["proj_blob"]:
                # llama-server --models-dir requires mmproj filenames to start with "mmproj"
                legacy_proj = d / f"{item['safe_dir']}-mmproj.gguf"
                if legacy_proj.is_symlink():
                    legacy_proj.unlink(missing_ok=True)
                create_zero_copy_link(item["proj_blob"], d / f"mmproj-{item['safe_dir']}.gguf")
            if kind != "exists":
                summary["linked"].append(item["safe_dir"])
                print(f"  Linked [{kind}]: {item['name']} -> {dst_model.name}")

    # Sweep existing llama-models symlinks: remove dangling links AND any stale incompatible monolithic symlinks
    for gguf in list(mdir.rglob("*.gguf")):
        if not gguf.is_symlink():
            continue
        if not gguf.exists():
            print(f"  Cleaned dangling link: {gguf}")
            gguf.unlink(missing_ok=True)
            if gguf.parent != mdir and gguf.parent.exists() and not any(gguf.parent.iterdir()):
                gguf.parent.rmdir()
            continue
        if "mmproj" not in gguf.name.lower():
            compat, reason = inspect_gguf_for_llamacpp_compat(gguf)
            if not compat:
                model_dir_name = gguf.parent.name if gguf.parent != mdir else gguf.stem
                print(f"  [CLEANED] Removed incompatible symlink '{gguf.name}' ({reason})")
                gguf.unlink(missing_ok=True)
                if model_dir_name not in summary["removed_incompatible"]:
                    summary["removed_incompatible"].append(model_dir_name)
                if gguf.parent != mdir and gguf.parent.exists() and not any(gguf.parent.iterdir()):
                    gguf.parent.rmdir()

    return summary


def audit_and_cleanup_duplicates(sys_info: Dict[str, str], backend: str) -> None:
    print("\n" + "=" * 74)
    print("  Duplicate Component & Duplicate Model Weight Audit")
    print("=" * 74)

    installs = detect_component_installs(sys_info)
    found_any_dup = False
    for comp, label in [
        ("opencode_cli", "OpenCode CLI"),
        ("opencode_desktop", "OpenCode Desktop"),
        ("oppi", "Oppi CLI (Pi)"),
        ("oppi_desktop", "Oppi Desktop (pi-gui)"),
        ("deepseek_harness", "DeepSeek CLI (dsh)"),
        ("deepseek_desktop", "DeepSeek Desktop GUI"),
        ("ollama", "Ollama"),
        ("llamacpp", "llama.cpp (llama-server)"),
    ]:
        if len(installs[comp]) > 1:
            found_any_dup = True
            cleanup_duplicate_component(comp, installs[comp], sys_info)
        else:
            status = f"{installs[comp][0]['path']} [{installs[comp][0]['source']}]" if installs[comp] else "Not installed"
            print(f"  OK  {label:<22}: {status}")

    # Check duplicate Ollama model stores
    stores = find_ollama_model_stores()
    if len(stores) > 1:
        found_any_dup = True
        print("\n  [DUPLICATE OLLAMA MODEL STORES DETECTED]:")
        for i, st in enumerate(stores, 1):
            sz = sum(f.stat().st_size for f in st.rglob("*") if f.is_file()) / (1024 ** 3)
            print(f"    {i}) {st}  ({sz:.1f} GiB)")
        print("  Note: Usually caused by running Ollama both as systemd service and manual user.")
        print("  Clean the unused store manually or remove unneeded models after verifying 'ollama list'.")

    # Check standalone unlinked GGUF files in llama-models when Ollama is active
    mdir = get_llama_models_dir()
    if mdir.exists() and stores and backend in ("ollama", "both"):
        standalone_dirs = []
        for d in sorted(mdir.iterdir()):
            if d.is_dir():
                real_ggufs = [f for f in d.glob("*.gguf") if not f.is_symlink() and f.stat().st_nlink == 1 and "mmproj" not in f.name.lower()]
                if real_ggufs:
                    standalone_dirs.append((d, real_ggufs))
        if standalone_dirs:
            found_any_dup = True
            print("\n  [STANDALONE GGUFs IN llama-models/] (not yet deduplicated via Ollama blobs):")
            for d, files in standalone_dirs:
                sz = sum(f.stat().st_size for f in d.glob("*.gguf")) / (1024 ** 3)
                print(f"    - {d.name} ({sz:.2f} GiB)")
            if prompt_yes_no("  Import these into Ollama and replace local copies with 0-byte links to Ollama blobs?", default=True) and ensure_ollama_running(sys_info):
                for d, files in standalone_dirs:
                    model_name = d.name.lower()
                    mf = d / "Modelfile.tmp"
                    mmprojs = [f for f in sorted(d.glob("*.gguf")) if "mmproj" in f.name.lower()]
                    mf_lines = [f"FROM {f}" for f in sorted(files)] + [f"FROM {mp}" for mp in mmprojs]
                    mf.write_text("\n".join(mf_lines) + "\n", encoding="utf-8")
                    try:
                        run_cmd(["ollama", "create", model_name, "-f", str(mf)])
                        mf.unlink(missing_ok=True)
                        for f in d.glob("*.gguf"):
                            f.unlink(missing_ok=True)
                        sync_shared_models_between_engines(backend)
                    except Exception as e:
                        print(f"    Skipped {d.name}: {e}")
                        mf.unlink(missing_ok=True)

    # Check partial files in Ollama blobs
    for st in stores:
        partials = list((st / "blobs").glob("*-partial*")) if (st / "blobs").exists() else []
        if partials:
            found_any_dup = True
            sz = sum(p.stat().st_size for p in partials) / (1024 ** 3)
            if prompt_yes_no(f"\n  Found {len(partials)} incomplete Ollama download partial(s) ({sz:.2f} GiB) in {st}. Delete?", default=True):
                for p in partials:
                    try:
                        p.unlink()
                    except PermissionError:
                        run_cmd(["sudo", "rm", "-f", str(p)], check=False)

    # Check leftover interrupted HF download staging dirs (both on-disk cache and legacy /tmp)
    stale_dl_dirs: List[Path] = []
    for root in (get_download_staging_dir(), Path(tempfile.gettempdir())):
        if root.exists():
            for dl_dir in sorted(root.glob("dl-*")):
                if dl_dir.is_dir() and any(dl_dir.glob("*.gguf")):
                    stale_dl_dirs.append(dl_dir)
    if stale_dl_dirs:
        found_any_dup = True
        total_dl_sz = sum(_dir_size_bytes(d) for d in stale_dl_dirs) / (1024 ** 3)
        print(f"\n  Found {len(stale_dl_dirs)} interrupted model download folder(s) ({total_dl_sz:.2f} GiB):")
        for d in stale_dl_dirs:
            print(f"    - {d} ({_format_bytes(_dir_size_bytes(d))})")
        if prompt_yes_no("  Delete these incomplete download folder(s) to reclaim space?", default=True):
            for d in stale_dl_dirs:
                _safe_remove_path(d, require_sudo_if_needed=False)

    if not found_any_dup:
        print("\n  No duplicate binaries or duplicate model weights found!")


# ==============================================================================
# Unified Model Downloader (Respects Backend & Prevents Duplicate Downloads)
# ==============================================================================

def get_installed_ollama_models() -> List[str]:
    if ollama_api_up():
        try:
            data = http_get_json(f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api/tags", timeout=3)
            names = [m["name"] for m in data.get("models", []) if m.get("name")]
            if names:
                return names
        except Exception:
            pass
    if shutil.which("ollama"):
        try:
            out = subprocess.check_output(["ollama", "list"], text=True, stderr=subprocess.DEVNULL)
            return [ln.split()[0] for ln in out.strip().splitlines()[1:] if ln.strip()]
        except Exception:
            pass
    return []


def get_installed_llamacpp_models() -> List[str]:
    # Prefer live model IDs directly from llama-server so opencode.json matches router mode exactly
    try:
        data = http_get_json(f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1/models", timeout=3)
        live_ids = [m["id"] for m in data.get("data", []) if m.get("id")]
        if live_ids:
            return live_ids
    except Exception:
        pass

    mdir = get_llama_models_dir()
    if not mdir.exists():
        return []
    found = []
    for entry in sorted(mdir.iterdir()):
        if entry.is_dir() and any(f for f in entry.glob("*.gguf") if "mmproj" not in f.name.lower()):
            found.append(entry.name)
    return found


def fetch_hf_repo_files(repo: str) -> List[Dict]:
    url = f"https://huggingface.co/api/models/{urllib.parse.quote(repo, safe='/')}?blobs=true"
    data = http_get_json(url, timeout=20)
    return [{"name": s["rfilename"], "size": s.get("size", 0)} for s in data.get("siblings", []) if s.get("rfilename", "").lower().endswith(".gguf")]


def download_and_link_model(
    sys_info: Dict[str, str],
    backend: str,
    ollama_tag: Optional[str] = None,
    hf_repo: Optional[str] = None,
    hf_quant: str = "Q4_K_M",
    alias: Optional[str] = None,
) -> None:
    """
    Downloads a model ONCE and shares it across whichever engines are enabled:
      - ollama only: `ollama pull` (or `ollama create` for multi-shard HF)
      - llamacpp only: direct GGUF download into `llama-models/`
      - both: pulls into Ollama canonical store, then creates 0-byte links into `llama-models/`
    Skips if already present on disk!
    """
    installed_ol = set(get_installed_ollama_models())
    installed_lc = set(get_installed_llamacpp_models())

    if ollama_tag and not hf_repo:
        if backend in ("ollama", "both"):
            if ollama_tag in installed_ol or f"{ollama_tag}:latest" in installed_ol:
                print(f"--- Skipping {ollama_tag} (already downloaded in Ollama) ---")
            else:
                ensure_ollama_running(sys_info)
                print(f"\n--- Pulling {ollama_tag} into shared store ---")
                run_cmd(["ollama", "pull", ollama_tag])
            if backend == "both":
                sync_shared_models_between_engines("both")
            return
        else:
            print(f"  Note: '{ollama_tag}' is an Ollama library tag; searching Hugging Face GGUFs instead or pull via HF.")
            return

    if hf_repo:
        clean_name = alias or f"{hf_repo.split('/')[-1].replace('-GGUF', '')}-{hf_quant}"
        clean_name = re.sub(r'[^a-zA-Z0-9._-]', '-', clean_name)
        ol_name = clean_name.lower()

        if backend in ("ollama", "both") and (ol_name in installed_ol or f"{ol_name}:latest" in installed_ol or f"hf.co/{hf_repo}:{hf_quant}" in installed_ol):
            print(f"--- Skipping {clean_name} (already exists in Ollama) ---")
            if backend == "both":
                sync_shared_models_between_engines("both")
            return
        if backend == "llamacpp" and clean_name in installed_lc:
            print(f"--- Skipping {clean_name} (already exists in llama-models) ---")
            return

        files = fetch_hf_repo_files(hf_repo)
        model_files = [f for f in files if "mmproj" not in f["name"].lower()]
        mmproj_files = [f for f in files if "mmproj" in f["name"].lower()]
        q_low = hf_quant.lower()
        matched = [f for f in model_files if q_low in f["name"].lower()]
        if not matched:
            for fb in ("ud-q4_k_xl", "q4_k_m", "iq4_xs", "q6_k", "q8_0"):
                matched = [f for f in model_files if fb in f["name"].lower()]
                if matched:
                    hf_quant = fb.upper()
                    break
        if not matched:
            raise RuntimeError(f"Quant '{hf_quant}' not found in {hf_repo}.")

        if len(matched) > 1:
            base0 = re.sub(r'-\d{5}-of-\d{5}\.gguf$', '', matched[0]["name"], flags=re.I)
            matched = [f for f in matched if re.sub(r'-\d{5}-of-\d{5}\.gguf$', '', f["name"], flags=re.I) == base0]

        is_single = (len(matched) == 1) and not mmproj_files

        if backend in ("ollama", "both") and is_single:
            ensure_ollama_running(sys_info)
            hf_ref = f"hf.co/{hf_repo}:{hf_quant}"
            print(f"\n--- Pulling {hf_ref} via Ollama ---")
            if run_cmd(["ollama", "pull", hf_ref], check=False) == 0:
                run_cmd(["ollama", "cp", hf_ref, ol_name], check=False)
                run_cmd(["ollama", "rm", hf_ref], check=False)
                if backend == "both":
                    sync_shared_models_between_engines("both")
                return

        # Stage large HF downloads on persistent disk (NEVER /tmp, which is RAM-backed tmpfs on many Linux distros)
        target_dir = (get_download_staging_dir() / f"dl-{clean_name}") if backend in ("ollama", "both") else (get_llama_models_dir() / clean_name)
        target_dir.mkdir(parents=True, exist_ok=True)

        chosen_mmproj = None
        for pref in ("f16", "bf16", "q8_0", ""):
            chosen_mmproj = next((m for m in mmproj_files if pref in m["name"].lower()), None)
            if chosen_mmproj:
                break

        planned_files = list(matched) + ([chosen_mmproj] if chosen_mmproj else [])
        remaining_bytes = 0
        for pf in planned_files:
            exp = int(pf.get("size", 0) or 0)
            dest_p = target_dir / Path(pf["name"]).name
            have = dest_p.stat().st_size if dest_p.exists() else 0
            remaining_bytes += max(0, exp - have)
        if remaining_bytes > 0:
            free_bytes = shutil.disk_usage(target_dir).free
            if remaining_bytes + (512 * 1024 * 1024) > free_bytes:
                raise RuntimeError(
                    f"Not enough free space on {target_dir} "
                    f"(need ~{remaining_bytes / (1024 ** 3):.2f} GiB, have {free_bytes / (1024 ** 3):.2f} GiB free)."
                )

        for mf in matched:
            url = f"https://huggingface.co/{hf_repo}/resolve/main/{urllib.parse.quote(mf['name'])}"
            download_file_resume(url, target_dir / Path(mf["name"]).name, mf.get("size", 0))

        if chosen_mmproj:
            url = f"https://huggingface.co/{hf_repo}/resolve/main/{urllib.parse.quote(chosen_mmproj['name'])}"
            download_file_resume(url, target_dir / Path(chosen_mmproj["name"]).name, chosen_mmproj.get("size", 0))

        if backend in ("ollama", "both"):
            ensure_ollama_running(sys_info)
            mf_path = target_dir / "Modelfile"
            mf_lines = [f"FROM {target_dir / Path(mf['name']).name}" for mf in matched]
            if chosen_mmproj:
                mf_lines.append(f"FROM {target_dir / Path(chosen_mmproj['name']).name}")
            mf_path.write_text("\n".join(mf_lines) + "\n", encoding="utf-8")
            print(f"--- Importing into Ollama canonical blob store as '{ol_name}' ---")
            run_cmd(["ollama", "create", ol_name, "-f", str(mf_path)])
            shutil.rmtree(target_dir, ignore_errors=True)
            if backend == "both":
                sync_shared_models_between_engines("both")


# ==============================================================================
# OpenCode v2 Config Sync (Supports Ollama, llama.cpp, or Both)
# ==============================================================================

def sync_opencode_v2_config(
    backend: str,
    ctx_limit: int = 32768,
    local_only: bool = False,
    default_provider: Optional[str] = None,
    fallback_model: str = "qwen2.5-coder:3b",
) -> Tuple[str, str]:
    cfg_dir = OPENCODE_CONFIG_DIR
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = cfg_dir / "opencode.json"

    existing: Dict = {}
    if cfg_path.exists():
        try:
            existing = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    cfg = dict(existing)
    cfg["$schema"] = "https://opencode.ai/config.json"

    providers = cfg.get("providers", {})
    if not isinstance(providers, dict):
        providers = {}

    enabled_list: List[str] = []
    ol_models: List[str] = []
    lc_models: List[str] = []

    if backend in ("ollama", "both"):
        ol_models = get_installed_ollama_models()
        providers["ollama"] = {
            "settings": {"baseURL": f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/v1"}
        }
        enabled_list.append("ollama")
    else:
        providers.pop("ollama", None)

    if backend in ("llamacpp", "both"):
        lc_models = get_installed_llamacpp_models()
        out_limit = min(32768, max(4096, ctx_limit // 2))
        if lc_models or backend == "llamacpp":
            models_map = {
                mid: {"name": f"{mid} (llama.cpp)", "limit": {"context": ctx_limit, "output": out_limit}}
                for mid in lc_models
            } or {"default": {"name": "Local llama-server", "limit": {"context": ctx_limit, "output": out_limit}}}

            providers["llama.cpp"] = {
                "package": "@opencode/ai/providers/openai-compatible",
                "name": "llama-server (local)",
                "settings": {
                    "baseURL": f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1",
                    "apiKey": "no-key",
                },
                "models": models_map,
            }
            enabled_list.append("llama.cpp")
        else:
            providers.pop("llama.cpp", None)
    else:
        providers.pop("llama.cpp", None)

    # Determine active default provider & valid model ID
    if backend == "llamacpp":
        chosen_provider = "llama.cpp"
    elif backend == "ollama":
        chosen_provider = "ollama"
    else:
        if default_provider in ("ollama", "llama.cpp"):
            chosen_provider = default_provider
        else:
            chosen_provider = "ollama" if ol_models else ("llama.cpp" if lc_models else "ollama")
        if chosen_provider == "ollama" and not ol_models and lc_models:
            chosen_provider = "llama.cpp"
        elif chosen_provider == "llama.cpp" and not lc_models and ol_models:
            chosen_provider = "ollama"

    prev_model = existing.get("model") if isinstance(existing.get("model"), dict) else {}
    prev_pid = prev_model.get("providerID")
    prev_mid = prev_model.get("model")

    if chosen_provider == "llama.cpp":
        if prev_pid == "llama.cpp" and prev_mid in lc_models:
            chosen_model = prev_mid
        else:
            chosen_model = lc_models[0] if lc_models else "default"
    else:
        if prev_pid == "ollama" and prev_mid in ol_models:
            chosen_model = prev_mid
        else:
            chosen_model = ol_models[0] if ol_models else fallback_model

    cfg["providers"] = providers
    cfg["model"] = {"providerID": chosen_provider, "model": chosen_model}

    if local_only:
        cfg["enabled_providers"] = enabled_list
        cfg["share"] = "disabled"
    else:
        cfg.pop("enabled_providers", None)

    rendered_cfg = json.dumps(cfg, indent=2) + "\n"
    _backup_file_with_rotation(cfg_path, new_content=rendered_cfg, keep=5)
    _atomic_write_text(cfg_path, rendered_cfg)
    print(f"  Updated OpenCode v2 config: {cfg_path}")
    print(f"    Active providers : {', '.join(enabled_list)}")
    print(f"    Default model    : {chosen_provider}/{chosen_model}")
    if chosen_provider == "llama.cpp" and not llama_server_up():
        print(f"  [WARNING] llama-server is NOT responding on http://{LLAMA_HOST}:{LLAMA_PORT}/v1 — OpenCode will get ECONNREFUSED until started (run Option 8).")
    elif chosen_provider == "ollama" and not ollama_api_up():
        print(f"  [WARNING] Ollama is NOT responding on http://{OLLAMA_HOST}:{OLLAMA_PORT}/v1 — OpenCode will get ECONNREFUSED until started (run Option 8).")
    oc_bin = shutil.which("opencode")
    if not oc_bin:
        for cand in (Path.home() / ".opencode" / "bin" / "opencode", Path.home() / ".npm-global" / "bin" / "opencode", Path.home() / ".local" / "bin" / "opencode"):
            if cand.exists():
                oc_bin = str(cand)
                break
    if oc_bin:
        run_cmd([oc_bin, "reload"], check=False)
    return chosen_provider, chosen_model


def _resolve_active_provider_and_model(
    backend: str,
    default_provider: Optional[str],
    ol_models: List[str],
    lc_models: List[str],
    fallback_model: str,
) -> Tuple[str, str]:
    """Determines the active (provider, model_id) consistently across all harnesses."""
    if backend == "llamacpp":
        chosen_provider = "llama.cpp"
    elif backend == "ollama":
        chosen_provider = "ollama"
    else:
        if default_provider in ("ollama", "llama.cpp"):
            chosen_provider = default_provider
        else:
            chosen_provider = "ollama" if ol_models else ("llama.cpp" if lc_models else "ollama")
        if chosen_provider == "ollama" and not ol_models and lc_models:
            chosen_provider = "llama.cpp"
        elif chosen_provider == "llama.cpp" and not lc_models and ol_models:
            chosen_provider = "ollama"

    if chosen_provider == "llama.cpp":
        chosen_model = lc_models[0] if lc_models else "default"
    else:
        chosen_model = ol_models[0] if ol_models else fallback_model
    return chosen_provider, chosen_model


def sync_oppi_config(
    backend: str,
    ctx_limit: int = 32768,
    default_provider: Optional[str] = None,
    fallback_model: str = "qwen2.5-coder:3b",
) -> Tuple[str, str]:
    """Syncs ~/.pi/agent/models.json and ~/.pi/agent/settings.json for Oppi (Pi + Hugging Face Oppi)."""
    PI_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    models_path = PI_CONFIG_DIR / "models.json"
    settings_path = PI_CONFIG_DIR / "settings.json"

    existing_models: Dict = {}
    if models_path.exists():
        try:
            loaded = json.loads(models_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing_models = loaded
        except Exception:
            existing_models = {}

    cfg = dict(existing_models)
    cfg["$schema"] = "https://pi.dev/schemas/models.schema.json"
    providers = cfg.get("providers")
    if not isinstance(providers, dict):
        providers = {}

    out_limit = min(32768, max(4096, ctx_limit // 2))
    ol_models = get_installed_ollama_models() if backend in ("ollama", "both") else []
    lc_models = get_installed_llamacpp_models() if backend in ("llamacpp", "both") else []
    enabled_list: List[str] = []

    if backend in ("ollama", "both"):
        ol_entries = [
            {
                "id": mid,
                "name": f"{mid} (Ollama)",
                "contextWindow": ctx_limit,
                "maxTokens": out_limit,
            }
            for mid in (ol_models or [fallback_model])
        ]
        providers["ollama"] = {
            "baseUrl": f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/v1",
            "api": "openai-completions",
            "apiKey": "ollama",
            "models": ol_entries,
        }
        enabled_list.append("ollama")
    else:
        providers.pop("ollama", None)

    if backend in ("llamacpp", "both") and (lc_models or backend == "llamacpp"):
        lc_entries = [
            {
                "id": mid,
                "name": f"{mid} (llama.cpp)",
                "contextWindow": ctx_limit,
                "maxTokens": out_limit,
            }
            for mid in (lc_models or ["default"])
        ]
        providers["llama-cpp"] = {
            "baseUrl": f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1",
            "api": "openai-completions",
            "apiKey": "none",
            "models": lc_entries,
        }
        enabled_list.append("llama-cpp")
    else:
        providers.pop("llama-cpp", None)

    cfg["providers"] = providers
    rendered_models = json.dumps(cfg, indent=2) + "\n"
    _backup_file_with_rotation(models_path, new_content=rendered_models, keep=5)
    _atomic_write_text(models_path, rendered_models)

    chosen_provider, chosen_model = _resolve_active_provider_and_model(
        backend, default_provider, ol_models, lc_models, fallback_model
    )
    pi_provider = "llama-cpp" if chosen_provider == "llama.cpp" else "ollama"

    settings: Dict = {}
    if settings_path.exists():
        try:
            loaded_s = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded_s, dict):
                settings = loaded_s
        except Exception:
            settings = {}
    pkgs = settings.get("packages")
    if not isinstance(pkgs, list):
        pkgs = []
    if not any(
        (isinstance(x, str) and "huggingface/oppi" in x.lower())
        or (isinstance(x, dict) and "huggingface/oppi" in str(x.get("source", "")).lower())
        for x in pkgs
    ):
        pkgs.append({"source": OPPI_PACKAGE_SOURCE})
    settings["packages"] = pkgs
    settings["defaultProvider"] = pi_provider
    settings["defaultModel"] = chosen_model
    rendered_settings = json.dumps(settings, indent=2) + "\n"
    _backup_file_with_rotation(settings_path, new_content=rendered_settings, keep=5)
    _atomic_write_text(settings_path, rendered_settings)

    print(f"  Updated Oppi (Pi) config : {models_path}")
    print(f"    Active providers       : {', '.join(enabled_list)}")
    print(f"    Default model          : {pi_provider}/{chosen_model} (plugin: {OPPI_PACKAGE_SOURCE})")
    return chosen_provider, chosen_model


def _yaml_quote(val: str) -> str:
    escaped = str(val).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _merge_dsh_cordis_patch_yaml(existing_text: str, managed_provider_lines: List[str]) -> str:
    """
    Merges managed `ollama-local` and `llama-cpp` blocks into an existing ~/.dsh/cordis.patch.yml
    while preserving all user-defined providers (e.g., `nvidia:`, `openai:`, `anthropic:`) and any
    other Cordis plugin patches verbatim (stdlib-only, no PyYAML needed).
    """
    managed_keys = ("ollama-local", "llama-cpp")

    def _indent_of(line: str) -> int:
        return len(line) - len(line.lstrip(" "))

    def _build_fresh_block(base_indent: int = 0) -> List[str]:
        pad = " " * base_indent
        out = [
            f"{pad}- id: llm-pi-ai",
            f"{pad}  config:",
            f"{pad}    providers:",
        ]
        for ml in managed_provider_lines:
            out.append(f"{pad}      {ml}")
        return out

    if not existing_text or not existing_text.strip():
        header = [
            "# Managed by Local AI Coding Stack Manager (ai_stack_manager.py)",
            "# Local Ollama and/or llama.cpp providers for DeepSeek Harness (dsh)",
        ]
        return "\n".join(header + _build_fresh_block(0)) + "\n"

    raw_lines = existing_text.splitlines()
    item_start = None
    item_indent = 0
    for idx, ln in enumerate(raw_lines):
        if re.match(r'^\s*-\s+id:\s*["\']?llm-pi-ai["\']?\s*(?:#.*)?$', ln):
            item_start = idx
            item_indent = _indent_of(ln)
            break

    if item_start is None:
        merged = raw_lines[:]
        while merged and not merged[-1].strip():
            merged.pop()
        if merged:
            merged.append("")
        merged.extend(_build_fresh_block(0))
        return "\n".join(merged) + "\n"

    # Find end of the `- id: llm-pi-ai` list entry
    item_end = len(raw_lines)
    for idx in range(item_start + 1, len(raw_lines)):
        s = raw_lines[idx].strip()
        if not s or s.startswith("#"):
            continue
        ind = _indent_of(raw_lines[idx])
        if ind < item_indent or (ind == item_indent and s.startswith("-")):
            item_end = idx
            break

    # Locate `providers:` inside this `llm-pi-ai` block
    prov_idx = None
    prov_indent = 0
    for idx in range(item_start + 1, item_end):
        if re.match(r'^\s*providers:\s*(?:#.*)?$', raw_lines[idx]):
            prov_idx = idx
            prov_indent = _indent_of(raw_lines[idx])
            break

    if prov_idx is None:
        # `llm-pi-ai` block exists without a `providers:` section; append `config.providers` inside it
        cfg_idx = None
        cfg_indent = item_indent + 2
        for idx in range(item_start + 1, item_end):
            if re.match(r'^\s*config:\s*(?:#.*)?$', raw_lines[idx]):
                cfg_idx = idx
                cfg_indent = _indent_of(raw_lines[idx])
                break
        if cfg_idx is not None:
            ins_lines = [f"{' ' * (cfg_indent + 2)}providers:"] + [
                f"{' ' * (cfg_indent + 4)}{ml}" for ml in managed_provider_lines
            ]
            merged = raw_lines[: cfg_idx + 1] + ins_lines + raw_lines[cfg_idx + 1 :]
        else:
            ins_lines = [
                f"{' ' * (item_indent + 2)}config:",
                f"{' ' * (item_indent + 4)}providers:",
            ] + [f"{' ' * (item_indent + 6)}{ml}" for ml in managed_provider_lines]
            merged = raw_lines[:item_end] + ins_lines + raw_lines[item_end:]
        return "\n".join(merged) + "\n"

    # Determine end of `providers:` mapping
    prov_end = item_end
    for idx in range(prov_idx + 1, item_end):
        s = raw_lines[idx].strip()
        if not s or s.startswith("#"):
            continue
        if _indent_of(raw_lines[idx]) <= prov_indent:
            prov_end = idx
            break

    # Detect indentation of direct children under `providers:`
    child_indent = prov_indent + 2
    for idx in range(prov_idx + 1, prov_end):
        s = raw_lines[idx].strip()
        if not s or s.startswith("#"):
            continue
        child_indent = _indent_of(raw_lines[idx])
        break

    # Keep all non-managed provider blocks verbatim, dropping only stale `ollama-local` / `llama-cpp`
    preserved_lines: List[str] = []
    skipping_managed = False
    for idx in range(prov_idx + 1, prov_end):
        ln = raw_lines[idx]
        s = ln.strip()
        if not s or s.startswith("#"):
            if not skipping_managed:
                preserved_lines.append(ln)
            continue
        ind = _indent_of(ln)
        if ind == child_indent:
            m_key = re.match(r'^\s*["\']?([A-Za-z0-9._-]+)["\']?\s*:', ln)
            if m_key and m_key.group(1) in managed_keys:
                skipping_managed = True
                continue
            skipping_managed = False
        if not skipping_managed:
            preserved_lines.append(ln)

    indented_managed = [f"{' ' * child_indent}{ml}" for ml in managed_provider_lines]
    merged = raw_lines[: prov_idx + 1] + indented_managed + preserved_lines + raw_lines[prov_end:]
    return "\n".join(merged) + "\n"


def sync_deepseek_harness_config(
    sys_info: Dict[str, str],
    backend: str,
    ctx_limit: int = 32768,
    default_provider: Optional[str] = None,
    fallback_model: str = "qwen2.5-coder:3b",
) -> Tuple[str, str]:
    """Syncs ~/.dsh/cordis.patch.yml (merging local providers without overwriting custom providers like NVIDIA NIM)."""
    DSH_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _configure_dsh_local_env(sys_info)
    patch_path = DSH_CONFIG_DIR / "cordis.patch.yml"

    out_limit = min(32768, max(4096, ctx_limit // 2))
    ol_models = get_installed_ollama_models() if backend in ("ollama", "both") else []
    lc_models = get_installed_llamacpp_models() if backend in ("llamacpp", "both") else []

    managed_lines: List[str] = []
    enabled_list: List[str] = []

    if backend in ("ollama", "both"):
        enabled_list.append("ollama-local")
        managed_lines += [
            "ollama-local:",
            "  api: openai-completions",
            f"  baseURL: {_yaml_quote(f'http://{OLLAMA_HOST}:{OLLAMA_PORT}/v1')}",
            "  apiKeyEnv: OLLAMA_API_KEY",
            "  models:",
        ]
        for mid in (ol_models or [fallback_model]):
            managed_lines += [
                f"    - id: {_yaml_quote(mid)}",
                f"      contextWindow: {ctx_limit}",
                f"      maxTokens: {out_limit}",
            ]

    if backend in ("llamacpp", "both") and (lc_models or backend == "llamacpp"):
        enabled_list.append("llama-cpp")
        managed_lines += [
            "llama-cpp:",
            "  api: openai-completions",
            f"  baseURL: {_yaml_quote(f'http://{LLAMA_HOST}:{LLAMA_PORT}/v1')}",
            "  apiKeyEnv: LLAMACPP_API_KEY",
            "  models:",
        ]
        for mid in (lc_models or ["default"]):
            managed_lines += [
                f"    - id: {_yaml_quote(mid)}",
                f"      contextWindow: {ctx_limit}",
                f"      maxTokens: {out_limit}",
            ]

    existing_text = patch_path.read_text(encoding="utf-8", errors="ignore") if patch_path.exists() else ""
    rendered_patch = _merge_dsh_cordis_patch_yaml(existing_text, managed_lines)
    _backup_file_with_rotation(patch_path, new_content=rendered_patch, keep=5)
    _atomic_write_text(patch_path, rendered_patch)

    chosen_provider, chosen_model = _resolve_active_provider_and_model(
        backend, default_provider, ol_models, lc_models, fallback_model
    )
    print(f"  Updated DeepSeek Harness : {patch_path} (preserved custom providers)")
    print(f"    Local providers synced : {', '.join(enabled_list)}")
    print(f"    Recommended model      : {chosen_provider}/{chosen_model}")
    return chosen_provider, chosen_model


def sync_all_harness_configs(
    sys_info: Dict[str, str],
    state: Dict,
    backend: str,
    ctx_limit: int = 32768,
    local_only: bool = False,
    default_provider: Optional[str] = None,
    fallback_model: str = "qwen2.5-coder:3b",
) -> Tuple[str, str]:
    """Syncs local Ollama / llama.cpp provider configs for every selected or installed coding harness."""
    installs = detect_component_installs(sys_info)
    target_harnesses = list(normalize_harnesses(state.get("harnesses", ["opencode"])))
    if (installs["opencode_cli"] or installs["opencode_desktop"]) and "opencode" not in target_harnesses:
        target_harnesses.append("opencode")
    if (installs["oppi"] or installs["oppi_desktop"]) and "oppi" not in target_harnesses:
        target_harnesses.append("oppi")
    if (installs["deepseek_harness"] or installs["deepseek_desktop"]) and "deepseek_harness" not in target_harnesses:
        target_harnesses.append("deepseek_harness")

    chosen_provider: Optional[str] = None
    chosen_model: Optional[str] = None

    if "opencode" in target_harnesses:
        chosen_provider, chosen_model = sync_opencode_v2_config(
            backend=backend,
            ctx_limit=ctx_limit,
            local_only=local_only,
            default_provider=default_provider,
            fallback_model=fallback_model,
        )
    if "oppi" in target_harnesses:
        p_oppi, m_oppi = sync_oppi_config(
            backend=backend,
            ctx_limit=ctx_limit,
            default_provider=default_provider,
            fallback_model=fallback_model,
        )
        if chosen_provider is None:
            chosen_provider, chosen_model = p_oppi, m_oppi
    if "deepseek_harness" in target_harnesses:
        p_dsh, m_dsh = sync_deepseek_harness_config(
            sys_info=sys_info,
            backend=backend,
            ctx_limit=ctx_limit,
            default_provider=default_provider,
            fallback_model=fallback_model,
        )
        if chosen_provider is None:
            chosen_provider, chosen_model = p_dsh, m_dsh

    if chosen_provider is None or chosen_model is None:
        ol_models = get_installed_ollama_models() if backend in ("ollama", "both") else []
        lc_models = get_installed_llamacpp_models() if backend in ("llamacpp", "both") else []
        chosen_provider, chosen_model = _resolve_active_provider_and_model(
            backend, default_provider, ol_models, lc_models, fallback_model
        )
    return chosen_provider, chosen_model


# ==============================================================================
# Linux AMD GPU 104 GiB ttm.pages_limit Unlocker & 4 GiB TTM Pool Cap / Drain
# ==============================================================================

def get_current_ttm_pages() -> Optional[int]:
    p = Path("/sys/module/ttm/parameters/pages_limit")
    if p.exists():
        try:
            return int(p.read_text().strip())
        except Exception:
            pass
    return None


def get_current_ttm_pool_pages() -> Optional[int]:
    p = Path("/sys/module/ttm/parameters/page_pool_size")
    if p.exists():
        try:
            return int(p.read_text().strip())
        except Exception:
            pass
    return None


def _pages_to_gib(pages: Optional[int]) -> str:
    if pages is None:
        return "unknown"
    return f"{(pages * 4096) / (1024 ** 3):.1f} GiB"


def _strip_comments(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def _inspect_ttm_persistent_configs(
    target_pages: int,
    target_pool_pages: int,
    target_mib: int,
) -> Tuple[bool, bool, List[str]]:
    """
    Inspects /etc/modprobe.d/ttm-amdgpu.conf and bootloader configs.
    Returns (needs_update, has_oversized_pool_config, findings).
    """
    needs_update = False
    has_oversized_pool = False
    findings: List[str] = []

    modprobe_cfg = Path("/etc/modprobe.d/ttm-amdgpu.conf")
    if not modprobe_cfg.exists():
        needs_update = True
        findings.append(f"{modprobe_cfg} does not exist yet")
    else:
        try:
            txt = _strip_comments(modprobe_cfg.read_text(errors="ignore"))
            m_lim = re.search(r'\bpages_limit=(\d+)', txt)
            m_pool = re.search(r'\bpage_pool_size=(\d+)', txt)
            m_gtt = re.search(r'\bgttsize=(\d+)', txt)
            if not m_lim or int(m_lim.group(1)) < target_pages:
                needs_update = True
                findings.append(f"{modprobe_cfg} pages_limit is below {target_pages}")
            if not m_pool or int(m_pool.group(1)) > target_pool_pages:
                needs_update = True
                if m_pool and int(m_pool.group(1)) > target_pool_pages:
                    has_oversized_pool = True
                    findings.append(
                        f"{modprobe_cfg} has oversized page_pool_size={m_pool.group(1)} "
                        f"({_pages_to_gib(int(m_pool.group(1)))}; should be {target_pool_pages} / {_pages_to_gib(target_pool_pages)})"
                    )
                else:
                    findings.append(f"{modprobe_cfg} is missing page_pool_size={target_pool_pages}")
            if not m_gtt or int(m_gtt.group(1)) < target_mib:
                needs_update = True
                findings.append(f"{modprobe_cfg} gttsize is below {target_mib}")
        except Exception:
            pass

    for cfg in (Path("/etc/sdboot-manage.conf"), Path("/etc/default/limine"), Path("/etc/default/grub")):
        if not cfg.exists():
            continue
        try:
            txt = _strip_comments(cfg.read_text(errors="ignore"))
            for m in re.finditer(r'\bttm\.page_pool_size=(\d+)', txt):
                val = int(m.group(1))
                if val > target_pool_pages:
                    needs_update = True
                    has_oversized_pool = True
                    findings.append(
                        f"{cfg} has oversized ttm.page_pool_size={val} "
                        f"({_pages_to_gib(val)}; should be {target_pool_pages} / {_pages_to_gib(target_pool_pages)})"
                    )
            for m in re.finditer(r'\bttm\.pages_limit=(\d+)', txt):
                val = int(m.group(1))
                if val < target_pages:
                    needs_update = True
                    findings.append(f"{cfg} has ttm.pages_limit={val} (below {target_pages})")
        except Exception:
            pass

    return needs_update, has_oversized_pool, findings


def _update_bootloader_kparams(raw_txt: str, key_pattern: str, append_line: str, kparams: str) -> str:
    """Safely strips existing TTM/amdgpu kernel params without consuming closing quotes, then injects updated params."""
    cleaned = re.sub(
        r'[ \t]*(?:ttm\.pages_limit|ttm\.page_pool_size|amdgpu\.gttsize)=[^\s"\']+',
        '',
        raw_txt,
    )
    pattern = re.compile(rf'^({key_pattern}")([^"]*)(")', re.M)
    if pattern.search(cleaned):
        def _repl(match: re.Match) -> str:
            prefix, inner, suffix = match.group(1), match.group(2), match.group(3)
            leading_space = " " if (inner.startswith(" ") or prefix.endswith('+="')) else ""
            inner_clean = re.sub(r'[ \t]{2,}', ' ', inner).strip()
            if inner_clean:
                return f"{prefix}{leading_space}{inner_clean} {kparams}{suffix}"
            return f"{prefix}{leading_space}{kparams}{suffix}"
        return pattern.sub(_repl, cleaned, count=1)
    sep = "" if cleaned.endswith("\n") or not cleaned else "\n"
    return f"{cleaned}{sep}{append_line}\n"


def _strip_bootloader_ttm_kparams(raw_txt: str) -> Tuple[str, bool]:
    """Removes ttm.pages_limit / ttm.page_pool_size / amdgpu.gttsize params cleanly from a bootloader config."""
    param_re = re.compile(r'[ \t]*(?:ttm\.pages_limit|ttm\.page_pool_size|amdgpu\.gttsize)=[^\s"\']+')
    if not param_re.search(raw_txt):
        return raw_txt, False

    def _clean_quoted_val(m: re.Match) -> str:
        prefix, inner = m.group(1), m.group(2)
        stripped = re.sub(r'[ \t]{2,}', ' ', inner).strip()
        if not stripped:
            return f'{prefix}""'
        lead = " " if prefix.endswith("+=") else ""
        return f'{prefix}"{lead}{stripped}"'

    out_lines: List[str] = []
    for line in raw_txt.splitlines():
        if not param_re.search(line):
            out_lines.append(line)
            continue
        cleaned_line = param_re.sub('', line)
        # Collapse extra internal spaces inside quotes without eating the closing quote
        cleaned_line = re.sub(
            r'((?:LINUX_OPTIONS|GRUB_CMDLINE_LINUX_DEFAULT|KERNEL_CMDLINE\[default\]\+?)=)"([^"]*)"',
            _clean_quoted_val,
            cleaned_line,
        )
        # If an appended KERNEL_CMDLINE[default]+="" line is now completely empty, drop it cleanly
        if re.match(r'^\s*KERNEL_CMDLINE\[default\]\+=\s*""\s*$', cleaned_line):
            continue
        out_lines.append(cleaned_line)

    result = "\n".join(out_lines) + ("\n" if raw_txt.endswith("\n") else "")
    return result, (result != raw_txt)


def _has_linux_amd_ttm_tweaks() -> bool:
    """Returns True if /etc/modprobe.d/ttm-amdgpu.conf or bootloader TTM/amdgpu params exist."""
    if platform.system().lower() != "linux":
        return False
    if Path("/etc/modprobe.d/ttm-amdgpu.conf").exists():
        return True
    param_re = re.compile(r'\b(?:ttm\.pages_limit|ttm\.page_pool_size|amdgpu\.gttsize)=')
    for cfg in (Path("/etc/sdboot-manage.conf"), Path("/etc/default/limine"), Path("/etc/default/grub")):
        if cfg.exists():
            try:
                if param_re.search(_strip_comments(cfg.read_text(errors="ignore"))):
                    return True
            except Exception:
                pass
    return False


def revert_linux_amd_ttm_config() -> None:
    """Removes /etc/modprobe.d/ttm-amdgpu.conf, strips TTM/amdgpu params from bootloaders, and rebuilds initramfs."""
    if platform.system().lower() != "linux":
        return
    print("\n==> Reverting Linux AMD GPU TTM memory tweaks...")
    modprobe_cfg = Path("/etc/modprobe.d/ttm-amdgpu.conf")
    if modprobe_cfg.exists():
        run_cmd(["sudo", "rm", "-f", str(modprobe_cfg)], check=False)

    ts = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    updated_any = False

    sdboot_cfg = Path("/etc/sdboot-manage.conf")
    if sdboot_cfg.exists():
        new_txt, changed = _strip_bootloader_ttm_kparams(sdboot_cfg.read_text(errors="ignore"))
        if changed:
            _write_root_file_with_backup(sdboot_cfg, new_txt, ts)
            if shutil.which("sdboot-manage"):
                run_cmd(["sudo", "sdboot-manage", "gen"], check=False)
            updated_any = True

    limine_cfg = Path("/etc/default/limine")
    if limine_cfg.exists():
        new_txt, changed = _strip_bootloader_ttm_kparams(limine_cfg.read_text(errors="ignore"))
        if changed:
            _write_root_file_with_backup(limine_cfg, new_txt, ts)
            if shutil.which("limine-update"):
                run_cmd(["sudo", "limine-update"], check=False)
            updated_any = True

    grub_cfg = Path("/etc/default/grub")
    if grub_cfg.exists():
        new_txt, changed = _strip_bootloader_ttm_kparams(grub_cfg.read_text(errors="ignore"))
        if changed:
            _write_root_file_with_backup(grub_cfg, new_txt, ts)
            if shutil.which("update-grub"):
                run_cmd(["sudo", "update-grub"], check=False)
            elif shutil.which("grub-mkconfig"):
                grub_out = "/boot/grub2/grub.cfg" if (not Path("/boot/grub/grub.cfg").exists() and Path("/boot/grub2/grub.cfg").exists()) else "/boot/grub/grub.cfg"
                run_cmd(["sudo", "grub-mkconfig", "-o", grub_out], check=False)
            updated_any = True

    if updated_any or not modprobe_cfg.exists():
        if shutil.which("mkinitcpio"):
            run_cmd(["sudo", "mkinitcpio", "-P"], check=False)
        elif shutil.which("update-initramfs"):
            run_cmd(["sudo", "update-initramfs", "-u"], check=False)
        elif shutil.which("dracut"):
            run_cmd(["sudo", "dracut", "--regenerate-all", "--force"], check=False)

    print("  AMD TTM tweaks reverted (reboot to restore kernel default TTM limits).")


def _write_root_file_with_backup(dest: Path, content: str, ts: str) -> None:
    if dest.exists():
        run_cmd(["sudo", "cp", str(dest), f"{dest}.bak.{ts}"])
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".tmp", encoding="utf-8") as tf:
        tf.write(content)
        tmp_path = tf.name
    try:
        run_cmd(["sudo", "cp", tmp_path, str(dest)])
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def show_linux_amd_ttm_diagnostics() -> None:
    print("\n==> Current RAM & AMD TTM Page Pool Diagnostics")
    run_cmd(["free", "-h"], check=False)
    diag_script = (
        'if [ -r /sys/kernel/debug/ttm/page_pool ]; then '
        '  echo "--- /sys/kernel/debug/ttm/page_pool ---"; '
        '  cat /sys/kernel/debug/ttm/page_pool; '
        'else '
        '  echo "  Note: /sys/kernel/debug/ttm/page_pool is not readable (debugfs not mounted)."; '
        '  grep -E "MemAvailable|Cached|Slab|Shmem|GPU" /proc/meminfo || true; '
        'fi'
    )
    print("  $ sudo cat /sys/kernel/debug/ttm/page_pool")
    subprocess.run(["sudo", "bash", "-c", diag_script])


def cap_and_drain_linux_amd_ttm_pool(target_pool_pages: int = TTM_POOL_TARGET_PAGES) -> bool:
    """Caps live ttm.page_pool_size (default 4 GiB) and drains parked GPU pages back to MemFree without reboot."""
    if platform.system().lower() != "linux":
        return False

    print(f"\n==> Capping live TTM page_pool_size to {_pages_to_gib(target_pool_pages)} ({target_pool_pages} pages) & draining pool...")
    print("  RAM before drain:")
    run_cmd(["free", "-h"], check=False)

    drain_script = f"""
if [ -e /sys/module/ttm/parameters/page_pool_size ]; then
  if printf '%s\\n' {target_pool_pages} > /sys/module/ttm/parameters/page_pool_size 2>/dev/null; then
    echo "  Live /sys/module/ttm/parameters/page_pool_size set to {target_pool_pages}."
  else
    echo "  Warning: Could not write /sys/module/ttm/parameters/page_pool_size (persistent fix will apply on reboot)."
  fi
fi

if [ -r /sys/kernel/debug/ttm/page_pool ]; then
  echo "  TTM pool before shrink:"
  tail -n 3 /sys/kernel/debug/ttm/page_pool || true
fi

if [ -r /sys/kernel/debug/ttm/page_pool_shrink ]; then
  steps=0
  for i in $(seq 1 5000); do
    out=$(cat /sys/kernel/debug/ttm/page_pool_shrink 2>/dev/null | tr -d '[:space:]' || true)
    steps=$((steps + 1))
    [ -z "$out" ] && break
    [ "${{out%%/*}}" = "0" ] || [ "${{out#*/}}" = "0" ] && break
  done
  echo "  TTM shrinker finished in $steps step(s)."
  if [ -r /sys/kernel/debug/ttm/page_pool ]; then
    echo "  TTM pool after shrink:"
    tail -n 3 /sys/kernel/debug/ttm/page_pool || true
  fi
else
  echo "  Note: /sys/kernel/debug/ttm/page_pool_shrink is not readable (debugfs may not be mounted)."
  echo "  Fallback check (/proc/meminfo):"
  grep -E 'MemAvailable|Cached|Slab|Shmem|GPU' /proc/meminfo || true
fi
"""
    print(f"  $ echo {target_pool_pages} | sudo tee /sys/module/ttm/parameters/page_pool_size && drain /sys/kernel/debug/ttm/page_pool_shrink")
    res = subprocess.run(["sudo", "bash", "-c", drain_script])
    print("  RAM after drain:")
    run_cmd(["free", "-h"], check=False)
    return res.returncode == 0


def configure_linux_amd_ttm_104gb(ram_gb: float, from_setup: bool = False) -> None:
    if platform.system().lower() != "linux":
        print("  ttm.pages_limit applies only to Linux AMD GPUs.")
        return

    target_gib = get_amd_ttm_target_gib(ram_gb)
    target_mib = target_gib * 1024
    target_pages = target_gib * 1024 * 256
    target_pool_pages = min(TTM_POOL_TARGET_PAGES, target_pages)

    current_pages = get_current_ttm_pages()
    current_pool_pages = get_current_ttm_pool_pages()
    persistent_needs_update, has_oversized_pool_cfg, findings = _inspect_ttm_persistent_configs(
        target_pages, target_pool_pages, target_mib
    )

    limit_ok = (current_pages is not None and current_pages >= target_pages)
    pool_oversized_live = (current_pool_pages is not None and current_pool_pages > target_pool_pages)

    print(f"\n==> Linux AMD Unified Memory (ttm.pages_limit & page_pool_size)")
    print(
        f"    pages_limit    : {_pages_to_gib(current_pages)}"
        f"{f' ({current_pages} pages)' if current_pages is not None else ''}"
        f" -> Target: {target_gib} GiB ({target_pages} pages)"
    )
    print(
        f"    page_pool_size : {_pages_to_gib(current_pool_pages)}"
        f"{f' ({current_pool_pages} pages)' if current_pool_pages is not None else ''}"
        f" -> Target: {_pages_to_gib(target_pool_pages)} ({target_pool_pages} pages)"
    )

    if pool_oversized_live or has_oversized_pool_cfg:
        print("\n  [ISSUE DETECTED] TTM page_pool_size is set too high!")
        print(f"    ttm.pages_limit controls max GPU allocation (keep at {target_gib} GiB), while")
        print("    ttm.page_pool_size only caches ALREADY-FREED GPU pages hidden from MemAvailable.")
        print("    Keeping page_pool_size at 4 GiB (1048576 pages) prevents freed models from leaving RAM stuck.")

    if findings:
        print("  Persistent config findings:")
        for item in findings:
            print(f"    - {item}")

    if pool_oversized_live:
        if prompt_yes_no("\n  Cap live TTM page_pool_size to 4 GiB and drain parked RAM right now (no reboot needed)?", default=True):
            cap_and_drain_linux_amd_ttm_pool(target_pool_pages)
            current_pool_pages = get_current_ttm_pool_pages()
            pool_oversized_live = (current_pool_pages is not None and current_pool_pages > target_pool_pages)

    if limit_ok and not pool_oversized_live and not persistent_needs_update:
        print("    Already configured cleanly (limit unlocked, TTM pool capped at <= 4 GiB)!")
        if from_setup:
            return
        print("\n  Maintenance actions:")
        print("    1) Inspect RAM & TTM page pool usage (free -h + debugfs page_pool)")
        print("    2) Drain TTM page pool now (reclaim any cached GPU pages without reboot)")
        print("    3) Re-apply persistent modprobe + bootloader + initramfs config")
        print("    4) Revert / remove AMD TTM tweaks (restore kernel defaults)")
        print("    0) Back")
        m_ch = input("  Choose [0-4] (default 0): ").strip() or "0"
        if m_ch == "1":
            show_linux_amd_ttm_diagnostics()
            return
        elif m_ch == "2":
            cap_and_drain_linux_amd_ttm_pool(target_pool_pages)
            return
        elif m_ch == "4":
            if prompt_yes_no("  Revert AMD TTM modprobe & bootloader tweaks back to kernel defaults?", default=False):
                revert_linux_amd_ttm_config()
            return
        elif m_ch != "3":
            return

    print(f"\n==> Writing permanent fix to /etc/modprobe.d/ttm-amdgpu.conf...")
    modprobe_content = (
        f"options ttm pages_limit={target_pages} page_pool_size={target_pool_pages}\n"
        f"options amdgpu gttsize={target_mib}\n"
    )
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".conf", encoding="utf-8") as tf:
        tf.write(modprobe_content)
        tmp_conf = tf.name
    try:
        run_cmd(["sudo", "mkdir", "-p", "/etc/modprobe.d"])
        run_cmd(["sudo", "cp", tmp_conf, "/etc/modprobe.d/ttm-amdgpu.conf"])
    finally:
        Path(tmp_conf).unlink(missing_ok=True)

    kparams = f"ttm.pages_limit={target_pages} ttm.page_pool_size={target_pool_pages} amdgpu.gttsize={target_mib}"
    if prompt_yes_no("  Also update bootloader cmdline + rebuild initramfs (permanent across reboots)?", default=True):
        ts = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        sdboot_cfg = Path("/etc/sdboot-manage.conf")
        limine_cfg = Path("/etc/default/limine")
        grub_cfg = Path("/etc/default/grub")
        updated_any_bootloader = False

        if sdboot_cfg.exists() and shutil.which("sdboot-manage"):
            new_txt = _update_bootloader_kparams(
                sdboot_cfg.read_text(errors="ignore"),
                r'LINUX_OPTIONS=',
                f'LINUX_OPTIONS="{kparams}"',
                kparams,
            )
            _write_root_file_with_backup(sdboot_cfg, new_txt, ts)
            run_cmd(["sudo", "sdboot-manage", "gen"])
            updated_any_bootloader = True

        if limine_cfg.exists() and shutil.which("limine-update"):
            new_txt = _update_bootloader_kparams(
                limine_cfg.read_text(errors="ignore"),
                r'KERNEL_CMDLINE\[default\]\+?=',
                f'KERNEL_CMDLINE[default]+=" {kparams}"',
                kparams,
            )
            _write_root_file_with_backup(limine_cfg, new_txt, ts)
            run_cmd(["sudo", "limine-update"])
            updated_any_bootloader = True

        has_grub_tool = bool(shutil.which("update-grub") or shutil.which("grub-mkconfig"))
        has_grub_boot = Path("/boot/grub/grub.cfg").exists() or Path("/boot/grub2/grub.cfg").exists()
        if grub_cfg.exists() and has_grub_tool and (has_grub_boot or not updated_any_bootloader):
            new_txt = _update_bootloader_kparams(
                grub_cfg.read_text(errors="ignore"),
                r'GRUB_CMDLINE_LINUX_DEFAULT=',
                f'GRUB_CMDLINE_LINUX_DEFAULT="{kparams}"',
                kparams,
            )
            _write_root_file_with_backup(grub_cfg, new_txt, ts)
            if shutil.which("update-grub"):
                run_cmd(["sudo", "update-grub"])
            elif shutil.which("grub-mkconfig"):
                grub_out = "/boot/grub2/grub.cfg" if (not Path("/boot/grub/grub.cfg").exists() and Path("/boot/grub2/grub.cfg").exists()) else "/boot/grub/grub.cfg"
                run_cmd(["sudo", "grub-mkconfig", "-o", grub_out])
            updated_any_bootloader = True

        if not updated_any_bootloader:
            print(f"  Note: No supported bootloader config detected automatically.")
            print(f"  Add these kernel parameters manually to your bootloader: {kparams}")

        if shutil.which("mkinitcpio"):
            run_cmd(["sudo", "mkinitcpio", "-P"], check=False)
        elif shutil.which("update-initramfs"):
            run_cmd(["sudo", "update-initramfs", "-u"], check=False)
        elif shutil.which("dracut"):
            run_cmd(["sudo", "dracut", "--regenerate-all", "--force"], check=False)

    if not limit_ok:
        print(f"  Reboot when ready for the new {target_gib} GiB ttm.pages_limit (with 4 GiB pool cap) to take effect.")
    else:
        print("  Permanent config updated (pages_limit kept at target, page_pool_size capped at 4 GiB).")


# ==============================================================================
# Live Catalogs & Curated Packs
# ==============================================================================

def fetch_latest_ollama_models_live(query: str = "", sort_by: str = "last_updated") -> List[Dict]:
    try:
        params = {"sort_by": sort_by, "order": "desc", "limit": "20"}
        if query:
            params["search"] = query
        data = http_get_json("https://ollamadb.dev/api/v1/models?" + urllib.parse.urlencode(params), timeout=12)
        return [
            {
                "name": m.get("model_identifier") or m.get("model_name"),
                "labels": m.get("labels") or [],
                "cap": m.get("capability") or "",
                "desc": (m.get("description") or "").replace("\n", " ")[:85],
            }
            for m in data.get("models", []) if (m.get("model_identifier") or m.get("model_name"))
        ]
    except Exception:
        qs = f"?o=newest&q={urllib.parse.quote(query)}" if query else "?o=newest"
        raw = http_get_text(f"https://ollama.com/search{qs}", timeout=15)
        seen = []
        for m in re.findall(r'href="/library/([a-zA-Z0-9._-]+)"', raw):
            if m not in seen:
                seen.append(m)
        return [{"name": m, "labels": [], "cap": "", "desc": "From ollama.com/search"} for m in seen[:20]]


def fetch_hf_gguf_repos(query: str = "", sort: str = "trendingScore") -> List[Dict]:
    params = {"filter": "gguf", "sort": sort, "direction": "-1", "limit": "20"}
    if query:
        params["search"] = query
    data = http_get_json("https://huggingface.co/api/models?" + urllib.parse.urlencode(params), timeout=15)
    return [{"repo": d["id"], "downloads": d.get("downloads", 0), "modified": (d.get("lastModified") or "")[:10]} for d in data if d.get("id")]


def get_curated_packs(ram_gb: float, backend: str, hw_profile: Optional[Dict] = None) -> List[Tuple[str, List[Dict]]]:
    """Returns curated model packs matched to the system's detected VRAM/unified/RAM tier, with a dynamic [Recommended] tag."""
    hw = hw_profile or {}
    is_unified = bool(hw.get("is_unified", False))
    vram_gb = float(hw.get("vram_gb", 0.0) or 0.0)
    fast_mem = float(hw.get("fast_gpu_mem_gb", 0.0) or 0.0)
    if fast_mem <= 0:
        fast_mem = ram_gb if (is_unified or vram_gb <= 0) else vram_gb
    # Discrete GPUs recommend based on dedicated VRAM (100% GPU speed), while unified/CPU use RAM budget
    rec_mem = ram_gb if (is_unified or hw.get("gpu_vendor") == "cpu" or vram_gb <= 0) else vram_gb
    max_avail = max(ram_gb, vram_gb)

    raw_packs: List[Tuple[int, str, List[Dict]]] = [
        (0, "Ultra-Light / Edge Pack (~4.5 GB) — 4–8 GiB VRAM, 8 GiB RAM, or CPU-only", [
            {"ollama": "qwen2.5-coder:3b", "hf": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF", "quant": "Q4_K_M", "alias": "qwen2.5-coder-3b"},
            {"ollama": "gemma3:4b", "hf": "unsloth/gemma-3-4b-it-GGUF", "quant": "Q4_K_M", "alias": "gemma3-4b"},
        ])
    ]
    if max_avail >= 10:
        raw_packs.append((12, "Starter Local Pack (~10 GB) — 10–16 GiB VRAM or >=16 GiB RAM", [
            {"ollama": "gemma4:12b", "hf": "unsloth/gemma-4-12B-it-GGUF", "quant": "Q4_K_M", "alias": "gemma4-12b"},
            {"ollama": "qwen3.5:9b", "hf": "unsloth/Qwen3.5-9B-GGUF", "quant": "Q4_K_M", "alias": "qwen3.5-9b"},
        ]))
    if max_avail >= 16:
        raw_packs.append((20, "Enthusiast GPU Coding Pack (~16 GB) — 16–24 GiB VRAM or >=24 GiB RAM", [
            {"ollama": "qwen2.5-coder:14b", "hf": "Qwen/Qwen2.5-Coder-14B-Instruct-GGUF", "quant": "Q4_K_M", "alias": "qwen2.5-coder-14b"},
            {"ollama": "gemma4:12b", "hf": "unsloth/gemma-4-12B-it-GGUF", "quant": "Q4_K_M", "alias": "gemma4-12b"},
        ]))
    if max_avail >= 28:
        raw_packs.append((28, "Midrange Coding Pack (~36 GB) — >=32 GiB VRAM or Unified RAM", [
            {"ollama": "qwen3.6:35b", "hf": "unsloth/Qwen3.6-35B-A3B-GGUF", "quant": "UD-Q4_K_XL", "alias": "qwen3.6-35b"},
            {"ollama": "qwen3.8:27b", "hf": "unsloth/Qwen3.8-27B-GGUF", "quant": "Q4_K_M", "alias": "qwen3.8-27b"},
        ]))
    if max_avail >= 60:
        raw_packs.append((60, "High-RAM MoE Frontier Pack (~133 GB) — >=64 GiB VRAM or Unified RAM", [
            {"ollama": "flint:40b", "hf": None, "quant": "Q4_K_M", "alias": "flint-40b"},
            {"ollama": "qwen3-coder-next", "hf": "unsloth/Qwen3-Coder-Next-GGUF", "quant": "UD-Q4_K_XL", "alias": "qwen3-coder-next"},
            {"ollama": "qwen3.6:35b", "hf": "unsloth/Qwen3.6-35B-A3B-GGUF", "quant": "UD-Q4_K_XL", "alias": "qwen3.6-35b"},
            {"ollama": "gemma4:26b", "hf": "unsloth/gemma-4-26B-A4B-it-GGUF", "quant": "Q4_K_M", "alias": "gemma4-26b"},
        ]))
        raw_packs.append((61, "Nemotron Reasoning Pack (~98 GB) — >=64 GiB VRAM or Unified RAM", [
            {"ollama": "nemotron-3.5-lightning:30b", "hf": "unsloth/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF", "quant": "Q4_K_M", "alias": "nemotron-3.5-lightning-30b"},
            {"ollama": "nemotron-cascade-2:30b", "hf": None, "quant": "Q4_K_M", "alias": "nemotron-cascade-2-30b"},
            {"ollama": "nemotron3:33b", "hf": "unsloth/NVIDIA-Nemotron-3-Nano-Omni-30B-A3B-Reasoning-GGUF", "quant": "Q4_K_M", "alias": "nemotron3-omni-33b"},
            {"ollama": "nemotron-3.5-bolt", "hf": "unsloth/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-GGUF", "quant": "Q2_K", "alias": "nemotron-3.5-bolt"},
        ]))
    if max_avail >= 110:
        raw_packs.append((110, "Flagship 120B Pack (~150 GB) — >=120 GiB VRAM or Unified RAM", [
            {"ollama": "nemotron-3.5-super:120b", "hf": "unsloth/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-GGUF", "quant": "Q4_K_M", "alias": "nemotron-3.5-super-120b"},
            {"ollama": "gpt-oss:120b", "hf": "unsloth/gpt-oss-120b-GGUF", "quant": "Q4_K_M", "alias": "gpt-oss-120b"},
        ]))

    # Pick the best matching tier for the detected hardware's fast memory budget
    rec_tier = 0
    if rec_mem >= 60 and max_avail >= 60:
        rec_tier = 60
    elif rec_mem >= 28 and max_avail >= 28:
        rec_tier = 28
    elif rec_mem >= 16 and max_avail >= 16:
        rec_tier = 20
    elif rec_mem >= 10 and max_avail >= 10:
        rec_tier = 12

    packs: List[Tuple[str, List[Dict]]] = []
    for tier, label, items in raw_packs:
        tag = " [Recommended]" if tier == rec_tier else ""
        packs.append((f"{label}{tag}", items))
    return packs


def menu_hardware_tuning(
    sys_info: Dict[str, str],
    ram_gb: float,
    gpu_vendor: str,
    hw_profile: Dict,
    hw_rec: Dict,
    installs: Dict[str, List[Dict]],
    state: Dict,
) -> None:
    """Hardware-adaptive accelerator inspection & tuning menu for ANY PC (NVIDIA, AMD, Apple Silicon, Intel, CPU)."""
    # On Linux AMD unified APUs (or if TTM tweaks are already present), offer the full TTM menu directly or alongside general info
    is_linux_amd_unified = (
        sys_info["os"] == "linux"
        and gpu_vendor == "amd"
        and (hw_profile.get("is_unified", False) or _has_linux_amd_ttm_tweaks())
    )

    while True:
        print("\n" + "=" * 78)
        print("  Hardware Detection & Accelerator Tuning")
        print("=" * 78)
        print(f"  OS / Arch       : {sys_info['os']} ({sys_info['distro']}, {sys_info['arch']})")
        print(f"  CPU             : {hw_profile.get('physical_cores', '?')} physical cores / {hw_profile.get('cpu_threads', '?')} threads")
        print(f"  System RAM      : {ram_gb} GiB")
        print(f"  Primary GPU     : {hw_profile.get('gpu_label', gpu_vendor)}")
        all_gpus = hw_profile.get("all_gpus") or []
        if len(all_gpus) > 1:
            print("  All GPUs Found  :")
            for idx, g in enumerate(all_gpus, 1):
                kind = "Unified" if g.get("is_unified") else f"{g.get('vram_gb', 0.0)} GiB VRAM"
                print(f"    {idx}) [{g['vendor']}] {g['name']} ({kind})")
        print(f"  Accelerator     : {hw_profile.get('accel_backend', gpu_vendor)}")
        print(f"  Active Config   : ctx={state.get('ctx_size', hw_rec['ctx_size'])}, kv={state.get('kv_type', hw_rec['kv_type'])}")
        print(f"  Recommended     : ctx={hw_rec['ctx_size']}, kv={hw_rec['kv_type']}, flash_attn={'on' if hw_rec['flash_attn'] else 'off'}")

        if hw_profile.get("driver_warning"):
            print(f"\n  [WARNING] {hw_profile['driver_warning']}")

        if gpu_vendor == "apple_silicon":
            wired = run_capture(["sysctl", "-n", "iogpu.wired_limit_mb"])
            if wired and wired.isdigit():
                w_mb = int(wired)
                w_str = f"{w_mb / 1024:.1f} GiB ({w_mb} MB)" if w_mb > 0 else "macOS default (~75% RAM)"
                print(f"  Metal Wired Cap : {w_str}")

        print("-" * 78)
        print("  1) Re-apply hardware-recommended context, KV cache & engine settings now")
        if is_linux_amd_unified:
            t_gib = get_amd_ttm_target_gib(ram_gb)
            print(f"  2) Configure Linux AMD Unified Memory ({t_gib} GiB ttm.pages_limit + 4 GiB Pool Cap / Live Drain)")
        elif gpu_vendor == "nvidia" and hw_profile.get("has_cuda"):
            print("  2) Show live NVIDIA GPU & VRAM telemetry (nvidia-smi)")
        elif gpu_vendor == "apple_silicon":
            print("  2) Show Apple Silicon Metal wired memory tuning guidance")
        elif gpu_vendor in ("amd", "intel") and hw_profile.get("has_vulkan"):
            print("  2) Show detected Vulkan / GPU devices")
        print("  0) Back")
        ch = input("  Choose: ").strip()

        if ch == "0" or not ch:
            return
        elif ch == "1":
            state["ctx_size"] = hw_rec["ctx_size"]
            state["kv_type"] = hw_rec["kv_type"]
            state["hardware_fingerprint"] = get_hardware_fingerprint(sys_info, ram_gb, hw_profile)
            save_state(state)
            backend = state.get("backend", "both")
            if backend in ("ollama", "both") and installs.get("ollama"):
                configure_ollama_env(
                    sys_info,
                    gpu_vendor,
                    ctx_size=hw_rec["ctx_size"],
                    kv_type=hw_rec["kv_type"],
                    keep_alive=state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE),
                    hw_profile=hw_profile,
                )
            if backend in ("llamacpp", "both") and installs.get("llamacpp"):
                configure_and_start_llama_server(
                    sys_info,
                    installs["llamacpp"],
                    ctx_size=hw_rec["ctx_size"],
                    kv_type=hw_rec["kv_type"],
                    gpu_vendor=gpu_vendor,
                    hw_profile=hw_profile,
                )
            if (
                (OPENCODE_CONFIG_DIR / "opencode.json").exists()
                or (PI_CONFIG_DIR / "models.json").exists()
                or (DSH_CONFIG_DIR / "cordis.patch.yml").exists()
            ):
                sync_all_harness_configs(
                    sys_info,
                    state,
                    backend=backend,
                    ctx_limit=hw_rec["ctx_size"],
                    local_only=state.get("local_only", False),
                    default_provider=state.get("default_provider", "ollama"),
                    fallback_model=hw_rec["default_fallback_model"],
                )
            print("  Applied hardware-recommended settings!")
        elif ch == "2":
            if is_linux_amd_unified:
                configure_linux_amd_ttm_104gb(ram_gb)
            elif gpu_vendor == "nvidia" and hw_profile.get("has_cuda"):
                smi = _find_nvidia_smi()
                if smi:
                    run_cmd([smi], check=False)
            elif gpu_vendor == "apple_silicon":
                target_mb = int(ram_gb * 0.85 * 1024)
                print("\n  Apple Silicon Metal Unified Memory:")
                print("    By default macOS caps GPU wired memory at ~75% of RAM.")
                print(f"    To raise it temporarily until reboot (~85% = {target_mb} MB), run:")
                print(f"      sudo sysctl iogpu.wired_limit_mb={target_mb}")
                print("    To restore default:")
                print("      sudo sysctl iogpu.wired_limit_mb=0")
            elif gpu_vendor in ("amd", "intel") and shutil.which("vulkaninfo"):
                run_cmd(["vulkaninfo", "--summary"], check=False)


# ==============================================================================
# Interactive Menus
# ==============================================================================

def _prompt_select_harnesses(default_harnesses: Optional[List[str]] = None) -> List[str]:
    """Lets the user pick one or multiple coding harnesses (OpenCode, Oppi, DeepSeek Harness)."""
    cur = normalize_harnesses(default_harnesses or ["opencode"])
    cur_label = ", ".join(HARNESS_LABELS[h] for h in cur)
    print("\nChoose AI Coding Harness(es) to install & configure (pick one, comma-separated like 1,2,3, or 4 for All):")
    print("  1) OpenCode                      — Desktop GUI (OpenCode Desktop) + Terminal CLI (`opencode`)")
    print("  2) Oppi (Pi + Hugging Face Oppi) — Desktop GUI (`pi-gui`) + Terminal CLI (`pi` + `huggingface/oppi`)")
    print("  3) DeepSeek Harness (dsh)        — Desktop GUI (DeepSeek Desktop / Web UI) + Terminal CLI (`dsh`)")
    print("  4) ALL 3 together                — OpenCode + Oppi + DeepSeek Harness sharing the same local models")
    raw = input(f"Select [1-4 or e.g. 1,2,3] (Enter to keep: {cur_label}): ").strip().lower()
    if not raw:
        return cur
    if raw in ("4", "all"):
        return list(VALID_HARNESSES)
    num_map = {"1": "opencode", "2": "oppi", "3": "deepseek_harness"}
    chosen: List[str] = []
    for part in re.split(r"[,\s]+", raw):
        if part in num_map:
            h = num_map[part]
            if h not in chosen:
                chosen.append(h)
        elif part:
            for h in normalize_harnesses(part):
                if h not in chosen:
                    chosen.append(h)
    return chosen or cur


def _prompt_select_ui_modes(
    harnesses: List[str],
    default_ui: str = "both",
    default_map: Optional[Dict[str, str]] = None,
) -> Tuple[str, Dict[str, str]]:
    """Lets the user choose CLI, Desktop GUI, or Both GUI + CLI across all selected harnesses (or per harness)."""
    ui_map = normalize_harness_ui_map(default_map, fallback_ui=default_ui)
    names = ", ".join(HARNESS_LABELS[h].split(" (")[0] for h in harnesses)
    print(f"\n2) Choose Interface Mode for {names}:")
    print("  1) Terminal CLI only")
    print("  2) Visual Desktop App (GUI) only")
    print("  3) Both Desktop GUI + Terminal CLI [Recommended]")
    if len(harnesses) > 1:
        print("  4) Customize GUI vs CLI separately for each harness")
        u_ch = input("Select [1-4] (default 3): ").strip() or "3"
    else:
        u_ch = input("Select [1-3] (default 3): ").strip() or "3"

    if u_ch == "4" and len(harnesses) > 1:
        for h in harnesses:
            h_name = HARNESS_LABELS[h]
            cur_mode = ui_map.get(h, "both")
            cur_num = {"cli": "1", "gui": "2", "both": "3"}.get(cur_mode, "3")
            print(f"\n  Interface for {h_name}:")
            print("    1) Terminal CLI only   2) Desktop GUI only   3) Both GUI + CLI [Recommended]")
            sub = input(f"  Choose [1-3] (default {cur_num}): ").strip() or cur_num
            ui_map[h] = {"1": "cli", "2": "gui", "3": "both"}.get(sub, "both")
        selected_modes = {ui_map[h] for h in harnesses}
        overall_ui = next(iter(selected_modes)) if len(selected_modes) == 1 else "both"
        return overall_ui, ui_map

    chosen_ui = {"1": "cli", "2": "gui", "3": "both"}.get(u_ch, "both")
    for h in harnesses:
        ui_map[h] = chosen_ui
    return chosen_ui, ui_map


def menu_install_stack(
    sys_info: Dict[str, str],
    ram_gb: float,
    gpu_vendor: str,
    state: Dict,
    hw_profile: Optional[Dict] = None,
    express_mode: bool = False,
    cli_harnesses: Optional[List[str]] = None,
    cli_ui: Optional[str] = None,
    cli_backend: Optional[str] = None,
    cli_ctx: Optional[int] = None,
    cli_kv: Optional[str] = None,
    no_models: bool = False,
    dry_run: bool = False,
    as_json: bool = False,
) -> None:
    hw = hw_profile or detect_hardware_profile(sys_info, ram_gb, gpu_vendor)
    rec = recommend_hardware_defaults(ram_gb, gpu_vendor, hw)
    tier, tier_desc = get_pc_capability_summary(ram_gb, gpu_vendor, hw)

    if not as_json:
        print("\n" + "=" * 80)
        print(f"  {ui_bold('Install & Set Up Your Private Local AI Stack')}" + (f" {ui_yellow('[DRY RUN]')}" if dry_run else ""))
        print("=" * 80)
        print(f"  Your PC     : {hw['gpu_label']} | {ram_gb} GiB RAM | {get_free_disk_gb()} GiB free disk")
        print(f"  PC Rating   : {ui_cyan(tier)} — {tier_desc}")

    if not dry_run and not check_internet_connection():
        print(f"\n  {ui_yellow('[OFFLINE WARNING]')} Could not reach github.com / ollama.com.")
        print("  An internet connection is needed to download apps and AI models for the first time.")
        if not prompt_yes_no("  Continue anyway?", default=False):
            return

    if not express_mode:
        if _AUTO_YES:
            express_mode = True
        else:
            print("\n  How would you like to set up?")
            print(f"    1) {ui_green('Express Setup [Recommended for Beginners]')} — 1-click automatic setup for your PC")
            print("    2) Custom / Advanced Setup                  — Choose harnesses, GUI/CLI, engines & options manually")
            print("    0) Back")
            mode_ch = input("  Choose [1/2/0] (default 1): ").strip() or "1"
            if mode_ch == "0":
                return
            express_mode = (mode_ch == "1")

    if express_mode:
        if cli_harnesses:
            harnesses = normalize_harnesses(cli_harnesses)
        elif _AUTO_YES or dry_run:
            harnesses = normalize_harnesses(state.get("harnesses", ["opencode"]))
        else:
            harnesses = _prompt_select_harnesses(state.get("harnesses", ["opencode"]))

        backend = cli_backend if cli_backend in ("ollama", "llamacpp", "both") else "both"
        default_provider = "llama.cpp" if backend == "llamacpp" else "ollama"
        if cli_ui:
            ui = normalize_ui_mode(cli_ui, default="both")
            harness_ui = normalize_harness_ui_map({h: ui for h in harnesses}, fallback_ui=ui)
        elif _AUTO_YES or dry_run:
            ui = normalize_ui_mode(state.get("ui", "both"), default="both")
            harness_ui = normalize_harness_ui_map(state.get("harness_ui"), fallback_ui=ui)
        else:
            print("\n  Interface Mode for selected harness(es):")
            print("    1) Both Desktop GUI + Terminal CLI [Recommended]")
            print("    2) Terminal CLI only")
            print("    3) Desktop GUI only")
            ex_ui = input("  Choose [1-3] (default 1 — Both GUI + CLI): ").strip() or "1"
            ui = {"1": "both", "2": "cli", "3": "gui"}.get(ex_ui, "both")
            harness_ui = normalize_harness_ui_map({h: ui for h in harnesses}, fallback_ui=ui)

        ctx_size = cli_ctx if (cli_ctx and cli_ctx >= 2048) else rec["ctx_size"]
        kv_type = cli_kv if cli_kv in ("q8_0", "f16", "q4_0") else rec["kv_type"]
        local_only = False
        auto_unload = True
        ollama_keep_alive = state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE)

        packs = get_curated_packs(ram_gb, backend, hw_profile=hw)
        rec_pack_idx = next((idx for idx, (lbl, _) in enumerate(packs) if "[Recommended]" in lbl), 0)
        rec_pack_label, rec_pack_items = packs[rec_pack_idx]
        rec_model_names = ", ".join(x["ollama"] or x["alias"] for x in rec_pack_items)
        harness_summary = ", ".join(
            f"{HARNESS_LABELS[h].split(' (')[0]} [{UI_MODE_LABELS[harness_ui[h]]}]" for h in harnesses
        )

        if dry_run:
            plan = {
                "dry_run": True,
                "os": sys_info,
                "ram_gb": ram_gb,
                "free_disk_gb": get_free_disk_gb(),
                "hardware": {
                    "gpu_vendor": gpu_vendor,
                    "gpu_label": hw["gpu_label"],
                    "vram_gb": hw["vram_gb"],
                    "is_unified": hw["is_unified"],
                    "accel_backend": hw["accel_backend"],
                    "physical_cores": hw["physical_cores"],
                    "cpu_threads": hw["cpu_threads"],
                    "rating": tier,
                },
                "plan": {
                    "harnesses": harnesses,
                    "ui": ui,
                    "harness_ui": {h: harness_ui[h] for h in harnesses},
                    "backend": backend,
                    "default_provider": default_provider,
                    "ctx_size": ctx_size,
                    "kv_type": kv_type,
                    "auto_unload_on_exit": auto_unload,
                    "recommended_pack": None if no_models else rec_pack_label,
                    "models": [] if no_models else [x["ollama"] or x["alias"] for x in rec_pack_items],
                },
            }
            if as_json:
                print(json.dumps(plan, indent=2))
            else:
                print(f"\n  {ui_bold('Dry-Run Execution Plan (No changes made):')}")
                print(f"    • Coding Harness(es): {harness_summary}")
                print(f"    • AI Engine(s)      : {backend} (default: {default_provider})")
                print(f"    • Memory Settings   : {ctx_size:,} tokens, {kv_type} KV cache, Auto-Unload={'on' if auto_unload else 'off'}")
                print(f"    • Starter AI Models : {'Skipped (--no-models)' if no_models else f'{rec_pack_label} ({rec_model_names})'}")
                print(f"    • Staging Dir       : {get_download_staging_dir()}")
                print(f"    • Shared GGUF Dir   : {get_llama_models_dir()}")
            return

        print(f"\n  {ui_bold('Express Setup Plan (Tailored to Your PC):')}")
        print(f"    • Coding Harness(es): {harness_summary}")
        print(f"    • AI Engine(s)      : {backend} (shares model files once — 0 duplicates)")
        print(f"    • Memory Settings   : {ctx_size:,} token memory, {kv_type} cache, Auto-Unload on harness exit")
        print(f"    • Starter AI Models : {'Skipped (--no-models)' if no_models else rec_pack_label}")
        if not no_models:
            print(f"                          ({rec_model_names})")
        if sys_info["os"] == "linux" and gpu_vendor == "amd" and ram_gb >= 16 and hw.get("is_unified", False):
            t_gib = get_amd_ttm_target_gib(ram_gb)
            print(f"    • AMD GPU Memory    : Optional Linux unified memory unlock (up to {t_gib} GiB)")

        if not prompt_yes_no("\n  Start Express Setup now?", default=True):
            print("  Setup cancelled.")
            return

        if no_models:
            download_rec_pack = False
        else:
            download_rec_pack = prompt_yes_no(
                f"  Download the recommended AI model pack now ({rec_model_names})?",
                default=True,
            )
            if download_rec_pack and not check_disk_space_for_pack(rec_pack_label):
                download_rec_pack = False
        selected_pack_items = rec_pack_items if download_rec_pack else []
    else:
        harnesses = normalize_harnesses(cli_harnesses) if cli_harnesses else _prompt_select_harnesses(state.get("harnesses", ["opencode"]))

        print("\n1) Choose AI Engine(s) (runs AI models behind the scenes):")
        print("  1) Ollama only    — Simplest setup, great all-around compatibility")
        print("  2) llama.cpp only — Lightweight, direct GGUF model runner")
        print("  3) Both Ollama + llama.cpp (shares files once, 0 duplicates!) [Recommended]")
        b_ch = input("Select [1-3] (default 3): ").strip() or "3"
        backend = {"1": "ollama", "2": "llamacpp", "3": "both"}.get(b_ch, "both")
        default_provider = "llama.cpp" if backend == "llamacpp" else "ollama"

        if cli_ui:
            ui = normalize_ui_mode(cli_ui, default="both")
            harness_ui = normalize_harness_ui_map({h: ui for h in harnesses}, fallback_ui=ui)
        else:
            ui, harness_ui = _prompt_select_ui_modes(
                harnesses,
                default_ui=state.get("ui", "both"),
                default_map=state.get("harness_ui"),
            )

        ctx_input = input(f"\nContext length (AI short-term memory) [Enter for auto-recommended {rec['ctx_size']}]: ").strip()
        ctx_size = int(ctx_input) if (ctx_input.isdigit() and int(ctx_input) >= 2048) else rec["ctx_size"]
        kv_type = (
            "f16"
            if (rec["offer_f16_kv"] and prompt_yes_no("Use unquantized f16 KV cache (best quality for >=128 GiB RAM)?", default=True))
            else rec["kv_type"]
        )
        local_only = prompt_yes_no("Lock OpenCode to 100% offline/local models only (hide built-in cloud models)?", default=False) if "opencode" in harnesses else False
        auto_unload = prompt_yes_no("Automatically free GPU/RAM memory whenever you close your coding harness?", default=True)
        ollama_keep_alive = state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE)
        selected_pack_items = None

    state.update({
        "backend": backend,
        "default_provider": default_provider,
        "harnesses": harnesses,
        "ui": ui,
        "harness_ui": harness_ui,
        "ctx_size": ctx_size,
        "kv_type": kv_type,
        "local_only": local_only,
        "auto_unload_on_exit": auto_unload,
        "ollama_keep_alive": ollama_keep_alive,
        "hardware_fingerprint": get_hardware_fingerprint(sys_info, ram_gb, hw),
    })
    save_state(state)

    installs = detect_component_installs(sys_info)

    if sys_info["os"] == "linux" and gpu_vendor == "amd" and ram_gb >= 16 and hw.get("is_unified", False):
        target_gib = get_amd_ttm_target_gib(ram_gb)
        if prompt_yes_no(f"\nConfigure Linux AMD unified GPU memory (unlocks up to {target_gib} GiB for AI models)?", default=True):
            configure_linux_amd_ttm_104gb(ram_gb, from_setup=True)

    if backend in ("ollama", "both"):
        install_or_update_ollama(
            sys_info, gpu_vendor, installs["ollama"],
            ctx_size=ctx_size, kv_type=kv_type, keep_alive=ollama_keep_alive, hw_profile=hw,
        )
        ensure_ollama_running(sys_info)

    if backend in ("llamacpp", "both"):
        install_or_update_llamacpp(sys_info, gpu_vendor, installs["llamacpp"], hw_profile=hw)

    if "opencode" in harnesses:
        oc_mode = harness_ui["opencode"]
        if oc_mode in ("cli", "both"):
            install_or_update_opencode_cli(sys_info, installs["opencode_cli"])
        if oc_mode in ("gui", "both"):
            install_or_update_opencode_desktop(sys_info, installs["opencode_desktop"])
    if "oppi" in harnesses:
        op_mode = harness_ui["oppi"]
        if op_mode in ("cli", "both"):
            install_or_update_oppi(sys_info, installs["oppi"])
        if op_mode in ("gui", "both"):
            install_or_update_oppi_desktop(sys_info, installs["oppi_desktop"])
    if "deepseek_harness" in harnesses:
        ds_mode = harness_ui["deepseek_harness"]
        if ds_mode in ("cli", "both"):
            install_or_update_deepseek_harness(sys_info, installs["deepseek_harness"])
        if ds_mode in ("gui", "both"):
            install_or_update_deepseek_desktop(sys_info, installs["deepseek_desktop"])

    if selected_pack_items is None:
        packs = get_curated_packs(ram_gb, backend, hw_profile=hw)
        rec_idx = next((idx for idx, (lbl, _) in enumerate(packs, 1) if "[Recommended]" in lbl), 1)
        print(f"\n3) Select Free AI Model Pack (RAM: {ram_gb} GiB, {hw['gpu_label']} — skips already-downloaded models):")
        for i, (label, items) in enumerate(packs, 1):
            names = ", ".join(x["ollama"] or x["alias"] for x in items)
            print(f"  {i}) {label}\n       {names}")
        print(f"  {len(packs) + 1}) Skip downloading models now")
        p_ch = input(f"Select [1-{len(packs) + 1}] (default {rec_idx}): ").strip() or str(rec_idx)

        selected_pack_items = []
        if p_ch.isdigit() and 1 <= int(p_ch) <= len(packs):
            chosen_label, chosen_items = packs[int(p_ch) - 1]
            if check_disk_space_for_pack(chosen_label):
                selected_pack_items = chosen_items

    for item in selected_pack_items:
        if backend == "llamacpp" and not item["hf"]:
            print(f"  Skipping {item['ollama']} (Ollama-only tag; no HF repo mapping).")
            continue
        download_and_link_model(
            sys_info, backend,
            ollama_tag=item["ollama"],
            hf_repo=item["hf"] if backend == "llamacpp" else None,
            hf_quant=item["quant"],
            alias=item["alias"],
        )

    if backend in ("llamacpp", "both"):
        sync_shared_models_between_engines(backend)
        installs = detect_component_installs(sys_info)
        configure_and_start_llama_server(
            sys_info, installs["llamacpp"],
            ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw,
        )

    chosen_provider, chosen_model = sync_all_harness_configs(
        sys_info,
        state,
        backend=backend,
        ctx_limit=ctx_size,
        local_only=local_only,
        default_provider=default_provider,
        fallback_model=rec["default_fallback_model"],
    )
    if auto_unload:
        print("\n==> Enabling automatic memory cleanup when coding harnesses close...")
        install_and_start_opencode_reaper(sys_info)
    else:
        stop_and_remove_opencode_reaper(sys_info, delete_files=False)

    audit_and_cleanup_duplicates(sys_info, backend)
    print_getting_started_guide(
        sys_info,
        ui=ui,
        default_provider=chosen_provider,
        default_model=chosen_model,
        harnesses=harnesses,
        harness_ui=harness_ui,
    )


def menu_switch_engine(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    installs: Dict[str, List[Dict]],
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> None:
    hw_rec = recommend_hardware_defaults(get_ram_gb(), gpu_vendor, hw_profile)
    ctx_size = state.get("ctx_size", hw_rec["ctx_size"])
    kv_type = state.get("kv_type", hw_rec["kv_type"])
    local_only = state.get("local_only", False)
    reaper_active = opencode_reaper_running(sys_info)
    loaded_ol = [m.get("name", "") for m in get_loaded_ollama_models() if m.get("name")]
    loaded_lc = get_loaded_llamacpp_models()
    loaded_parts = []
    if loaded_ol:
        loaded_parts.append(f"Ollama({', '.join(loaded_ol)})")
    if loaded_lc:
        loaded_parts.append(f"llama.cpp({', '.join(loaded_lc)})")
    loaded_str = ", ".join(loaded_parts) if loaded_parts else "None (idle)"
    cur_ka = get_configured_ollama_keep_alive(sys_info) or state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE)

    print("\n--- Switch Active Engine / Manage Services ---")
    print(f"  Current backend : {state.get('backend', 'both')} | Default provider: {state.get('default_provider', 'ollama')}")
    print(f"  Service status  : Ollama {'UP' if ollama_api_up() else 'DOWN'} (:{OLLAMA_PORT}) | llama-server {'UP' if llama_server_up() else 'DOWN'} (:{LLAMA_PORT})")
    print(f"  Loaded in VRAM  : {loaded_str}")
    print(f"  Auto-Unload     : {'ACTIVE (releases models when OpenCode/Oppi/dsh exit)' if reaper_active else 'OFF'} | Ollama keep_alive: {cur_ka}")
    print("-" * 68)
    print("  1) Switch to Ollama ONLY (stops llama-server, frees VRAM, syncs harnesses)")
    print("  2) Switch to llama.cpp ONLY (links Ollama GGUFs, stops Ollama, starts llama-server, syncs harnesses)")
    print("  3) Run BOTH Ollama + llama.cpp (shared models, switch models live inside harnesses)")
    print("  4) Change Default Provider only (Ollama <-> llama.cpp, keep services running)")
    print("  5) Unload All Loaded Models from GPU/RAM NOW (keeps engines running)")
    print(f"  6) {'Disable' if reaper_active else 'Enable'} Auto-Unload on Harness Exit / Set Ollama Keep-Alive")
    print("  7) Stop BOTH Services")
    print("  0) Back")
    s_ch = input("  Choose [0-7]: ").strip()

    if s_ch == "0":
        return

    elif s_ch == "1":
        if not installs["ollama"]:
            print("  Ollama is not installed yet. Install it via Option 1 first.")
            return
        print("\n==> Switching to Ollama ONLY...")
        stop_llama_server(sys_info)
        if not ensure_ollama_running(sys_info):
            print("  Warning: Ollama did not respond on :11434.")
        state["backend"] = "ollama"
        state["default_provider"] = "ollama"
        save_state(state)
        sync_all_harness_configs(sys_info, state, backend="ollama", ctx_limit=ctx_size, local_only=local_only, default_provider="ollama", fallback_model=hw_rec["default_fallback_model"])
        print("  Switched to Ollama ONLY.")

    elif s_ch == "2":
        if not installs["llamacpp"]:
            print("  llama.cpp (llama-server) is not installed yet. Install it via Option 1 first.")
            return
        print("\n==> Switching to llama.cpp (llama-server) ONLY...")
        # Link any Ollama blobs into ~/llama-models BEFORE stopping Ollama
        sync_shared_models_between_engines("llamacpp")
        stop_ollama(sys_info)
        configure_and_start_llama_server(sys_info, installs["llamacpp"], ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw_profile)
        state["backend"] = "llamacpp"
        state["default_provider"] = "llama.cpp"
        save_state(state)
        sync_all_harness_configs(sys_info, state, backend="llamacpp", ctx_limit=ctx_size, local_only=local_only, default_provider="llama.cpp", fallback_model=hw_rec["default_fallback_model"])
        print("  Switched to llama.cpp ONLY.")

    elif s_ch == "3":
        if not installs["ollama"] or not installs["llamacpp"]:
            print("  Both Ollama and llama.cpp must be installed to run Both. Run Option 1 first.")
            return
        print("\n==> Enabling BOTH Ollama + llama.cpp (shared GGUF store)...")
        ensure_ollama_running(sys_info)
        sync_shared_models_between_engines("both")
        configure_and_start_llama_server(sys_info, installs["llamacpp"], ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw_profile)
        dp = input("  Default provider across harnesses? [1] Ollama  [2] llama.cpp (default 1): ").strip()
        default_provider = "llama.cpp" if dp == "2" else "ollama"
        state["backend"] = "both"
        state["default_provider"] = default_provider
        save_state(state)
        sync_all_harness_configs(sys_info, state, backend="both", ctx_limit=ctx_size, local_only=local_only, default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])
        print(f"  Both engines running! Default provider: {default_provider}.")
        print("  Tip: Switch between Ollama and llama.cpp models live inside OpenCode (/models), Oppi (/model), or dsh.")

    elif s_ch == "4":
        dp = input("  Set default provider to [1] Ollama or [2] llama.cpp: ").strip()
        if dp not in ("1", "2"):
            return
        default_provider = "ollama" if dp == "1" else "llama.cpp"
        if default_provider == "ollama" and not installs["ollama"]:
            print("  Ollama is not installed yet. Install it via Option 1 first.")
            return
        if default_provider == "llama.cpp" and not installs["llamacpp"]:
            print("  llama.cpp (llama-server) is not installed yet. Install it via Option 1 first.")
            return
        if default_provider == "ollama" and not ollama_api_up():
            ensure_ollama_running(sys_info)
        if default_provider == "llama.cpp" and not llama_server_up():
            sync_shared_models_between_engines("both" if installs["ollama"] else "llamacpp")
            configure_and_start_llama_server(sys_info, installs["llamacpp"], ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw_profile)
        cur_backend = state.get("backend", "both")
        if cur_backend == "ollama" and default_provider == "llama.cpp":
            cur_backend = "both"
        elif cur_backend == "llamacpp" and default_provider == "ollama":
            cur_backend = "both"
        state["backend"] = cur_backend
        state["default_provider"] = default_provider
        save_state(state)
        sync_all_harness_configs(sys_info, state, backend=cur_backend, ctx_limit=ctx_size, local_only=local_only, default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])

    elif s_ch == "5":
        unload_all_loaded_models(sys_info, gpu_vendor, installs, state, hw_profile=hw_profile)

    elif s_ch == "6":
        if reaper_active:
            print("\n==> Disabling harness exit auto-unload watcher...")
            stop_and_remove_opencode_reaper(sys_info, delete_files=False)
            state["auto_unload_on_exit"] = False
            save_state(state)
            print("  Auto-unload watcher disabled.")
        else:
            print("\n==> Enabling harness exit auto-unload watcher...")
            install_and_start_opencode_reaper(sys_info)
            state["auto_unload_on_exit"] = True
            save_state(state)
            if installs["ollama"]:
                new_ka = input(f"  Ollama idle fallback keep-alive (e.g. 5m, 2m, 0) [Enter to use {DEFAULT_OLLAMA_KEEP_ALIVE}]: ").strip() or DEFAULT_OLLAMA_KEEP_ALIVE
                state["ollama_keep_alive"] = new_ka
                save_state(state)
                if new_ka != cur_ka:
                    configure_ollama_env(sys_info, gpu_vendor, ctx_size=ctx_size, kv_type=kv_type, keep_alive=new_ka, hw_profile=hw_profile)
            if loaded_ol or loaded_lc:
                if prompt_yes_no("  Also unload currently loaded model(s) right now?", default=True):
                    unload_all_loaded_models(sys_info, gpu_vendor, installs, state, hw_profile=hw_profile)

    elif s_ch == "7":
        print("\n==> Stopping both Ollama and llama-server...")
        stop_llama_server(sys_info)
        stop_ollama(sys_info)
        print("  Both services stopped.")


def menu_update_stack(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> None:
    hw_rec = recommend_hardware_defaults(get_ram_gb(), gpu_vendor, hw_profile)
    backend = state.get("backend", "both")
    ctx_size = state.get("ctx_size", hw_rec["ctx_size"])
    kv_type = state.get("kv_type", hw_rec["kv_type"])
    default_provider = state.get("default_provider", "ollama")
    ollama_keep_alive = state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE)

    while True:
        installs = detect_component_installs(sys_info)
        print("\n--- Update Stack In-Place (Never Installs Duplicate Copies) ---")
        print("  1)  Update ENTIRE Stack (all installed harnesses, engines & resync models)")
        print("  2)  Update / Install OpenCode CLI only")
        print("  3)  Update / Install OpenCode Desktop (GUI) only")
        print("  4)  Update / Install Oppi CLI (Pi + Hugging Face Oppi) only")
        print("  5)  Update / Install Oppi Desktop GUI (pi-gui) only")
        print("  6)  Update / Install DeepSeek Harness CLI (dsh) only")
        print("  7)  Update / Install DeepSeek Harness Desktop (GUI) only")
        print("  8)  Update Ollama only")
        print("  9)  Update llama.cpp (llama-server) only")
        print("  10) Update / Refresh installed model weights")
        print("  0)  Back")
        ch = input("Select [0-10]: ").strip()

        if ch == "0":
            return
        elif ch == "1":
            h_ui = normalize_harness_ui_map(state.get("harness_ui"), fallback_ui=state.get("ui", "both"))
            if installs["ollama"] or backend in ("ollama", "both"):
                install_or_update_ollama(
                    sys_info, gpu_vendor, installs["ollama"],
                    ctx_size=ctx_size, kv_type=kv_type, keep_alive=ollama_keep_alive, hw_profile=hw_profile,
                )
            if installs["llamacpp"] or backend in ("llamacpp", "both"):
                install_or_update_llamacpp(sys_info, gpu_vendor, installs["llamacpp"], hw_profile=hw_profile)
                sync_shared_models_between_engines(backend)
                if backend in ("llamacpp", "both"):
                    configure_and_start_llama_server(
                        sys_info, detect_component_installs(sys_info)["llamacpp"],
                        ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw_profile,
                    )
            if installs["opencode_cli"]:
                install_or_update_opencode_cli(sys_info, installs["opencode_cli"])
            if installs["opencode_desktop"]:
                install_or_update_opencode_desktop(sys_info, installs["opencode_desktop"])
            if installs["oppi"] or ("oppi" in state.get("harnesses", []) and h_ui["oppi"] in ("cli", "both")):
                install_or_update_oppi(sys_info, installs["oppi"])
            if installs["oppi_desktop"] or ("oppi" in state.get("harnesses", []) and h_ui["oppi"] in ("gui", "both")):
                install_or_update_oppi_desktop(sys_info, installs["oppi_desktop"])
            if installs["deepseek_harness"] or ("deepseek_harness" in state.get("harnesses", []) and h_ui["deepseek_harness"] in ("cli", "both")):
                install_or_update_deepseek_harness(sys_info, installs["deepseek_harness"])
            if installs["deepseek_desktop"] or ("deepseek_harness" in state.get("harnesses", []) and h_ui["deepseek_harness"] in ("gui", "both")):
                install_or_update_deepseek_desktop(sys_info, installs["deepseek_desktop"])
            sync_all_harness_configs(
                sys_info,
                state,
                backend=backend,
                ctx_limit=ctx_size,
                local_only=state.get("local_only", False),
                default_provider=default_provider,
                fallback_model=hw_rec["default_fallback_model"],
            )
            if state.get("auto_unload_on_exit", True):
                install_and_start_opencode_reaper(sys_info)
            print("\nEntire stack updated!")
        elif ch == "2":
            install_or_update_opencode_cli(sys_info, installs["opencode_cli"])
            if "opencode" not in state.get("harnesses", []):
                state["harnesses"] = normalize_harnesses(list(state.get("harnesses", [])) + ["opencode"])
                save_state(state)
            sync_opencode_v2_config(backend=backend, ctx_limit=ctx_size, local_only=state.get("local_only", False), default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])
        elif ch == "3":
            install_or_update_opencode_desktop(sys_info, installs["opencode_desktop"])
            if "opencode" not in state.get("harnesses", []):
                state["harnesses"] = normalize_harnesses(list(state.get("harnesses", [])) + ["opencode"])
                save_state(state)
            sync_opencode_v2_config(backend=backend, ctx_limit=ctx_size, local_only=state.get("local_only", False), default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])
        elif ch == "4":
            install_or_update_oppi(sys_info, installs["oppi"])
            if "oppi" not in state.get("harnesses", []):
                state["harnesses"] = normalize_harnesses(list(state.get("harnesses", [])) + ["oppi"])
                save_state(state)
            sync_oppi_config(backend=backend, ctx_limit=ctx_size, default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])
        elif ch == "5":
            install_or_update_oppi_desktop(sys_info, installs["oppi_desktop"])
            if "oppi" not in state.get("harnesses", []):
                state["harnesses"] = normalize_harnesses(list(state.get("harnesses", [])) + ["oppi"])
                save_state(state)
            sync_oppi_config(backend=backend, ctx_limit=ctx_size, default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])
        elif ch == "6":
            install_or_update_deepseek_harness(sys_info, installs["deepseek_harness"])
            if "deepseek_harness" not in state.get("harnesses", []):
                state["harnesses"] = normalize_harnesses(list(state.get("harnesses", [])) + ["deepseek_harness"])
                save_state(state)
            sync_deepseek_harness_config(sys_info=sys_info, backend=backend, ctx_limit=ctx_size, default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])
        elif ch == "7":
            install_or_update_deepseek_desktop(sys_info, installs["deepseek_desktop"])
            if "deepseek_harness" not in state.get("harnesses", []):
                state["harnesses"] = normalize_harnesses(list(state.get("harnesses", [])) + ["deepseek_harness"])
                save_state(state)
            sync_deepseek_harness_config(sys_info=sys_info, backend=backend, ctx_limit=ctx_size, default_provider=default_provider, fallback_model=hw_rec["default_fallback_model"])
        elif ch == "8":
            install_or_update_ollama(
                sys_info, gpu_vendor, installs["ollama"],
                ctx_size=ctx_size, kv_type=kv_type, keep_alive=ollama_keep_alive, hw_profile=hw_profile,
            )
        elif ch == "9":
            install_or_update_llamacpp(sys_info, gpu_vendor, installs["llamacpp"], hw_profile=hw_profile)
            if backend in ("llamacpp", "both"):
                sync_shared_models_between_engines(backend)
                configure_and_start_llama_server(
                    sys_info, detect_component_installs(sys_info)["llamacpp"],
                    ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw_profile,
                )
                sync_all_harness_configs(
                    sys_info,
                    state,
                    backend=backend,
                    ctx_limit=ctx_size,
                    local_only=state.get("local_only", False),
                    default_provider=default_provider,
                    fallback_model=hw_rec["default_fallback_model"],
                )
        elif ch == "10":
            ol_models = get_installed_ollama_models()
            if ol_models:
                ensure_ollama_running(sys_info)
                for i, m in enumerate(ol_models, 1):
                    print(f"  {i}) {m}")
                sel = input("Enter numbers (e.g. 1,2) or 'all': ").strip().lower()
                targets = ol_models if sel == "all" else [ol_models[int(x) - 1] for x in sel.split(",") if x.strip().isdigit() and 1 <= int(x.strip()) <= len(ol_models)]
                for m in targets:
                    if not m.endswith("-cloud") and not m.endswith(":cloud"):
                        run_cmd(["ollama", "pull", m], check=False)
                sync_res = sync_shared_models_between_engines(backend)
                if backend in ("llamacpp", "both") and installs["llamacpp"] and (sync_res["removed_incompatible"] or sync_res["linked"]):
                    configure_and_start_llama_server(
                        sys_info, installs["llamacpp"],
                        ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw_profile,
                    )
                sync_all_harness_configs(
                    sys_info,
                    state,
                    backend=backend,
                    ctx_limit=ctx_size,
                    local_only=state.get("local_only", False),
                    default_provider=default_provider,
                    fallback_model=hw_rec["default_fallback_model"],
                )
            else:
                print("  No Ollama models found to refresh.")


def menu_download_models(
    sys_info: Dict[str, str],
    ram_gb: float,
    gpu_vendor: str,
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> None:
    hw_rec = recommend_hardware_defaults(ram_gb, gpu_vendor, hw_profile)
    backend = state.get("backend", "both")
    ctx_size = state.get("ctx_size", hw_rec["ctx_size"])

    while True:
        print(f"\n--- Download Latest Models (Active Backend: {backend} | Shared Store) ---")
        print("  1) Browse NEWEST / TRENDING Ollama models (live internet)")
        print("  2) Browse TRENDING / NEWEST Hugging Face GGUF weights (live internet)")
        print("  3) Search Ollama OR Hugging Face by keyword (e.g. Nemotron, Qwen3.6, Gemma)")
        print("  4) Pull curated hardware-matched Model Pack")
        print("  5) Pull exact model tag or HF repo directly")
        print("  0) Back")
        ch = input("Select [0-5]: ").strip()

        if ch == "0":
            return

        changed = False
        if ch == "1" or (ch == "3" and input("Search [1] Ollama or [2] Hugging Face GGUFs? (default 2): ").strip() == "1"):
            if backend == "llamacpp":
                print("  Tip: You selected llama.cpp-only; use option 2 (Hugging Face GGUFs) or switch backend to 'Both'!")
                continue
            q = input("Search keyword (Enter for newest): ").strip() if ch == "3" else ""
            models = fetch_latest_ollama_models_live(query=q, sort_by="last_updated")
            for i, m in enumerate(models, 1):
                print(f"  {i:2d}) {m['name']:<26} [{','.join(m['labels'][:5])}] {m['desc']}")
            sel = input("\nEnter number(s) to pull (e.g. 1,3) or Enter: ").strip()
            for part in sel.split(","):
                if part.strip().isdigit() and 1 <= int(part.strip()) <= len(models):
                    base = models[int(part.strip()) - 1]["name"]
                    tag = input(f"  Tag for {base} [Enter for default]: ").strip()
                    download_and_link_model(sys_info, backend, ollama_tag=f"{base}:{tag}" if tag else base)
                    changed = True

        elif ch in ("2", "3"):
            q = input("Search Hugging Face GGUFs (e.g. Nemotron, Qwen3.6, DeepSeek): ").strip() if ch == "3" else ""
            sort = "lastModified" if (ch == "2" and input("Sort by [1] Trending or [2] Newest? (default 1): ").strip() == "2") else "trendingScore"
            repos = fetch_hf_gguf_repos(query=q, sort=sort)
            for i, r in enumerate(repos, 1):
                print(f"  {i:2d}) {r['repo']:<54} (dl: {r['downloads']:,} | {r['modified']})")
            pick = input("\nSelect repo number to inspect files (or Enter to cancel): ").strip()
            if pick.isdigit() and 1 <= int(pick) <= len(repos):
                repo = repos[int(pick) - 1]["repo"]
                files = fetch_hf_repo_files(repo)
                for i, f in enumerate(files[:30], 1):
                    sz = f"{f['size'] / (1024**3):.2f} GiB" if f.get("size") else "?"
                    print(f"    {i:2d}) {f['name']}  ({sz})")
                quant = input("\nEnter quant (e.g. Q4_K_M, UD-Q4_K_XL, Q8_0) [default Q4_K_M]: ").strip() or "Q4_K_M"
                alias = input("Optional clean model name [Enter for auto]: ").strip() or None
                download_and_link_model(sys_info, backend, hf_repo=repo, hf_quant=quant, alias=alias)
                changed = True

        elif ch == "4":
            packs = get_curated_packs(ram_gb, backend, hw_profile=hw_profile)
            for i, (label, items) in enumerate(packs, 1):
                print(f"  {i}) {label}\n       {', '.join(x['ollama'] or x['alias'] for x in items)}")
            p_ch = input(f"Select pack [1-{len(packs)}]: ").strip()
            if p_ch.isdigit() and 1 <= int(p_ch) <= len(packs):
                chosen_label, chosen_items = packs[int(p_ch) - 1]
                if not check_disk_space_for_pack(chosen_label):
                    continue
                for item in chosen_items:
                    if backend == "llamacpp" and not item["hf"]:
                        continue
                    download_and_link_model(
                        sys_info, backend,
                        ollama_tag=item["ollama"],
                        hf_repo=item["hf"] if backend == "llamacpp" else None,
                        hf_quant=item["quant"],
                        alias=item["alias"],
                    )
                changed = True

        elif ch == "5":
            spec = input("Enter Ollama tag (e.g. qwen3-coder-next) OR HF repo (e.g. unsloth/Qwen3-Coder-Next-GGUF): ").strip()
            if "/" in spec and not spec.startswith("hf.co/"):
                q = input("Quant [default Q4_K_M]: ").strip() or "Q4_K_M"
                download_and_link_model(sys_info, backend, hf_repo=spec, hf_quant=q)
                changed = True
            elif spec:
                download_and_link_model(sys_info, backend, ollama_tag=spec)
                changed = True

        if changed:
            if backend in ("llamacpp", "both"):
                sync_shared_models_between_engines(backend)
                configure_and_start_llama_server(
                    sys_info, detect_component_installs(sys_info)["llamacpp"],
                    ctx_size=ctx_size, kv_type=state.get("kv_type", hw_rec["kv_type"]),
                    gpu_vendor=gpu_vendor, hw_profile=hw_profile,
                )
            sync_all_harness_configs(
                sys_info,
                state,
                backend=backend,
                ctx_limit=ctx_size,
                local_only=state.get("local_only", False),
                default_provider=state.get("default_provider", "ollama"),
                fallback_model=hw_rec["default_fallback_model"],
            )


# ==============================================================================
# Full & Selective AI Stack Uninstaller (Engines, OpenCode, Configs & Models)
# ==============================================================================

def _dir_size_bytes(path: Path, count_symlinks: bool = False) -> int:
    """Computes total disk size in bytes under path (ignores symlink targets by default to avoid double-counting)."""
    if not path.exists():
        return 0
    if path.is_file():
        if path.is_symlink() and not count_symlinks:
            return 0
        try:
            return path.stat().st_size
        except Exception:
            return 0
    total = 0
    try:
        for root, _, files in os.walk(path):
            for fn in files:
                fp = Path(root) / fn
                try:
                    if fp.is_symlink() and not count_symlinks:
                        continue
                    total += fp.stat().st_size
                except Exception:
                    pass
    except Exception:
        pass
    return total


def _format_bytes(num_bytes: int) -> str:
    if num_bytes >= 1024 ** 3:
        return f"{num_bytes / (1024 ** 3):.2f} GiB"
    if num_bytes >= 1024 ** 2:
        return f"{num_bytes / (1024 ** 2):.1f} MiB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KiB"
    return f"{num_bytes} B"


def _get_opencode_data_dirs(sys_info: Dict[str, str]) -> List[Path]:
    """Returns all OpenCode config/data/cache directories for the current OS."""
    os_name = sys_info["os"]
    dirs: List[Path] = [OPENCODE_CONFIG_DIR]
    if os_name == "linux":
        dirs += [
            Path.home() / ".local" / "share" / "opencode",
            Path.home() / ".cache" / "opencode",
        ]
    elif os_name == "darwin":
        dirs += [
            Path.home() / "Library" / "Application Support" / "OpenCode",
            Path.home() / "Library" / "Caches" / "OpenCode",
        ]
    elif os_name == "windows":
        la_env = os.environ.get("LOCALAPPDATA", "")
        ap_env = os.environ.get("APPDATA", "")
        if ap_env:
            dirs.append(Path(ap_env) / "OpenCode")
        if la_env:
            dirs.append(Path(la_env) / "OpenCode" / "cache")
    return dirs


def _get_all_ollama_storage_roots(sys_info: Dict[str, str]) -> List[Path]:
    """Returns canonical Ollama model/data directories on disk (deduplicated)."""
    candidates: List[Path] = list(find_ollama_model_stores(prompt_fix_permissions=False))
    if env_dir := os.environ.get("OLLAMA_MODELS"):
        candidates.append(Path(env_dir))
    candidates.append(Path.home() / ".ollama")
    if sys_info["os"] == "linux":
        candidates += [Path("/var/lib/ollama"), Path("/usr/share/ollama")]
    elif sys_info["os"] == "darwin":
        candidates.append(Path.home() / "Library" / "Application Support" / "Ollama")
    elif sys_info["os"] == "windows":
        la_env = os.environ.get("LOCALAPPDATA", "")
        if la_env:
            candidates.append(Path(la_env) / "Ollama")

    existing: List[Path] = []
    seen = set()
    for c in candidates:
        try:
            if c.exists():
                rp = str(c.resolve())
                if rp not in seen:
                    seen.add(rp)
                    existing.append(c)
        except Exception:
            pass

    # Collapse children whose parent root is already in the list (e.g. ~/.ollama/models under ~/.ollama)
    roots: List[Path] = []
    resolved_existing = [(p, p.resolve()) for p in existing]
    for p, rp in resolved_existing:
        if not any(other_rp != rp and other_rp in rp.parents for _, other_rp in resolved_existing):
            roots.append(p)
    return roots


def uninstall_ollama_component(sys_info: Dict[str, str], installs: List[Dict]) -> None:
    """Stops Ollama and removes binaries, packages, services, and environment overrides (preserves models unless requested)."""
    print("\n==> Removing Ollama (engine, services & env overrides)...")
    stop_ollama(sys_info)
    for item in installs:
        remove_component_installation("ollama", item, sys_info)

    os_name = sys_info["os"]
    if os_name == "linux":
        for unit in (
            Path("/etc/systemd/system/ollama.service.d/override.conf"),
            Path("/etc/systemd/system/ollama.service"),
            Path("/etc/systemd/system/ollama.socket"),
        ):
            if unit.exists():
                run_cmd(["sudo", "rm", "-f", str(unit)], check=False)
        override_dir = Path("/etc/systemd/system/ollama.service.d")
        if override_dir.exists() and not any(override_dir.iterdir()):
            run_cmd(["sudo", "rmdir", str(override_dir)], check=False)
        if shutil.which("systemctl"):
            run_cmd(["sudo", "systemctl", "daemon-reload"], check=False)
        for leftover in (Path("/usr/local/bin/ollama"), Path("/usr/local/lib/ollama")):
            if leftover.exists() or leftover.is_symlink():
                _safe_remove_path(leftover)
    elif os_name == "darwin":
        for k in ("OLLAMA_CONTEXT_LENGTH", "OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE", "OLLAMA_KEEP_ALIVE", "OLLAMA_MAX_LOADED_MODELS", "OLLAMA_NUM_PARALLEL"):
            run_cmd(["launchctl", "unsetenv", k], check=False)
        if Path("/Applications/Ollama.app").exists():
            _safe_remove_path(Path("/Applications/Ollama.app"))
    elif os_name == "windows":
        for k in ("OLLAMA_CONTEXT_LENGTH", "OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE", "OLLAMA_KEEP_ALIVE", "OLLAMA_MAX_LOADED_MODELS", "OLLAMA_VULKAN", "OLLAMA_IGPU_ENABLE", "OLLAMA_NUM_PARALLEL"):
            run_cmd(["powershell", "-NoProfile", "-Command", f"[Environment]::SetEnvironmentVariable('{k}', $null, 'User')"], check=False)
        la_env = os.environ.get("LOCALAPPDATA", "")
        if la_env:
            prog_dir = Path(la_env) / "Programs" / "Ollama"
            if prog_dir.exists():
                _safe_remove_path(prog_dir, require_sudo_if_needed=False)


def uninstall_llamacpp_component(sys_info: Dict[str, str], installs: List[Dict]) -> None:
    """Stops llama-server and removes binaries, packages, and service units (preserves llama-models/ unless requested)."""
    print("\n==> Removing llama.cpp (llama-server binary & background service)...")
    stop_llama_server(sys_info)

    os_name = sys_info["os"]
    if os_name == "linux":
        unit_path = Path.home() / ".config" / "systemd" / "user" / "llama-server.service"
        if unit_path.exists():
            unit_path.unlink(missing_ok=True)
        if shutil.which("systemctl"):
            run_cmd(["systemctl", "--user", "daemon-reload"], check=False)
            run_cmd(["systemctl", "--user", "reset-failed", "llama-server"], check=False)
    elif os_name == "darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.opencode.llama-server.plist"
        if plist.exists():
            plist.unlink(missing_ok=True)
    elif os_name == "windows":
        ps_script = get_llama_models_dir() / "start-llama-server.ps1"
        if ps_script.exists():
            ps_script.unlink(missing_ok=True)

    if LLAMA_LOG_FILE.exists():
        LLAMA_LOG_FILE.unlink(missing_ok=True)

    for item in installs:
        remove_component_installation("llamacpp", item, sys_info)

    # Clean up any leftover bundled user-local llama.cpp artifacts
    if os_name != "windows":
        opt_dir = Path.home() / ".local" / "opt" / "llama.cpp"
        if opt_dir.exists():
            _safe_remove_path(opt_dir)
        for tool in ("llama-server", "llama-cli"):
            tp = Path.home() / ".local" / "bin" / tool
            if tp.exists() or tp.is_symlink():
                _safe_remove_path(tp)
    else:
        la_env = os.environ.get("LOCALAPPDATA", "")
        if la_env:
            lc_dir = Path(la_env) / "llama.cpp"
            if lc_dir.exists():
                _safe_remove_path(lc_dir, require_sudo_if_needed=False)


def uninstall_opencode_cli_component(sys_info: Dict[str, str], installs: List[Dict]) -> None:
    """Removes all detected OpenCode CLI installations."""
    print("\n==> Removing OpenCode CLI...")
    for item in installs:
        remove_component_installation("opencode_cli", item, sys_info)
    oc_home = Path.home() / ".opencode"
    if oc_home.exists():
        _safe_remove_path(oc_home)


def uninstall_opencode_desktop_component(sys_info: Dict[str, str], installs: List[Dict]) -> None:
    """Removes all detected OpenCode Desktop (GUI) installations and desktop entries."""
    print("\n==> Removing OpenCode Desktop (GUI)...")
    for item in installs:
        remove_component_installation("opencode_desktop", item, sys_info)
    if sys_info["os"] == "linux":
        desktop_entry = Path.home() / ".local" / "share" / "applications" / "opencode-desktop.desktop"
        if desktop_entry.exists():
            _safe_remove_path(desktop_entry)


def uninstall_oppi_component(sys_info: Dict[str, str], installs: List[Dict], remove_config: bool = False) -> None:
    """Removes detected Oppi (Pi coding agent CLI) installations and optionally ~/.pi."""
    print("\n==> Removing Oppi CLI (Pi Coding Agent + Hugging Face Oppi)...")
    for item in installs:
        remove_component_installation("oppi", item, sys_info)
    pi_bin_dir = Path.home() / ".pi" / "bin"
    if pi_bin_dir.exists():
        _safe_remove_path(pi_bin_dir)
    if remove_config:
        pi_root = Path.home() / ".pi"
        if pi_root.exists():
            _safe_remove_path(pi_root)


def uninstall_oppi_desktop_component(sys_info: Dict[str, str], installs: List[Dict]) -> None:
    """Removes detected Oppi Desktop GUI (pi-gui) installations and desktop entries."""
    print("\n==> Removing Oppi Desktop GUI (pi-gui)...")
    for item in installs:
        remove_component_installation("oppi_desktop", item, sys_info)
    if sys_info["os"] == "linux":
        desktop_entry = Path.home() / ".local" / "share" / "applications" / "pi-gui.desktop"
        if desktop_entry.exists():
            _safe_remove_path(desktop_entry)


def uninstall_deepseek_harness_component(sys_info: Dict[str, str], installs: List[Dict], remove_config: bool = False) -> None:
    """Removes detected DeepSeek Harness (dsh) CLI installations and optionally ~/.dsh."""
    print("\n==> Removing DeepSeek Harness CLI (dsh — @deepseek-ai/dsh)...")
    for item in installs:
        remove_component_installation("deepseek_harness", item, sys_info)
    if remove_config and DSH_CONFIG_DIR.exists():
        _safe_remove_path(DSH_CONFIG_DIR)


def uninstall_deepseek_desktop_component(sys_info: Dict[str, str], installs: List[Dict]) -> None:
    """Removes detected DeepSeek Harness Desktop GUI installations and launchers."""
    print("\n==> Removing DeepSeek Harness Desktop (GUI)...")
    for item in installs:
        remove_component_installation("deepseek_desktop", item, sys_info)
    if sys_info["os"] == "linux":
        desktop_entry = Path.home() / ".local" / "share" / "applications" / "deepseek-harness-desktop.desktop"
        if desktop_entry.exists():
            _safe_remove_path(desktop_entry)


def remove_ollama_model_stores(sys_info: Dict[str, str]) -> None:
    """Deletes all Ollama model stores (blobs & manifests) safely."""
    print("\n==> Removing Ollama model stores & downloaded weights...")
    stop_ollama(sys_info)
    roots = _get_all_ollama_storage_roots(sys_info)
    if not roots:
        print("  No Ollama model directories found.")
        return
    for root in roots:
        sz = _dir_size_bytes(root)
        print(f"  Deleting {root} ({_format_bytes(sz)})...")
        _safe_remove_path(root)


def remove_llama_models_dir() -> None:
    """Deletes llama-models/ (symlinks, hardlinks, standalone GGUFs) and any leftover temp download folders."""
    mdir = get_llama_models_dir()
    print(f"\n==> Removing {mdir}...")
    if mdir.exists():
        sz = _dir_size_bytes(mdir, count_symlinks=False)
        print(f"  Deleting {mdir} ({_format_bytes(sz)} standalone data + symlinks)...")
        _safe_remove_path(mdir)
    else:
        print(f"  {mdir} does not exist.")

    # Also clean any interrupted HF download staging dirs (persistent cache + legacy /tmp)
    for stage_root in (get_download_staging_dir(), Path(tempfile.gettempdir())):
        if not stage_root.exists():
            continue
        for dl_dir in stage_root.glob("dl-*"):
            if dl_dir.is_dir() and any(dl_dir.glob("*.gguf")):
                print(f"  Cleaning interrupted download temp dir: {dl_dir}")
                _safe_remove_path(dl_dir, require_sudo_if_needed=False)
    staging = get_download_staging_dir()
    if staging.exists() and not any(staging.iterdir()):
        staging.rmdir()


def remove_opencode_configs_and_cache(
    sys_info: Dict[str, str],
    state: Dict,
    default_ctx: int = 32768,
    default_kv: str = "q8_0",
) -> None:
    """Removes OpenCode config, backups, sessions, cache, auto-unload watcher, and Stack Manager state."""
    print("\n==> Removing OpenCode configs, caches, auto-unload watcher & Stack Manager state...")
    stop_and_remove_opencode_reaper(sys_info, delete_files=True)
    for d in _get_opencode_data_dirs(sys_info):
        if d.exists():
            print(f"  Deleting {d} ({_format_bytes(_dir_size_bytes(d))})...")
            _safe_remove_path(d)
    if STATE_FILE.exists():
        STATE_FILE.unlink(missing_ok=True)
    # Reset in-memory state to hardware-matched clean defaults (do not recreate .stack_manager.json)
    state.clear()
    state.update({
        "backend": "both",
        "default_provider": "ollama",
        "harnesses": ["opencode"],
        "ui": "both",
        "ctx_size": default_ctx,
        "kv_type": default_kv,
        "local_only": False,
        "auto_unload_on_exit": True,
        "ollama_keep_alive": DEFAULT_OLLAMA_KEEP_ALIVE,
    })


def menu_remove_specific_models(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> None:
    """Lets the user delete individual downloaded Ollama models or standalone llama-models folders."""
    ol_models = get_installed_ollama_models()
    mdir = get_llama_models_dir()
    standalone_lc: List[Path] = []
    if mdir.exists():
        for entry in sorted(mdir.iterdir()):
            if entry.is_dir():
                ggufs = list(entry.glob("*.gguf"))
                if ggufs and any(not f.is_symlink() for f in ggufs):
                    standalone_lc.append(entry)

    items: List[Tuple[str, str, object]] = []
    for m in ol_models:
        items.append(("ollama", f"[Ollama] {m}", m))
    for d in standalone_lc:
        sz = _format_bytes(_dir_size_bytes(d))
        items.append(("llamacpp", f"[llama-models] {d.name} ({sz})", d))

    if not items:
        print("\n  No downloaded models found to remove.")
        return

    print("\n--- Remove Specific Downloaded Models ---")
    for idx, (_, label, _) in enumerate(items, 1):
        print(f"  {idx:2d}) {label}")
    sel = input("\n  Enter number(s) to delete (e.g. 1,3), 'all', or Enter to cancel: ").strip().lower()
    if not sel:
        return

    if sel == "all":
        chosen = items
    else:
        chosen = []
        for part in sel.split(","):
            if part.strip().isdigit() and 1 <= int(part.strip()) <= len(items):
                chosen.append(items[int(part.strip()) - 1])
    if not chosen:
        return

    print("\n  Models selected for permanent deletion:")
    for _, label, _ in chosen:
        print(f"    - {label}")
    if not prompt_yes_no("  Permanently delete the selected model(s)?", default=False):
        print("  Cancelled.")
        return

    ol_removed = False
    for kind, _, target in chosen:
        if kind == "ollama":
            ensure_ollama_running(sys_info)
            run_cmd(["ollama", "rm", str(target)], check=False)
            ol_removed = True
        elif kind == "llamacpp":
            _safe_remove_path(target)

    backend = state.get("backend", "both")
    hw_rec = recommend_hardware_defaults(get_ram_gb(), gpu_vendor, hw_profile)
    installs = detect_component_installs(sys_info)
    if backend in ("llamacpp", "both") or ol_removed:
        sync_shared_models_between_engines(backend)
        if installs["llamacpp"] and llama_server_up():
            configure_and_start_llama_server(
                sys_info,
                installs["llamacpp"],
                ctx_size=state.get("ctx_size", hw_rec["ctx_size"]),
                kv_type=state.get("kv_type", hw_rec["kv_type"]),
                gpu_vendor=gpu_vendor,
                hw_profile=hw_profile,
            )
    if (
        (OPENCODE_CONFIG_DIR / "opencode.json").exists()
        or (PI_CONFIG_DIR / "models.json").exists()
        or (DSH_CONFIG_DIR / "cordis.patch.yml").exists()
    ):
        sync_all_harness_configs(
            sys_info,
            state,
            backend=backend,
            ctx_limit=state.get("ctx_size", hw_rec["ctx_size"]),
            local_only=state.get("local_only", False),
            default_provider=state.get("default_provider", "ollama"),
            fallback_model=hw_rec["default_fallback_model"],
        )
    print("  Selected model(s) removed.")


def menu_uninstall_stack(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    state: Dict,
    hw_profile: Optional[Dict] = None,
) -> None:
    """Provides full AI stack wipe (including models) AND a selective component removal menu."""
    hw_rec = recommend_hardware_defaults(get_ram_gb(), gpu_vendor, hw_profile)
    while True:
        installs = detect_component_installs(sys_info)
        ol_roots = _get_all_ollama_storage_roots(sys_info)
        ol_models_bytes = sum(_dir_size_bytes(r) for r in ol_roots)
        ol_models_list = get_installed_ollama_models()
        mdir = get_llama_models_dir()
        lc_bytes = _dir_size_bytes(mdir, count_symlinks=False)
        lc_dirs = [d for d in mdir.iterdir() if d.is_dir()] if mdir.exists() else []
        oc_data_dirs = [d for d in _get_opencode_data_dirs(sys_info) if d.exists()]
        oc_data_bytes = sum(_dir_size_bytes(d) for d in oc_data_dirs)
        pi_root = Path.home() / ".pi"
        pi_bytes = _dir_size_bytes(pi_root) if pi_root.exists() else 0
        dsh_bytes = _dir_size_bytes(DSH_CONFIG_DIR) if DSH_CONFIG_DIR.exists() else 0
        has_ttm = (sys_info["os"] == "linux" and gpu_vendor == "amd" and _has_linux_amd_ttm_tweaks())

        def _fmt_list(lst: List[Dict]) -> str:
            if not lst:
                return "Not installed"
            return ", ".join(f"{x['path']} [{x['source']}]" for x in lst)

        print("\n" + "=" * 80)
        print("  Uninstall / Remove AI Stack (Full Wipe OR Selective Components)")
        print("=" * 80)
        print("  Detected Components & Storage:")
        print(f"    - OpenCode CLI     : {_fmt_list(installs['opencode_cli'])}")
        print(f"    - OpenCode Desktop : {_fmt_list(installs['opencode_desktop'])}")
        print(f"    - Oppi CLI (Pi)    : {_fmt_list(installs['oppi'])} (config: {_format_bytes(pi_bytes)})")
        print(f"    - Oppi Desktop GUI : {_fmt_list(installs['oppi_desktop'])}")
        print(f"    - DeepSeek CLI     : {_fmt_list(installs['deepseek_harness'])} (config: {_format_bytes(dsh_bytes)})")
        print(f"    - DeepSeek GUI     : {_fmt_list(installs['deepseek_desktop'])}")
        print(f"    - Ollama           : {_fmt_list(installs['ollama'])}")
        print(f"    - llama.cpp        : {_fmt_list(installs['llamacpp'])}")
        print(f"    - Ollama Models    : {len(ol_roots)} dir(s), {_format_bytes(ol_models_bytes)} ({len(ol_models_list)} model(s))")
        print(f"    - llama-models/    : {mdir if mdir.exists() else '(none)'} ({_format_bytes(lc_bytes)}, {len(lc_dirs)} folder(s))")
        print(f"    - OpenCode Config  : {len(oc_data_dirs)} dir(s), {_format_bytes(oc_data_bytes)}")
        if sys_info["os"] == "linux" and gpu_vendor == "amd":
            print(f"    - AMD TTM Tweaks   : {'Configured (/etc/modprobe.d or bootloader)' if has_ttm else 'Not configured'}")
        print("-" * 80)
        print("  1) FULLY REMOVE ENTIRE AI STACK (all engines, OpenCode/Oppi/dsh, configs & ALL models)")
        print("  2) Choose specific components to remove (selective checklist)")
        print("  3) Remove specific downloaded models only (keep engines & harnesses)")
        print("  0) Back")
        print("=" * 80)

        ch = input("Select [0-3]: ").strip()
        if ch == "0":
            return

        elif ch == "1":
            total_model_bytes = ol_models_bytes + lc_bytes
            print("\n  [WARNING] FULL REMOVAL will permanently stop and delete:")
            print("    - OpenCode CLI & OpenCode Desktop (GUI)")
            print("    - Oppi CLI (Pi Coding Agent), Oppi Desktop GUI (pi-gui) & ~/.pi config")
            print("    - DeepSeek Harness CLI (dsh), DeepSeek Desktop GUI & ~/.dsh config")
            print("    - Ollama engine, system services & environment overrides")
            print("    - llama.cpp (llama-server / llama-cli) & background services")
            print(f"    - ALL downloaded AI models ({_format_bytes(total_model_bytes)} across Ollama stores + {mdir})")
            print(f"    - ALL OpenCode configs, sessions, caches & Stack Manager state ({_format_bytes(oc_data_bytes)})")
            revert_ttm = False
            if has_ttm:
                revert_ttm = prompt_yes_no("  Also revert Linux AMD GPU TTM memory tweaks (/etc/modprobe.d + bootloader)?", default=True)
                if revert_ttm:
                    print("    - Linux AMD GPU TTM modprobe/bootloader tweaks (will restore kernel defaults)")

            confirm = input("\n  Type 'REMOVE ALL' to permanently delete the entire AI stack (or Enter to cancel): ").strip()
            if confirm != "REMOVE ALL":
                print("  Full removal cancelled.")
                continue

            uninstall_llamacpp_component(sys_info, installs["llamacpp"])
            uninstall_ollama_component(sys_info, installs["ollama"])
            uninstall_opencode_cli_component(sys_info, installs["opencode_cli"])
            uninstall_opencode_desktop_component(sys_info, installs["opencode_desktop"])
            uninstall_oppi_desktop_component(sys_info, installs["oppi_desktop"])
            uninstall_oppi_component(sys_info, installs["oppi"], remove_config=True)
            uninstall_deepseek_desktop_component(sys_info, installs["deepseek_desktop"])
            uninstall_deepseek_harness_component(sys_info, installs["deepseek_harness"], remove_config=True)
            remove_ollama_model_stores(sys_info)
            remove_llama_models_dir()
            remove_opencode_configs_and_cache(sys_info, state, default_ctx=hw_rec["ctx_size"], default_kv=hw_rec["kv_type"])
            if revert_ttm:
                revert_linux_amd_ttm_config()

            print("\n  Full AI stack removal complete! Your system is clean.")
            return

        elif ch == "2":
            options: List[Tuple[str, str]] = [
                ("opencode_cli", f"OpenCode CLI ({'installed' if installs['opencode_cli'] else 'not found'})"),
                ("opencode_desktop", f"OpenCode Desktop GUI ({'installed' if installs['opencode_desktop'] else 'not found'})"),
                ("oppi", f"Oppi CLI / Pi coding agent ({'installed' if installs['oppi'] else 'not found'}, config {_format_bytes(pi_bytes)})"),
                ("oppi_desktop", f"Oppi Desktop GUI / pi-gui ({'installed' if installs['oppi_desktop'] else 'not found'})"),
                ("deepseek_harness", f"DeepSeek Harness CLI / dsh ({'installed' if installs['deepseek_harness'] else 'not found'}, config {_format_bytes(dsh_bytes)})"),
                ("deepseek_desktop", f"DeepSeek Harness Desktop GUI ({'installed' if installs['deepseek_desktop'] else 'not found'})"),
                ("ollama", f"Ollama engine & service ({'installed' if installs['ollama'] else 'not found'})"),
                ("llamacpp", f"llama.cpp / llama-server & service ({'installed' if installs['llamacpp'] else 'not found'})"),
                ("ollama_models", f"Ollama downloaded models ({_format_bytes(ol_models_bytes)}, {len(ol_models_list)} model(s))"),
                ("llama_models", f"llama-models/ directory ({_format_bytes(lc_bytes)}, {len(lc_dirs)} folder(s))"),
                ("opencode_config", f"OpenCode config, sessions, cache & manager state ({_format_bytes(oc_data_bytes)})"),
            ]
            if sys_info["os"] == "linux" and gpu_vendor == "amd":
                options.append(("amd_ttm", f"Linux AMD GPU TTM memory tweaks ({'configured' if has_ttm else 'not found'})"))

            print("\n--- Select Components to Remove ---")
            for idx, (_, label) in enumerate(options, 1):
                print(f"  {idx}) {label}")
            sel = input("\n  Enter numbers to remove (e.g. 2,4,6), 'all', or Enter to cancel: ").strip().lower()
            if not sel:
                continue

            if sel == "all":
                selected_keys = [k for k, _ in options]
            else:
                selected_keys = []
                for part in sel.split(","):
                    if part.strip().isdigit() and 1 <= int(part.strip()) <= len(options):
                        k = options[int(part.strip()) - 1][0]
                        if k not in selected_keys:
                            selected_keys.append(k)
            if not selected_keys:
                continue

            # Warn if removing Ollama models while keeping llama.cpp (shared symlinks!)
            if "ollama_models" in selected_keys and "llama_models" not in selected_keys and mdir.exists():
                has_symlinks = any(f.is_symlink() for f in mdir.rglob("*.gguf"))
                if has_symlinks:
                    print("\n  [NOTE] Some models in llama-models/ are zero-copy symlinks into Ollama blobs.")
                    print("         Deleting Ollama models will make those symlinks dangling (they will be auto-cleaned).")

            print("\n  Selected for removal:")
            opt_map = dict(options)
            for k in selected_keys:
                print(f"    - {opt_map[k]}")
            if not prompt_yes_no("  Proceed with removing the selected component(s)?", default=False):
                print("  Cancelled.")
                continue

            if "llamacpp" in selected_keys:
                uninstall_llamacpp_component(sys_info, installs["llamacpp"])
            if "ollama" in selected_keys:
                uninstall_ollama_component(sys_info, installs["ollama"])
            if "opencode_cli" in selected_keys:
                uninstall_opencode_cli_component(sys_info, installs["opencode_cli"])
            if "opencode_desktop" in selected_keys:
                uninstall_opencode_desktop_component(sys_info, installs["opencode_desktop"])
            if "oppi_desktop" in selected_keys:
                uninstall_oppi_desktop_component(sys_info, installs["oppi_desktop"])
            if "oppi" in selected_keys:
                rm_pi_cfg = ("oppi_desktop" in selected_keys or not installs["oppi_desktop"])
                uninstall_oppi_component(sys_info, installs["oppi"], remove_config=rm_pi_cfg)
            if "deepseek_desktop" in selected_keys:
                uninstall_deepseek_desktop_component(sys_info, installs["deepseek_desktop"])
            if "deepseek_harness" in selected_keys:
                rm_dsh_cfg = ("deepseek_desktop" in selected_keys or not installs["deepseek_desktop"])
                uninstall_deepseek_harness_component(sys_info, installs["deepseek_harness"], remove_config=rm_dsh_cfg)
            if "ollama_models" in selected_keys:
                remove_ollama_model_stores(sys_info)
            if "llama_models" in selected_keys:
                remove_llama_models_dir()
            if "opencode_config" in selected_keys:
                remove_opencode_configs_and_cache(sys_info, state, default_ctx=hw_rec["ctx_size"], default_kv=hw_rec["kv_type"])
            if "amd_ttm" in selected_keys:
                revert_linux_amd_ttm_config()

            # Post-removal reconciliation so remaining components stay consistent & working
            if "opencode_config" not in selected_keys:
                remaining = detect_component_installs(sys_info)
                has_ol = bool(remaining["ollama"])
                has_lc = bool(remaining["llamacpp"])
                rem_harnesses: List[str] = []
                if remaining["opencode_cli"] or remaining["opencode_desktop"]:
                    rem_harnesses.append("opencode")
                if remaining["oppi"] or remaining["oppi_desktop"]:
                    rem_harnesses.append("oppi")
                if remaining["deepseek_harness"] or remaining["deepseek_desktop"]:
                    rem_harnesses.append("deepseek_harness")
                has_any_harness = bool(rem_harnesses)

                if ("ollama_models" in selected_keys or "ollama" in selected_keys) and has_lc and "llama_models" not in selected_keys:
                    sync_shared_models_between_engines("llamacpp")
                    if llama_server_up():
                        configure_and_start_llama_server(
                            sys_info,
                            remaining["llamacpp"],
                            ctx_size=state.get("ctx_size", hw_rec["ctx_size"]),
                            kv_type=state.get("kv_type", hw_rec["kv_type"]),
                            gpu_vendor=gpu_vendor,
                            hw_profile=hw_profile,
                        )

                if has_any_harness and (has_ol or has_lc):
                    new_backend = "both" if (has_ol and has_lc and state.get("backend") == "both") else ("ollama" if has_ol and not has_lc else ("llamacpp" if has_lc and not has_ol else state.get("backend", "both")))
                    new_dp = state.get("default_provider", "ollama")
                    if new_backend == "ollama":
                        new_dp = "ollama"
                    elif new_backend == "llamacpp":
                        new_dp = "llama.cpp"
                    state["backend"] = new_backend
                    state["default_provider"] = new_dp
                    state["harnesses"] = rem_harnesses
                    save_state(state)
                    sync_all_harness_configs(
                        sys_info,
                        state,
                        backend=new_backend,
                        ctx_limit=state.get("ctx_size", hw_rec["ctx_size"]),
                        local_only=state.get("local_only", False),
                        default_provider=new_dp,
                        fallback_model=hw_rec["default_fallback_model"],
                    )

                if not has_any_harness or (not has_ol and not has_lc):
                    stop_and_remove_opencode_reaper(sys_info, delete_files=True)

            print("\n  Selected component removal complete!")

        elif ch == "3":
            menu_remove_specific_models(sys_info, gpu_vendor, state, hw_profile=hw_profile)


def _build_status_payload(
    sys_info: Dict[str, str],
    ram_gb: float,
    gpu_vendor: str,
    hw_profile: Dict,
    hw_rec: Dict,
    installs: Dict[str, List[Dict]],
    state: Dict,
) -> Dict:
    """Builds a structured, sanitized status & hardware snapshot (no secrets/API keys)."""
    tier, tier_desc = get_pc_capability_summary(ram_gb, gpu_vendor, hw_profile)
    ol_up = ollama_api_up()
    lc_up = llama_server_up()
    reaper_up = opencode_reaper_running(sys_info)
    loaded_ol = [m.get("name", "") for m in get_loaded_ollama_models() if m.get("name")] if ol_up else []
    loaded_lc = get_loaded_llamacpp_models() if lc_up else []

    def _inst_summary(key: str) -> List[Dict[str, str]]:
        return [{"path": str(x["path"]), "source": str(x["source"])} for x in installs.get(key, [])]

    return {
        "app_version": APP_VERSION,
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "system": dict(sys_info),
        "hardware": {
            "ram_gb": ram_gb,
            "free_disk_gb": get_free_disk_gb(),
            "gpu_vendor": gpu_vendor,
            "gpu_name": hw_profile.get("gpu_name", ""),
            "gpu_label": hw_profile.get("gpu_label", ""),
            "gpu_count": hw_profile.get("gpu_count", 0),
            "all_gpus": hw_profile.get("all_gpus", []),
            "vram_gb": hw_profile.get("vram_gb", 0.0),
            "is_unified": hw_profile.get("is_unified", False),
            "physical_cores": hw_profile.get("physical_cores", 0),
            "cpu_threads": hw_profile.get("cpu_threads", 0),
            "accel_backend": hw_profile.get("accel_backend", ""),
            "has_cuda": hw_profile.get("has_cuda", False),
            "cuda_version": list(hw_profile["cuda_version"]) if hw_profile.get("cuda_version") else None,
            "has_rocm": hw_profile.get("has_rocm", False),
            "has_sycl": hw_profile.get("has_sycl", False),
            "has_vulkan": hw_profile.get("has_vulkan", False),
            "has_metal": hw_profile.get("has_metal", False),
            "driver_warning": hw_profile.get("driver_warning", ""),
            "rating": tier,
            "rating_description": tier_desc,
        },
        "recommended_defaults": {
            "ctx_size": hw_rec["ctx_size"],
            "safe_ctx_size": hw_rec["safe_ctx_size"],
            "kv_type": hw_rec["kv_type"],
            "flash_attn": hw_rec["flash_attn"],
        },
        "state": {
            "experience_mode": state.get("experience_mode", "standard"),
            "backend": state.get("backend", "both"),
            "default_provider": state.get("default_provider", "ollama"),
            "harnesses": state.get("harnesses", ["opencode"]),
            "ui": state.get("ui", "both"),
            "harness_ui": state.get("harness_ui", {}),
            "ctx_size": state.get("ctx_size", hw_rec["ctx_size"]),
            "kv_type": state.get("kv_type", hw_rec["kv_type"]),
            "local_only": state.get("local_only", False),
            "auto_unload_on_exit": state.get("auto_unload_on_exit", True),
            "ollama_keep_alive": state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE),
        },
        "components": {k: _inst_summary(k) for k in installs},
        "services": {
            "ollama_running": ol_up,
            "llama_server_running": lc_up,
            "llama_server_rss_mib": round(_get_llama_server_total_rss_mib(), 1),
            "auto_unload_active": reaper_up,
            "loaded_ollama_models": loaded_ol,
            "loaded_llamacpp_models": loaded_lc,
        },
        "configs": {
            "opencode_json_exists": (OPENCODE_CONFIG_DIR / "opencode.json").exists(),
            "oppi_models_json_exists": (PI_CONFIG_DIR / "models.json").exists(),
            "oppi_extension_configured": is_oppi_extension_configured(),
            "deepseek_patch_exists": (DSH_CONFIG_DIR / "cordis.patch.yml").exists(),
            "llama_models_dir": str(get_llama_models_dir()),
            "download_staging_dir": str(get_download_staging_dir()),
        },
    }


def export_diagnostics_report(
    sys_info: Dict[str, str],
    ram_gb: float,
    gpu_vendor: str,
    hw_profile: Dict,
    hw_rec: Dict,
    installs: Dict[str, List[Dict]],
    state: Dict,
    dest_path: Optional[Path] = None,
) -> Path:
    """Exports a sanitized JSON diagnostics report for support/troubleshooting (contains zero secrets)."""
    payload = _build_status_payload(sys_info, ram_gb, gpu_vendor, hw_profile, hw_rec, installs, state)
    if dest_path is None:
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        dest_path = OPENCODE_CONFIG_DIR / f"diagnostics-report-{ts}.json"
    _atomic_write_text(dest_path, json.dumps(payload, indent=2) + "\n")
    return dest_path


def menu_switch_experience_mode(state: Dict) -> str:
    """Lets any user switch between Beginner, Standard (Developer), and Expert views at any time."""
    cur = normalize_experience_mode(state.get("experience_mode", "standard"))
    print("\n" + "=" * 78)
    print(f"  {ui_bold('Choose Interface Expertise Level')} (Current: {ui_cyan(EXPERIENCE_MODE_LABELS[cur])})")
    print("=" * 78)
    print(f"  1) {ui_green('Beginner')} — Calm, jargon-free dashboard with 6 simple everyday actions")
    print(f"  2) {ui_cyan('Standard')} — Balanced developer dashboard with all 9 tools (Default)")
    print(f"  3) {ui_yellow('Expert')}   — Full telemetry (binary paths, multi-GPU list, RSS MiB, config paths & report export)")
    print("  0) Keep current")
    ch = input("  Choose [1-3, 0]: ").strip()
    mapping = {"1": "beginner", "2": "standard", "3": "expert"}
    if ch in mapping:
        state["experience_mode"] = mapping[ch]
        save_state(state)
        print(f"  Switched interface mode to: {EXPERIENCE_MODE_LABELS[mapping[ch]]}")
        return mapping[ch]
    return cur


def run_unattended_stack_update(
    sys_info: Dict[str, str],
    gpu_vendor: str,
    state: Dict,
    hw_profile: Dict,
    hw_rec: Dict,
) -> None:
    """Updates all installed engines and harnesses in-place and resyncs configs (used by `--update`)."""
    installs = detect_component_installs(sys_info)
    backend = state.get("backend", "both")
    ctx_size = state.get("ctx_size", hw_rec["ctx_size"])
    kv_type = state.get("kv_type", hw_rec["kv_type"])
    default_provider = state.get("default_provider", "ollama")
    ollama_keep_alive = state.get("ollama_keep_alive", DEFAULT_OLLAMA_KEEP_ALIVE)

    if installs["ollama"] or backend in ("ollama", "both"):
        install_or_update_ollama(
            sys_info, gpu_vendor, installs["ollama"],
            ctx_size=ctx_size, kv_type=kv_type, keep_alive=ollama_keep_alive, hw_profile=hw_profile,
        )
    if installs["llamacpp"] or backend in ("llamacpp", "both"):
        install_or_update_llamacpp(sys_info, gpu_vendor, installs["llamacpp"], hw_profile=hw_profile)
        sync_shared_models_between_engines(backend)
        if backend in ("llamacpp", "both"):
            configure_and_start_llama_server(
                sys_info, detect_component_installs(sys_info)["llamacpp"],
                ctx_size=ctx_size, kv_type=kv_type, gpu_vendor=gpu_vendor, hw_profile=hw_profile,
            )
    if installs["opencode_cli"]:
        install_or_update_opencode_cli(sys_info, installs["opencode_cli"])
    if installs["opencode_desktop"]:
        install_or_update_opencode_desktop(sys_info, installs["opencode_desktop"])
    if installs["oppi"]:
        install_or_update_oppi(sys_info, installs["oppi"])
    if installs["oppi_desktop"]:
        install_or_update_oppi_desktop(sys_info, installs["oppi_desktop"])
    if installs["deepseek_harness"]:
        install_or_update_deepseek_harness(sys_info, installs["deepseek_harness"])
    if installs["deepseek_desktop"]:
        install_or_update_deepseek_desktop(sys_info, installs["deepseek_desktop"])
    sync_all_harness_configs(
        sys_info,
        state,
        backend=backend,
        ctx_limit=ctx_size,
        local_only=state.get("local_only", False),
        default_provider=default_provider,
        fallback_model=hw_rec["default_fallback_model"],
    )
    if state.get("auto_unload_on_exit", True):
        install_and_start_opencode_reaper(sys_info)
    print("\nAll installed stack components updated and synced!")


# ==============================================================================
# CLI Argument Parsing & Main Loop
# ==============================================================================

def parse_cli_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ai_stack_manager.py",
        description="User-friendly, hardware-adaptive Local AI Coding Stack Manager (OpenCode, Oppi & DeepSeek Harness + Ollama / llama.cpp).",
    )
    parser.add_argument("--version", action="version", version=f"AI Coding Stack Manager {APP_VERSION}")
    parser.add_argument(
        "--mode",
        type=str,
        default="",
        choices=["beginner", "standard", "expert"],
        help="Set interactive dashboard expertise level: beginner, standard, or expert",
    )
    parser.add_argument("--express", action="store_true", help="Jump straight into 1-Click Express Setup (recommended for beginners)")
    parser.add_argument(
        "--harnesses",
        type=str,
        default="",
        help="Comma-separated harnesses for setup: opencode, oppi, deepseek (or 'all'), e.g. --harnesses opencode,oppi,deepseek",
    )
    parser.add_argument(
        "--ui",
        type=str,
        default="",
        help="Interface mode for selected harnesses: both (GUI + CLI), gui (Desktop App only), or cli (Terminal only)",
    )
    parser.add_argument(
        "--backend",
        type=str,
        default="",
        choices=["ollama", "llamacpp", "both"],
        help="Engine backend override for Express/automated setup: ollama, llamacpp, or both",
    )
    parser.add_argument("--ctx", type=int, default=0, help="Context length override in tokens (e.g. 32768, 65536)")
    parser.add_argument("--kv", type=str, default="", choices=["q8_0", "f16", "q4_0"], help="KV cache type override (q8_0, f16, q4_0)")
    parser.add_argument("--no-models", action="store_true", help="Skip downloading starter AI models during Express setup")
    parser.add_argument(
        "--no-remote-installers",
        action="store_true",
        help="Block remote `curl | sh` installer scripts (use native package managers / verified archives only)",
    )
    parser.add_argument("-y", "--yes", action="store_true", help="Non-interactive mode: auto-accept default confirmations")
    parser.add_argument("--dry-run", action="store_true", help="Preview detected hardware & setup plan without modifying anything")
    parser.add_argument("--status", action="store_true", help="Print a quick hardware & AI stack status summary and exit")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output for --status or --dry-run")
    parser.add_argument("--sync", action="store_true", help="Re-link shared models & resync all harness configs and exit")
    parser.add_argument("--unload", action="store_true", help="Unload all loaded models from GPU/RAM immediately and exit")
    parser.add_argument("--update", action="store_true", help="Update all installed components in-place and exit")
    parser.add_argument("--doctor", action="store_true", help="Run connection diagnostics & automatic repair immediately")
    parser.add_argument("--start", action="store_true", help="Start configured AI engines and exit")
    parser.add_argument("--stop", action="store_true", help="Stop running AI engines to free memory and exit")
    parser.add_argument(
        "--export-report",
        nargs="?",
        const="__AUTO__",
        default="",
        metavar="PATH",
        help="Export a sanitized JSON diagnostics report for support/debugging and exit",
    )
    return parser.parse_args(argv)


def _print_quick_status(
    sys_info: Dict[str, str],
    ram_gb: float,
    gpu_vendor: str,
    hw_profile: Dict,
    hw_rec: Dict,
    installs: Dict[str, List[Dict]],
    state: Dict,
    as_json: bool = False,
) -> None:
    if as_json:
        payload = _build_status_payload(sys_info, ram_gb, gpu_vendor, hw_profile, hw_rec, installs, state)
        print(json.dumps(payload, indent=2))
        return
    tier, tier_desc = get_pc_capability_summary(ram_gb, gpu_vendor, hw_profile)
    ol_up = ollama_api_up()
    lc_up = llama_server_up()
    reaper_up = opencode_reaper_running(sys_info)
    oppi_status = (
        "Installed (+ HF Oppi)" if (installs["oppi"] and is_oppi_extension_configured())
        else ("Installed (Pi only)" if installs["oppi"] else "Not installed")
    )
    print(f"\n{ui_bold('AI Coding Stack Manager')} v{APP_VERSION}")
    print(f"  PC Hardware : {sys_info['os']} ({sys_info['distro']}, {sys_info['arch']}) | {hw_profile['gpu_label']}")
    print(f"  Memory/Disk : {ram_gb} GiB RAM | {hw_profile['physical_cores']}C/{hw_profile['cpu_threads']}T CPU | {get_free_disk_gb()} GiB free disk")
    print(f"  PC Rating   : {ui_cyan(tier)} — {tier_desc}")
    print(f"  Recommended : ctx={hw_rec['ctx_size']:,}, kv={hw_rec['kv_type']}, accel={hw_profile['accel_backend']}")
    print(f"  OpenCode    : CLI: {'Installed' if installs['opencode_cli'] else 'Not installed'} | Desktop GUI: {'Installed' if installs['opencode_desktop'] else 'Not installed'}")
    print(f"  Oppi (Pi)   : CLI: {oppi_status} | Desktop GUI (pi-gui): {'Installed' if installs['oppi_desktop'] else 'Not installed'}")
    print(f"  DeepSeek    : CLI (dsh): {'Installed' if installs['deepseek_harness'] else 'Not installed'} | Desktop GUI: {'Installed' if installs['deepseek_desktop'] else 'Not installed'}")
    print(f"  Ollama      : {'Running' if ol_up else ('Stopped' if installs['ollama'] else 'Not installed')}")
    print(f"  llama.cpp   : {'Running' if lc_up else ('Stopped' if installs['llamacpp'] else 'Not installed')}")
    print(f"  Auto-Unload : {'Active' if reaper_up else 'Inactive'}")
    if hw_profile.get("driver_warning"):
        print(f"  Driver Note : {hw_profile['driver_warning']}")


def main(argv: Optional[List[str]] = None) -> None:
    global _AUTO_YES, _NO_REMOTE_INSTALLERS
    args = parse_cli_args(argv)
    _AUTO_YES = bool(args.yes)
    _NO_REMOTE_INSTALLERS = bool(args.no_remote_installers)
    sys_info = detect_os()
    ram_gb = get_ram_gb()
    gpu_vendor = detect_gpu_vendor(sys_info)
    hw_profile = detect_hardware_profile(sys_info, ram_gb, gpu_vendor)
    hw_rec = recommend_hardware_defaults(ram_gb, gpu_vendor, hw_profile)
    state = load_state(default_ctx=hw_rec["ctx_size"], default_kv=hw_rec["kv_type"])
    if args.mode:
        state["experience_mode"] = normalize_experience_mode(args.mode)
        if STATE_FILE.exists():
            save_state(state)
    cli_harnesses = normalize_harnesses(args.harnesses) if args.harnesses else None
    cli_ui = normalize_ui_mode(args.ui) if args.ui else None
    cli_backend = args.backend or None
    cli_ctx = args.ctx if args.ctx >= 2048 else None
    cli_kv = args.kv or None

    if args.status:
        installs = detect_component_installs(sys_info)
        _print_quick_status(sys_info, ram_gb, gpu_vendor, hw_profile, hw_rec, installs, state, as_json=args.json)
        return
    if args.export_report:
        installs = detect_component_installs(sys_info)
        dest = None if args.export_report == "__AUTO__" else Path(args.export_report).expanduser()
        out_p = export_diagnostics_report(sys_info, ram_gb, gpu_vendor, hw_profile, hw_rec, installs, state, dest_path=dest)
        print(f"Diagnostics report written to: {out_p}")
        return
    if args.start:
        installs = detect_component_installs(sys_info)
        backend = state.get("backend", "both")
        if backend in ("ollama", "both") and installs["ollama"]:
            ensure_ollama_running(sys_info)
        if backend in ("llamacpp", "both") and installs["llamacpp"]:
            configure_and_start_llama_server(
                sys_info, installs["llamacpp"],
                ctx_size=state.get("ctx_size", hw_rec["ctx_size"]),
                kv_type=state.get("kv_type", hw_rec["kv_type"]),
                gpu_vendor=gpu_vendor, hw_profile=hw_profile,
            )
        print("AI engines started.")
        return
    if args.stop:
        stop_llama_server(sys_info)
        stop_ollama(sys_info)
        print("AI engines stopped.")
        return
    if args.unload:
        installs = detect_component_installs(sys_info)
        unload_all_loaded_models(sys_info, gpu_vendor, installs, state, hw_profile=hw_profile)
        return
    if args.sync:
        installs = detect_component_installs(sys_info)
        backend = state.get("backend", "both")
        if backend in ("ollama", "both") and installs["ollama"] and not ollama_api_up():
            ensure_ollama_running(sys_info)
        sync_shared_models_between_engines(backend)
        if backend in ("llamacpp", "both") and installs["llamacpp"]:
            configure_and_start_llama_server(
                sys_info, installs["llamacpp"],
                ctx_size=state.get("ctx_size", hw_rec["ctx_size"]),
                kv_type=state.get("kv_type", hw_rec["kv_type"]),
                gpu_vendor=gpu_vendor, hw_profile=hw_profile,
            )
        sync_all_harness_configs(
            sys_info, state, backend=backend,
            ctx_limit=state.get("ctx_size", hw_rec["ctx_size"]),
            local_only=state.get("local_only", False),
            default_provider=state.get("default_provider", "ollama"),
            fallback_model=hw_rec["default_fallback_model"],
        )
        return
    if args.update:
        run_unattended_stack_update(sys_info, gpu_vendor, state, hw_profile, hw_rec)
        return
    if args.doctor:
        installs = detect_component_installs(sys_info)
        diagnose_and_repair_connection(sys_info, gpu_vendor, installs, state, hw_profile=hw_profile)
        return
    if args.express or args.dry_run:
        menu_install_stack(
            sys_info, ram_gb, gpu_vendor, state,
            hw_profile=hw_profile, express_mode=True, cli_harnesses=cli_harnesses, cli_ui=cli_ui,
            cli_backend=cli_backend, cli_ctx=cli_ctx, cli_kv=cli_kv,
            no_models=args.no_models, dry_run=args.dry_run, as_json=args.json,
        )
        return

    cur_fp = get_hardware_fingerprint(sys_info, ram_gb, hw_profile)
    prev_fp = state.get("hardware_fingerprint")
    hw_changed = bool(prev_fp and prev_fp != cur_fp)
    tier, tier_desc = get_pc_capability_summary(ram_gb, gpu_vendor, hw_profile)

    while True:
        installs = detect_component_installs(sys_info)
        disk_gb = get_free_disk_gb()
        exp_mode = normalize_experience_mode(state.get("experience_mode", "standard"))
        ttm_pages = get_current_ttm_pages()
        ttm_pool_pages = get_current_ttm_pool_pages()
        ttm_str = ""
        target_gib_hint = get_amd_ttm_target_gib(ram_gb)
        is_linux_amd_unified = (
            sys_info["os"] == "linux"
            and gpu_vendor == "amd"
            and (hw_profile.get("is_unified", False) or _has_linux_amd_ttm_tweaks())
        )
        if ttm_pages is not None and is_linux_amd_unified:
            ttm_str = f" | AMD GTT: {_pages_to_gib(ttm_pages)}"
            target_pages_hint = target_gib_hint * 1024 * 256
            target_pool_hint = min(TTM_POOL_TARGET_PAGES, target_pages_hint)
            _, has_oversized_cfg, _ = _inspect_ttm_persistent_configs(
                target_pages_hint, target_pool_hint, target_gib_hint * 1024
            )
            if ttm_pool_pages is not None:
                if ttm_pool_pages > target_pool_hint:
                    pool_tag = " [HOARDING RAM! Fix via #7]"
                elif has_oversized_cfg:
                    pool_tag = " [BOOT CONFIG POOL TOO HIGH! Fix via #7]"
                else:
                    pool_tag = ""
                ttm_str += f" (Pool: {_pages_to_gib(ttm_pool_pages)}{pool_tag})"
            elif has_oversized_cfg:
                ttm_str += " [BOOT CONFIG POOL TOO HIGH! Fix via #7]"

        def fmt_inst(key: str, cmd_name: str) -> str:
            lst = installs[key]
            if not lst:
                return ui_dim("Not installed")
            dup_tag = ui_yellow(f" [DUPLICATES: {len(lst)}!]") if len(lst) > 1 else ""
            if exp_mode == "beginner":
                return f"{ui_green('Installed')}{dup_tag}"
            ver = (
                f"Installed ({lst[0]['source']})"
                if key in ("opencode_desktop", "oppi_desktop", "deepseek_desktop")
                else get_tool_version(cmd_name, lst)
            )
            if key == "oppi":
                oppi_tag = " + HF Oppi" if is_oppi_extension_configured() else " (Oppi not synced)"
                ver = f"{ver}{oppi_tag}"
            if exp_mode == "expert":
                ver = f"{ver} [{lst[0]['source']}: {lst[0]['path']}]"
            return f"{ver}{dup_tag}"

        ol_up = ollama_api_up()
        lc_up = llama_server_up()
        reaper_up = opencode_reaper_running(sys_info)
        cur_backend = state.get("backend", "both")
        ol_needs_fix = (not ol_up and cur_backend in ("ollama", "both") and bool(installs["ollama"]))
        lc_needs_fix = (not lc_up and cur_backend in ("llamacpp", "both") and bool(installs["llamacpp"]))
        ol_warn = ui_yellow(" [Stopped — fix via #8]") if ol_needs_fix else ""
        lc_warn = ui_yellow(" [Stopped — fix via #8]") if lc_needs_fix else ""
        loaded_ol = [m.get("name", "") for m in get_loaded_ollama_models() if m.get("name")] if ol_up else []
        loaded_lc = get_loaded_llamacpp_models() if lc_up else []
        loaded_summary = []
        if loaded_ol:
            loaded_summary.append(f"Ollama: {', '.join(loaded_ol)}")
        if loaded_lc:
            loaded_summary.append(f"llama.cpp: {', '.join(loaded_lc)}")
        reaper_str = (
            ui_green("Active") + " (frees memory when OpenCode/Oppi/dsh close)"
            if reaper_up
            else (ui_yellow("Off [Enable via #6]") if (installs["ollama"] or installs["llamacpp"]) else ui_dim("Not configured"))
        )
        if loaded_summary:
            reaper_str += f" | Loaded: {' / '.join(loaded_summary)}"

        has_any_app = bool(
            installs["opencode_cli"]
            or installs["opencode_desktop"]
            or installs["oppi"]
            or installs["oppi_desktop"]
            or installs["deepseek_harness"]
            or installs["deepseek_desktop"]
        )
        has_any_engine = bool(installs["ollama"] or installs["llamacpp"])
        ready_cmds: List[str] = []
        if installs["opencode_cli"] or installs["opencode_desktop"]:
            ready_cmds.append("`opencode`")
        if installs["oppi"] or installs["oppi_desktop"]:
            ready_cmds.append("`pi` / `pi-gui`")
        if installs["deepseek_harness"] or installs["deepseek_desktop"]:
            ready_cmds.append("`dsh web` / DeepSeek Desktop")

        if not has_any_app and not has_any_engine:
            overall_status = ui_cyan("New PC detected — choose Option 1 for 1-Click Express Setup!")
        elif ol_needs_fix or lc_needs_fix:
            overall_status = ui_yellow("An AI engine is stopped — choose Option 8 to start & auto-fix.")
        elif has_any_app and (ol_up or lc_up):
            overall_status = ui_green(f"Ready to use! Launch {' or '.join(ready_cmds)}.")
        else:
            overall_status = ui_yellow("Partially set up — choose Option 1 to finish setup.")

        ol_state = ui_green("Running") if ol_up else (ui_yellow("Stopped") if installs["ollama"] else ui_dim("Off"))
        lc_state = ui_green("Running") if lc_up else (ui_yellow("Stopped") if installs["llamacpp"] else ui_dim("Off"))
        mode_badge = {"beginner": ui_green("Beginner"), "standard": ui_cyan("Standard"), "expert": ui_yellow("Expert")}[exp_mode]

        print("\n" + "=" * 80)
        print(f"  {ui_bold('Local AI Coding Stack Manager')} {ui_dim(f'v{APP_VERSION}')}  [{mode_badge} View — press 'm' to switch]")
        print("=" * 80)
        print(f"  Status   : {overall_status}")
        print(f"  Your PC  : {sys_info['os']} ({sys_info['distro']}, {sys_info['arch']}) | {hw_profile['gpu_label']}")
        if exp_mode == "beginner":
            print(f"  Rating   : {ui_cyan(tier)} — {tier_desc}")
            print(f"  Storage  : {disk_gb} GiB free disk space")
        else:
            print(f"  Specs    : {ram_gb} GiB RAM | {hw_profile['physical_cores']}C/{hw_profile['cpu_threads']}T CPU | {disk_gb} GiB free{ttm_str}")
            print(f"  Rating   : {ui_cyan(tier)} — {tier_desc}")
        if hw_profile.get("driver_warning"):
            print(f"  {ui_yellow('[DRIVER]')} : {hw_profile['driver_warning']}")
        if hw_changed:
            print(f"  {ui_yellow('[NOTICE]')} : Hardware change detected since last setup — use Option #7 to re-tune defaults.")
        print("-" * 80)
        if exp_mode == "beginner":
            apps_ready = ", ".join(ready_cmds) if ready_cmds else ui_dim("None installed yet")
            engines_ready = "Running" if (ol_up or lc_up) else ("Stopped (press 8 to start)" if has_any_engine else "Not installed yet")
            print(f"  AI Apps  : {apps_ready}")
            print(f"  AI Engine: {ui_green(engines_ready) if (ol_up or lc_up) else ui_yellow(engines_ready)}")
            print(f"  Cleanup  : Auto-Unload {reaper_str}")
            print("-" * 80)
            print(f"  {ui_bold('1)')} Quick Setup / Install AI Stack          {ui_dim('(Best for first-time setup — 1-Click Express)')}")
            print(f"  {ui_bold('2)')} Check for Updates / Add Another AI App  {ui_dim('(Keep your AI apps & models fresh)')}")
            print(f"  {ui_bold('3)')} Download More Free AI Models            {ui_dim('(Add smarter or faster local AI models)')}")
            print(f"  {ui_bold('6)')} Start / Stop AI & Free PC Memory        {ui_dim('(Unload models or pause AI engines)')}")
            print(f"  {ui_bold('8)')} Fix Problems Automatically              {ui_dim('(One-click health check & auto-repair)')}")
            print(f"  {ui_bold('9)')} Uninstall / Remove AI Stack             {ui_dim('(Cleanly remove apps or models)')}")
            print(f"  {ui_bold('h)')} Beginner’s Guide & Glossary             {ui_dim('(Plain-English overview & tips)')}")
            print(f"  {ui_bold('m)')} Switch View (Beginner/Standard/Expert)  {ui_dim('(Show more controls & hardware details)')}")
            print(f"  {ui_bold('0)')} Exit")
        else:
            print(f"  OpenCode : CLI: {fmt_inst('opencode_cli', 'opencode')} | Desktop App: {fmt_inst('opencode_desktop', 'opencode-desktop')}")
            print(f"  Oppi (Pi): CLI: {fmt_inst('oppi', 'pi')} | Desktop App (pi-gui): {fmt_inst('oppi_desktop', 'pi-gui')}")
            print(f"  DeepSeek : CLI: {fmt_inst('deepseek_harness', 'dsh')} | Desktop App: {fmt_inst('deepseek_desktop', 'deepseek-harness-desktop')}")
            print(f"  Ollama   : {fmt_inst('ollama', 'ollama')} ({ol_state} :{OLLAMA_PORT}{ol_warn})")
            print(f"  llama.cpp: {fmt_inst('llamacpp', 'llama-server')} ({lc_state} :{LLAMA_PORT}{lc_warn})")
            print(f"  Settings : Engine={cur_backend} (default: {state.get('default_provider', 'ollama')}) | Memory={state.get('ctx_size', hw_rec['ctx_size']):,} tokens ({state.get('kv_type', hw_rec['kv_type'])})")
            print(f"  Cleanup  : Auto-Unload {reaper_str}")
            if exp_mode == "expert":
                caps = [
                    name for name, flag in (
                        ("CUDA", hw_profile.get("has_cuda")),
                        ("ROCm", hw_profile.get("has_rocm")),
                        ("Vulkan", hw_profile.get("has_vulkan")),
                        ("SYCL", hw_profile.get("has_sycl")),
                        ("Metal", hw_profile.get("has_metal")),
                    ) if flag
                ]
                rss = _get_llama_server_total_rss_mib()
                rss_part = f" | llama-server RSS: {rss:.0f} MiB" if rss > 0 else ""
                print(f"  Telemetry: Accel=[{', '.join(caps) or 'CPU'}]{rss_part} | Staging: {get_download_staging_dir()}")
                all_gpus = hw_profile.get("all_gpus") or []
                if len(all_gpus) > 1:
                    gpu_list_str = "; ".join(f"{g['name']} ({'Unified' if g.get('is_unified') else str(g.get('vram_gb', 0)) + ' GiB'})" for g in all_gpus)
                    print(f"  All GPUs : {gpu_list_str}")
            print("-" * 80)
            print(f"  {ui_bold('1)')} Quick Setup / Install AI Stack          {ui_dim('(OpenCode, Oppi & DeepSeek — GUI + CLI)')}")
            print(f"  {ui_bold('2)')} Check for Updates / Add a Harness       {ui_dim('(Update or add any GUI/CLI harness/engine)')}")
            print(f"  {ui_bold('3)')} Download More AI Models                 {ui_dim('(Free local models matched to your PC)')}")
            print(f"  {ui_bold('4)')} Clean Up Duplicates & Free Disk Space   {ui_dim('(Remove duplicate installs/temp files)')}")
            print(f"  {ui_bold('5)')} Refresh & Sync Models with Harnesses    {ui_dim('(Sync OpenCode, Oppi & DeepSeek configs)')}")
            print(f"  {ui_bold('6)')} Start / Stop Engines & Free Memory      {ui_dim('(Switch engines, unload RAM/VRAM now)')}")
            if is_linux_amd_unified:
                ttm_opt_desc = f"(Up to {target_gib_hint} GiB TTM + 4 GiB pool cap)"
                print(f"  {ui_bold('7)')} PC Hardware & AMD Unified Memory        {ui_dim(ttm_opt_desc)}")
            else:
                accel_opt_desc = f"({hw_profile['accel_backend']} acceleration & defaults)"
                print(f"  {ui_bold('7)')} PC Hardware Info & Auto-Tuning          {ui_dim(accel_opt_desc)}")
            print(f"  {ui_bold('8)')} Fix Connection Issues (Auto-Repair)     {ui_dim('(One-click test & fix for all harnesses)')}")
            print(f"  {ui_bold('9)')} Uninstall / Remove AI Stack             {ui_dim('(Remove everything or specific items)')}")
            if exp_mode == "expert":
                print(f"  {ui_bold('d)')} Export Diagnostics Report (JSON)        {ui_dim('(Sanitized snapshot for troubleshooting)')}")
            print(f"  {ui_bold('m)')} Switch View (Beginner/Standard/Expert)  {ui_dim(f'(Current: {exp_mode})')}")
            print(f"  {ui_bold('h)')} Beginner’s Guide & Plain-English Help   {ui_dim('(New to local AI? Start here!)')}")
            print(f"  {ui_bold('0)')} Exit")
        print("=" * 80)

        prompt_hint = "[1-9, m, h, d, 0]" if exp_mode == "expert" else "[1-9, m, h, 0]"
        try:
            ch = input(f"  Choose an option {prompt_hint}: ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            print("\n  Goodbye!")
            break

        try:
            if ch in ("0", "q", "exit", "quit"):
                print("  Goodbye!")
                break
            elif ch in ("h", "?", "help"):
                menu_beginners_guide(sys_info, ram_gb, hw_profile)
            elif ch in ("m", "mode"):
                menu_switch_experience_mode(state)
            elif ch == "d":
                out_p = export_diagnostics_report(sys_info, ram_gb, gpu_vendor, hw_profile, hw_rec, installs, state)
                print(f"\n  {ui_green('[OK]')} Sanitized diagnostics report exported to:\n       {out_p}")
                input("  Press Enter to continue...")
            elif ch == "1":
                menu_install_stack(
                    sys_info, ram_gb, gpu_vendor, state, hw_profile=hw_profile,
                    cli_harnesses=cli_harnesses, cli_ui=cli_ui,
                    cli_backend=cli_backend, cli_ctx=cli_ctx, cli_kv=cli_kv, no_models=args.no_models,
                )
                hw_changed = False
            elif ch == "2":
                menu_update_stack(sys_info, gpu_vendor, state, hw_profile=hw_profile)
            elif ch == "3":
                menu_download_models(sys_info, ram_gb, gpu_vendor, state, hw_profile=hw_profile)
            elif ch == "4":
                audit_and_cleanup_duplicates(sys_info, state.get("backend", "both"))
            elif ch == "5":
                backend = state.get("backend", "both")
                if backend in ("ollama", "both") and installs["ollama"] and not ol_up:
                    ensure_ollama_running(sys_info)
                sync_shared_models_between_engines(backend)
                if backend in ("llamacpp", "both") and installs["llamacpp"]:
                    configure_and_start_llama_server(
                        sys_info,
                        installs["llamacpp"],
                        ctx_size=state.get("ctx_size", hw_rec["ctx_size"]),
                        kv_type=state.get("kv_type", hw_rec["kv_type"]),
                        gpu_vendor=gpu_vendor,
                        hw_profile=hw_profile,
                    )
                chosen_provider, _ = sync_all_harness_configs(
                    sys_info,
                    state,
                    backend=backend,
                    ctx_limit=state.get("ctx_size", hw_rec["ctx_size"]),
                    local_only=state.get("local_only", False),
                    default_provider=state.get("default_provider", "ollama"),
                    fallback_model=hw_rec["default_fallback_model"],
                )
                if chosen_provider != state.get("default_provider"):
                    state["default_provider"] = chosen_provider
                    save_state(state)
                if state.get("auto_unload_on_exit", True) and not opencode_reaper_running(sys_info):
                    install_and_start_opencode_reaper(sys_info)
            elif ch == "6":
                menu_switch_engine(sys_info, gpu_vendor, installs, state, hw_profile=hw_profile)
            elif ch == "7":
                menu_hardware_tuning(sys_info, ram_gb, gpu_vendor, hw_profile, hw_rec, installs, state)
                hw_changed = False
            elif ch == "8":
                diagnose_and_repair_connection(sys_info, gpu_vendor, installs, state, hw_profile=hw_profile)
            elif ch == "9":
                menu_uninstall_stack(sys_info, gpu_vendor, state, hw_profile=hw_profile)
            else:
                print("  Please enter a number from 0–9 (or 'm' to switch view, 'h' for the Beginner's Guide).")
        except KeyboardInterrupt:
            print("\n  Action cancelled — returning to main menu.")
        except Exception as exc:
            print(f"\n  {ui_red('[ERROR]')} {format_friendly_error(exc)}")
            try:
                input("  Press Enter to return to the main menu...")
            except (KeyboardInterrupt, EOFError):
                break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  Goodbye!")
