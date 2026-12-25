/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useMemo, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Cpu,
  Download,
  HelpCircle,
  Laptop,
  Layers,
  Monitor,
  ShieldCheck,
  Sparkles,
  Terminal,
  Zap,
} from 'lucide-react';

type OsKey = 'windows' | 'macos' | 'linux';
type GpuKey = 'nvidia' | 'amd_dgpu' | 'amd_apu' | 'apple_silicon' | 'intel_arc' | 'cpu';
type HarnessKey = 'opencode' | 'oppi' | 'deepseek';
type UiMode = 'both' | 'gui' | 'cli';
type ExpertiseKey = 'beginner' | 'developer' | 'expert';
type BackendKey = 'both' | 'ollama' | 'llamacpp';

interface HarnessOption {
  id: HarnessKey;
  name: string;
  badge: string;
  tagline: string;
  guiName: string;
  cliCmd: string;
  configPath: string;
}

interface PcPreset {
  id: string;
  label: string;
  subtitle: string;
  os: OsKey;
  gpu: GpuKey;
  memoryGb: number;
}

const REPO_URL = 'https://github.com/weronedatabase-tech/Install-AI-Stack';
const RAW_SCRIPT_URL =
  'https://raw.githubusercontent.com/weronedatabase-tech/Install-AI-Stack/main/ai_stack_manager.py';

const HARNESS_OPTIONS: HarnessOption[] = [
  {
    id: 'opencode',
    name: 'OpenCode',
    badge: 'Desktop GUI + CLI',
    tagline:
      'Visual desktop app (OpenCode Desktop) and fast terminal TUI with Plan/Build modes and live /models switching.',
    guiName: 'OpenCode Desktop',
    cliCmd: 'opencode',
    configPath: '~/.config/opencode/opencode.json',
  },
  {
    id: 'oppi',
    name: 'Oppi (Pi + HF Oppi)',
    badge: 'Desktop GUI + CLI',
    tagline:
      'Visual desktop app (pi-gui) and Hugging Face’s benchmark-tuned Oppi CLI on top of the Pi coding agent.',
    guiName: 'pi-gui Desktop',
    cliCmd: 'pi',
    configPath: '~/.pi/agent/models.json',
  },
  {
    id: 'deepseek',
    name: 'DeepSeek Harness (dsh)',
    badge: 'Desktop GUI + Web + CLI',
    tagline:
      'Native DeepSeek Harness Desktop GUI, local Web UI (dsh web), and Cordis plugin-based CLI with MCP & headless tasks.',
    guiName: 'DeepSeek Desktop / dsh web',
    cliCmd: 'dsh',
    configPath: '~/.dsh/cordis.patch.yml',
  },
];

const UI_MODE_OPTIONS: { id: UiMode; label: string; shortLabel: string; hint: string }[] = [
  {
    id: 'both',
    label: 'Both GUI + CLI (Recommended)',
    shortLabel: 'Desktop GUI + Terminal CLI',
    hint: 'Installs both the visual Desktop App and Terminal CLI for every selected harness.',
  },
  {
    id: 'gui',
    label: 'Desktop GUI Only',
    shortLabel: 'Desktop GUI only',
    hint: 'Installs visual desktop apps (OpenCode Desktop, pi-gui, DeepSeek Desktop / Web launcher).',
  },
  {
    id: 'cli',
    label: 'Terminal CLI Only',
    shortLabel: 'Terminal CLI only',
    hint: 'Lightweight terminal-only setup (opencode, pi + HF Oppi, dsh CLI).',
  },
];

const PC_PRESETS: PcPreset[] = [
  {
    id: 'everyday-laptop',
    label: 'Everyday Laptop',
    subtitle: '8–16 GB RAM • Integrated GPU / CPU',
    os: 'windows',
    gpu: 'cpu',
    memoryGb: 16,
  },
  {
    id: 'gaming-pc',
    label: 'Gaming PC (8–12 GB GPU)',
    subtitle: 'RTX 4060 / 4070 / RX 7600',
    os: 'windows',
    gpu: 'nvidia',
    memoryGb: 12,
  },
  {
    id: 'enthusiast-gpu',
    label: 'Enthusiast PC (16–24 GB GPU)',
    subtitle: 'RTX 4080 / 4090 / RX 7900 XTX / Arc A770',
    os: 'linux',
    gpu: 'nvidia',
    memoryGb: 24,
  },
  {
    id: 'apple-mac',
    label: 'MacBook Pro / Studio',
    subtitle: 'Apple Silicon M1–M4 • 36 GB Unified',
    os: 'macos',
    gpu: 'apple_silicon',
    memoryGb: 36,
  },
  {
    id: 'workstation',
    label: 'High-RAM AI Workstation',
    subtitle: '64–128 GB Unified / Multi-GPU',
    os: 'linux',
    gpu: 'amd_apu',
    memoryGb: 128,
  },
];

const GLOSSARY_ITEMS = [
  {
    term: 'OpenCode (Desktop App + Terminal CLI)',
    plain:
      'A private AI coding assistant app with both a visual Desktop GUI and a fast terminal interface (`opencode`) — zero subscription fees.',
  },
  {
    term: 'Oppi (pi-gui Desktop + Pi CLI)',
    plain:
      'Hugging Face’s optimized coding agent package (`git:github.com/huggingface/oppi`) available as both a visual Desktop App (`pi-gui`) and a fast Terminal CLI (`pi`).',
  },
  {
    term: 'DeepSeek Harness (Desktop GUI + `dsh` CLI)',
    plain:
      'DeepSeek’s open-source Cordis agent harness (`@deepseek-ai/dsh`) with a native Desktop App, local Web UI (`dsh web`), MCP tools, plugins, and headless CLI tasks.',
  },
  {
    term: 'Ollama & llama.cpp (The AI Engines)',
    plain:
      'Behind-the-scenes engines that run AI models on your graphics card or CPU. All selected harnesses share the same local engines and model files with zero duplication.',
  },
  {
    term: 'AI Models (3B, 12B, 35B, etc.)',
    plain:
      'The AI "brains" you download once. Smaller numbers (3B–9B) are fast and fit on everyday laptops; larger numbers (14B–120B) are smarter and need more GPU or unified memory.',
  },
  {
    term: 'Auto-Unload (Automatic Memory Cleanup)',
    plain:
      'AI models use memory while you code. Seconds after you close OpenCode, Oppi (`pi` / `pi-gui`), or DeepSeek Harness (`dsh` / Desktop), our lightweight watcher clears that memory so your PC stays fast.',
  },
];

const FAQ_ITEMS = [
  {
    q: 'Can I set up both Desktop GUI and CLI for OpenCode, Oppi, and DeepSeek Harness?',
    a: 'Yes! All three harnesses support Desktop GUI, Terminal CLI, or both together — and you can even customize GUI vs. CLI per harness during Custom Setup. Everything shares the exact same local Ollama and llama.cpp engines with zero duplicate model downloads.',
  },
  {
    q: 'Is this really free and 100% private?',
    a: 'Yes! Once the harnesses, engines, and models finish downloading, everything runs directly on your computer. Your files, code, and conversations never leave your PC, and there are no monthly fees.',
  },
  {
    q: 'Do I need to know coding or terminal commands to install it?',
    a: 'No! Download the folder, double-click the launcher for your operating system, press 1, pick your coding harness(es), and press Enter for Express Setup. It automatically detects your PC and configures everything for you.',
  },
  {
    q: 'Will it slow down my PC when I am not using AI?',
    a: 'No. Auto-Unload clears loaded AI models out of your GPU/RAM automatically seconds after you close OpenCode, Oppi, or DeepSeek Harness.',
  },
  {
    q: 'What if something breaks or a harness cannot connect?',
    a: 'Open the manager again and press 8 (Fix Connection Issues). It automatically restarts stopped engines, repairs file permissions, resyncs all harness configs, and tests your AI model.',
  },
  {
    q: 'Can I cleanly uninstall everything or remove just one harness later?',
    a: 'Yes. Press 9 inside the manager to remove individual harnesses, specific models, or wipe the entire AI stack cleanly in one step.',
  },
];

function detectVisitorOs(): OsKey {
  if (typeof navigator === 'undefined') return 'windows';
  const ua = navigator.userAgent.toLowerCase();
  if (ua.includes('mac')) return 'macos';
  if (ua.includes('linux')) return 'linux';
  return 'windows';
}

function getRecommendation(gpu: GpuKey, memoryGb: number) {
  const isCpu = gpu === 'cpu';
  const isUnified = gpu === 'apple_silicon' || gpu === 'amd_apu';

  let accel = 'CPU (Multi-Core)';
  if (gpu === 'nvidia') accel = 'NVIDIA CUDA';
  else if (gpu === 'apple_silicon') accel = 'Apple Metal (Unified Memory)';
  else if (gpu === 'amd_apu') accel = 'AMD ROCm / Vulkan (Unified Memory + Linux TTM)';
  else if (gpu === 'amd_dgpu') accel = 'AMD ROCm / Vulkan';
  else if (gpu === 'intel_arc') accel = 'Intel Vulkan / SYCL';

  let ctx = 8192;
  if (memoryGb >= 96) ctx = 131072;
  else if (memoryGb >= 60) ctx = isUnified ? 131072 : 65536;
  else if (memoryGb >= 28) ctx = 65536;
  else if (memoryGb >= 16) ctx = 32768;
  else if (memoryGb >= 10) ctx = 16384;
  else if (memoryGb < 6) ctx = 4096;

  let tier = 'Starter';
  let summary = 'Runs fast, compact AI coding models smoothly.';
  let packName = 'Ultra-Light / Edge Pack (~4.5 GB)';
  let models = ['qwen2.5-coder:3b', 'gemma3:4b'];

  if (isCpu) {
    tier = memoryGb >= 16 ? 'CPU Mode' : 'Light CPU Mode';
    summary = 'Private local AI on your CPU — compact models keep your PC responsive.';
    if (memoryGb >= 16) {
      packName = 'Starter Local Pack (~10 GB)';
      models = ['gemma4:12b', 'qwen3.5:9b'];
    }
  } else if (memoryGb >= 60) {
    tier = 'Workstation';
    summary = 'Excellent! Runs large, frontier-grade local coding AI models at full speed.';
    packName = 'High-RAM MoE Frontier Pack (~133 GB)';
    models = ['qwen3-coder-next', 'qwen3.6:35b', 'gemma4:26b', 'flint:40b'];
  } else if (memoryGb >= 28) {
    tier = 'High Performance';
    summary = 'Great! Runs smart 27B–35B local coding models with large context memory.';
    packName = 'Midrange Coding Pack (~36 GB)';
    models = ['qwen3.6:35b', 'qwen3.8:27b'];
  } else if (memoryGb >= 16) {
    tier = 'Enthusiast';
    summary = 'Strong GPU! Runs capable 12B–14B local coding models completely in VRAM.';
    packName = 'Enthusiast GPU Coding Pack (~16 GB)';
    models = ['qwen2.5-coder:14b', 'gemma4:12b'];
  } else if (memoryGb >= 10) {
    tier = 'Good';
    summary = 'Solid setup! Runs everyday 9B–12B local coding assistants smoothly.';
    packName = 'Starter Local Pack (~10 GB)';
    models = ['gemma4:12b', 'qwen3.5:9b'];
  }

  return {
    tier,
    summary,
    accel,
    ctx,
    kvCache: isCpu ? 'f16 (CPU-safe)' : 'q8_0 (Flash Attention)',
    packName,
    models,
  };
}

export default function App() {
  const [os, setOs] = useState<OsKey>(() => detectVisitorOs());
  const [gpu, setGpu] = useState<GpuKey>('nvidia');
  const [memoryGb, setMemoryGb] = useState<number>(16);
  const [selectedHarnesses, setSelectedHarnesses] = useState<HarnessKey[]>([
    'opencode',
    'oppi',
    'deepseek',
  ]);
  const [uiMode, setUiMode] = useState<UiMode>('both');
  const [expertise, setExpertise] = useState<ExpertiseKey>('beginner');
  const [backendChoice, setBackendChoice] = useState<BackendKey>('both');
  const [unattendedYes, setUnattendedYes] = useState<boolean>(true);
  const [dryRunPreview, setDryRunPreview] = useState<boolean>(false);
  const [skipModels, setSkipModels] = useState<boolean>(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  const rec = useMemo(() => getRecommendation(gpu, memoryGb), [gpu, memoryGb]);

  const toggleHarness = (id: HarnessKey) => {
    setSelectedHarnesses((prev) => {
      if (prev.includes(id)) {
        return prev.length > 1 ? prev.filter((item) => item !== id) : prev;
      }
      return [...prev, id];
    });
  };

  const selectAllHarnesses = () => {
    setSelectedHarnesses(['opencode', 'oppi', 'deepseek']);
  };

  const harnessesFlag = useMemo(() => {
    const parts: string[] = [];
    parts.push(
      selectedHarnesses.length === HARNESS_OPTIONS.length
        ? '--harnesses all'
        : `--harnesses ${selectedHarnesses.join(',')}`
    );
    parts.push(`--ui ${uiMode}`);
    if (expertise === 'beginner') {
      parts.push('--mode beginner');
    } else if (expertise === 'expert') {
      parts.push(`--backend ${backendChoice}`);
      if (unattendedYes) parts.push('--yes');
      if (dryRunPreview) parts.push('--dry-run --json');
      if (skipModels) parts.push('--no-models');
    }
    return parts.join(' ');
  }, [selectedHarnesses, uiMode, expertise, backendChoice, unattendedYes, dryRunPreview, skipModels]);

  const activeHarnessObjects = useMemo(
    () => HARNESS_OPTIONS.filter((h) => selectedHarnesses.includes(h.id)),
    [selectedHarnesses]
  );

  const activeUiOption = useMemo(
    () => UI_MODE_OPTIONS.find((u) => u.id === uiMode) ?? UI_MODE_OPTIONS[0],
    [uiMode]
  );

  const oneLineCmd = useMemo(() => {
    if (os === 'windows') {
      return `Invoke-WebRequest -Uri "${RAW_SCRIPT_URL}" -OutFile "ai_stack_manager.py"; python .\\ai_stack_manager.py --express ${harnessesFlag}`;
    }
    return `curl -fsSL ${RAW_SCRIPT_URL} -o ai_stack_manager.py && python3 ai_stack_manager.py --express ${harnessesFlag}`;
  }, [os, harnessesFlag]);

  const launcherInfo = useMemo(() => {
    if (os === 'windows') {
      return {
        file: 'Start-AI-Stack-Manager.bat',
        note: 'Double-click the file after unzipping. If Python is not installed yet, it offers to install Python for you automatically!',
      };
    }
    if (os === 'macos') {
      return {
        file: 'Start-AI-Stack-Manager.command',
        note: 'Double-click in Finder (or right-click -> Open the first time). Guides you automatically if Python 3 is needed.',
      };
    }
    return {
      file: './start-ai-stack-manager.sh',
      note: 'Run in a terminal as your normal user (not sudo). Automatically adapts to Arch/CachyOS, Ubuntu/Debian, Fedora, and openSUSE.',
    };
  }, [os]);

  const copyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 2000);
    } catch {
      // Clipboard blocked in restricted iframe
    }
  };

  const applyPreset = (preset: PcPreset) => {
    setOs(preset.os);
    setGpu(preset.gpu);
    setMemoryGb(preset.memoryGb);
  };

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 selection:bg-emerald-500/30">
      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 lg:px-8">
        {/* Hero */}
        <header className="rounded-3xl border border-zinc-800 bg-gradient-to-b from-zinc-900 to-zinc-950 p-6 sm:p-10">
          <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
            <Sparkles className="h-3.5 w-3.5" />
            100% Free • Runs Privately on Any PC • Windows, macOS &amp; Linux
          </div>
          <h1 className="mt-4 text-3xl font-bold tracking-tight text-white sm:text-5xl">
            Local AI Coding Stack Manager
          </h1>
          <p className="mt-3 max-w-2xl text-base text-zinc-300 sm:text-lg">
            Install and wire your own private AI coding stack — choose{' '}
            <span className="font-semibold text-white">OpenCode</span>,{' '}
            <span className="font-semibold text-white">Oppi</span>, and/or{' '}
            <span className="font-semibold text-white">DeepSeek Harness</span> on top of shared{' '}
            Ollama &amp; llama.cpp engines. Automatically detects your GPU, memory, and OS to tune
            everything safely for your computer.
          </p>

          <div className="mt-6 grid gap-3 sm:grid-cols-3">
            <div className="flex items-start gap-3 rounded-2xl border border-zinc-800/80 bg-zinc-900/60 p-4">
              <Zap className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" />
              <div>
                <div className="text-sm font-semibold text-white">3 Harnesses, 1 Shared Store</div>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Run OpenCode, Oppi (Pi), and DeepSeek Harness (dsh) individually or all together
                  with zero duplicate model downloads.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-2xl border border-zinc-800/80 bg-zinc-900/60 p-4">
              <Cpu className="mt-0.5 h-5 w-5 shrink-0 text-sky-400" />
              <div>
                <div className="text-sm font-semibold text-white">Auto-Adapts to Any PC</div>
                <p className="mt-0.5 text-xs text-zinc-400">
                  NVIDIA, AMD, Apple Silicon (M1–M4), Intel Arc, or CPU-only from 8 GB to 128+ GB.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-2xl border border-zinc-800/80 bg-zinc-900/60 p-4">
              <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-violet-400" />
              <div>
                <div className="text-sm font-semibold text-white">Auto Memory Cleanup</div>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Frees your GPU &amp; RAM seconds after closing OpenCode, Oppi, or dsh so your PC
                  stays fast.
                </p>
              </div>
            </div>
          </div>
        </header>

        {/* Coding Harness Picker */}
        <section className="mt-8 rounded-3xl border border-zinc-800 bg-zinc-900/50 p-6 sm:p-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <Layers className="h-5 w-5 text-emerald-400" />
                <h2 className="text-xl font-bold text-white">Choose Your Coding Harness(es)</h2>
              </div>
              <p className="mt-1 text-sm text-zinc-400">
                Toggle one, two, or all three together — they all share your local Ollama &amp;
                llama.cpp models automatically.
              </p>
            </div>
            <button
              type="button"
              onClick={selectAllHarnesses}
              className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                selectedHarnesses.length === HARNESS_OPTIONS.length
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                  : 'border-zinc-700 bg-zinc-900 text-zinc-300 hover:border-emerald-500/50 hover:text-white'
              }`}
            >
              {selectedHarnesses.length === HARNESS_OPTIONS.length
                ? 'All 3 Selected'
                : 'Select All 3 Together'}
            </button>
          </div>

          <div className="mt-5 grid gap-3 md:grid-cols-3">
            {HARNESS_OPTIONS.map((harness) => {
              const active = selectedHarnesses.includes(harness.id);
              return (
                <button
                  key={harness.id}
                  type="button"
                  onClick={() => toggleHarness(harness.id)}
                  aria-pressed={active}
                  className={`flex flex-col justify-between rounded-2xl border p-4 text-left transition ${
                    active
                      ? 'border-emerald-500/60 bg-emerald-950/25 shadow-sm shadow-emerald-950/40'
                      : 'border-zinc-800 bg-zinc-950/70 hover:border-zinc-700 hover:bg-zinc-900/80'
                  }`}
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-white">{harness.name}</span>
                      <span
                        className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border text-xs ${
                          active
                            ? 'border-emerald-400 bg-emerald-500 text-zinc-950'
                            : 'border-zinc-700 bg-zinc-900 text-transparent'
                        }`}
                      >
                        <Check className="h-3.5 w-3.5" />
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] font-medium text-emerald-300/90">
                      {harness.badge}
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-zinc-400">{harness.tagline}</p>
                  </div>
                  <div className="mt-3 space-y-1 border-t border-zinc-800/80 pt-2.5 font-mono text-[11px] text-zinc-400">
                    {(uiMode === 'gui' || uiMode === 'both') && (
                      <div className="truncate" title={harness.guiName}>
                        GUI: <span className="text-zinc-200">{harness.guiName}</span>
                      </div>
                    )}
                    {(uiMode === 'cli' || uiMode === 'both') && (
                      <div>
                        CLI: <span className="text-zinc-200">{harness.cliCmd}</span>
                      </div>
                    )}
                    <div className="truncate" title={harness.configPath}>
                      Cfg: <span className="text-zinc-300">{harness.configPath}</span>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-zinc-800/90 bg-zinc-950/70 p-4">
            <div>
              <div className="text-xs font-semibold text-white">Interface Mode (All Selected Harnesses)</div>
              <p className="mt-0.5 text-xs text-zinc-400">{activeUiOption.hint}</p>
            </div>
            <div className="inline-flex flex-wrap rounded-xl border border-zinc-800 bg-zinc-900 p-1">
              {UI_MODE_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setUiMode(opt.id)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    uiMode === opt.id
                      ? 'bg-emerald-500 text-zinc-950 shadow'
                      : 'text-zinc-400 hover:text-white'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* Quick Start */}
        <section className="mt-8 rounded-3xl border border-zinc-800 bg-zinc-900/50 p-6 sm:p-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-xl font-bold text-white">Get Started in 3 Easy Steps</h2>
              <p className="mt-1 text-sm text-zinc-400">
                Pick your experience level and OS — tailored for beginners, developers, and power users alike.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-xl border border-zinc-800 bg-zinc-950 p-1">
                {(
                  [
                    ['beginner', 'Beginner'],
                    ['developer', 'Developer'],
                    ['expert', 'Power User'],
                  ] as [ExpertiseKey, string][]
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setExpertise(key)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      expertise === key
                        ? 'bg-sky-500 text-zinc-950 shadow'
                        : 'text-zinc-400 hover:text-white'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="inline-flex rounded-xl border border-zinc-800 bg-zinc-950 p-1">
                {(
                  [
                    ['windows', 'Windows'],
                    ['macos', 'macOS'],
                    ['linux', 'Linux'],
                  ] as [OsKey, string][]
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setOs(key)}
                    className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${
                      os === key
                        ? 'bg-emerald-500 text-zinc-950 shadow'
                        : 'text-zinc-400 hover:text-white'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {expertise === 'expert' && (
            <div className="mt-4 flex flex-wrap items-center gap-4 rounded-2xl border border-sky-500/30 bg-sky-950/20 px-4 py-3 text-xs text-zinc-200">
              <span className="font-semibold text-sky-300">Automation Flags:</span>
              <label className="inline-flex items-center gap-1.5">
                <span className="text-zinc-400">Backend:</span>
                <select
                  value={backendChoice}
                  onChange={(e) => setBackendChoice(e.target.value as BackendKey)}
                  className="rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-1 text-xs text-white"
                >
                  <option value="both">both (Ollama + llama.cpp)</option>
                  <option value="ollama">ollama</option>
                  <option value="llamacpp">llamacpp</option>
                </select>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={unattendedYes}
                  onChange={(e) => setUnattendedYes(e.target.checked)}
                  className="accent-emerald-500"
                />
                <span>Unattended (--yes)</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={dryRunPreview}
                  onChange={(e) => setDryRunPreview(e.target.checked)}
                  className="accent-emerald-500"
                />
                <span>Dry-Run JSON (--dry-run --json)</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={skipModels}
                  onChange={(e) => setSkipModels(e.target.checked)}
                  className="accent-emerald-500"
                />
                <span>Skip Starter Models (--no-models)</span>
              </label>
            </div>
          )}

          <div className="mt-6 grid gap-4 md:grid-cols-2">
            {/* Option A: Double-click */}
            <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-5">
              <div className="flex items-center gap-2 text-sm font-semibold text-emerald-300">
                <Download className="h-4 w-4" />
                Easiest Option (No Terminal Required)
              </div>
              <ol className="mt-3 space-y-2.5 text-sm text-zinc-300">
                <li>
                  <span className="font-semibold text-white">1.</span> Download the ZIP from{' '}
                  <a
                    href={REPO_URL}
                    target="_blank"
                    rel="noreferrer"
                    className="text-emerald-400 underline underline-offset-2 hover:text-emerald-300"
                  >
                    GitHub
                  </a>{' '}
                  and unzip it.
                </li>
                <li>
                  <span className="font-semibold text-white">2.</span> Run{' '}
                  <code className="rounded bg-zinc-800 px-1.5 py-0.5 text-xs text-emerald-300">
                    {launcherInfo.file}
                  </code>
                  .
                </li>
                <li>
                  <span className="font-semibold text-white">3.</span> Press{' '}
                  <code className="rounded bg-zinc-800 px-1.5 py-0.5 text-xs text-white">1</code>{' '}
                  for Express Setup, then choose{' '}
                  <code className="rounded bg-zinc-800 px-1.5 py-0.5 text-xs text-white">
                    OpenCode / Oppi / DeepSeek
                  </code>{' '}
                  (or press{' '}
                  <code className="rounded bg-zinc-800 px-1.5 py-0.5 text-xs text-white">4</code>{' '}
                  for all 3).
                </li>
              </ol>
              <p className="mt-3 text-xs text-zinc-400">{launcherInfo.note}</p>
            </div>

            {/* Option B: 1-Line Copy Command */}
            <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-semibold text-sky-300">
                  <Terminal className="h-4 w-4" />
                  Or 1-Line Express Command
                </div>
                <button
                  type="button"
                  onClick={() => copyText('oneline', oneLineCmd)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-800 px-2.5 py-1 text-xs font-medium text-zinc-200 hover:bg-zinc-700"
                >
                  {copiedKey === 'oneline' ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-400" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy
                    </>
                  )}
                </button>
              </div>
              <pre className="mt-3 overflow-x-auto rounded-xl border border-zinc-800 bg-zinc-900 p-3 text-xs leading-relaxed text-zinc-200">
                <code>{oneLineCmd}</code>
              </pre>
              <p className="mt-3 text-xs text-zinc-400">
                {os === 'windows'
                  ? 'Paste into PowerShell. Downloads the single script and installs your selected harness(es) right away.'
                  : 'Paste into your Terminal. Downloads the single script and installs your selected harness(es) right away.'}
              </p>
            </div>
          </div>
        </section>

        {/* Interactive Hardware Preview */}
        <section className="mt-8 rounded-3xl border border-zinc-800 bg-zinc-900/50 p-6 sm:p-8">
          <div className="flex items-center gap-2">
            <Monitor className="h-5 w-5 text-emerald-400" />
            <h2 className="text-xl font-bold text-white">Preview What Will Run on Your PC</h2>
          </div>
          <p className="mt-1 text-sm text-zinc-400">
            Pick a preset closest to your computer (or customize below) to see what the
            auto-installer will choose for you.
          </p>

          <div className="mt-4 flex flex-wrap gap-2">
            {PC_PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => applyPreset(p)}
                className="rounded-xl border border-zinc-800 bg-zinc-950 px-3 py-2 text-left transition hover:border-emerald-500/50 hover:bg-zinc-900"
              >
                <div className="text-xs font-semibold text-white">{p.label}</div>
                <div className="text-[11px] text-zinc-400">{p.subtitle}</div>
              </button>
            ))}
          </div>

          <div className="mt-6 grid gap-6 md:grid-cols-2">
            <div className="space-y-4 rounded-2xl border border-zinc-800 bg-zinc-950/70 p-5">
              <div>
                <label className="block text-xs font-medium text-zinc-400">
                  Graphics Card / Chip
                </label>
                <select
                  value={gpu}
                  onChange={(e) => setGpu(e.target.value as GpuKey)}
                  className="mt-1.5 w-full rounded-xl border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                >
                  <option value="nvidia">NVIDIA GeForce / RTX (Dedicated VRAM)</option>
                  <option value="amd_dgpu">AMD Radeon RX / Pro (Dedicated VRAM)</option>
                  <option value="amd_apu">AMD Ryzen APU (Unified System RAM)</option>
                  <option value="apple_silicon">
                    Apple Silicon M1 / M2 / M3 / M4 (Unified RAM)
                  </option>
                  <option value="intel_arc">Intel Arc GPU</option>
                  <option value="cpu">No Dedicated GPU (CPU-Only / Everyday Laptop)</option>
                </select>
              </div>

              <div>
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-zinc-400">
                    {gpu === 'apple_silicon' || gpu === 'amd_apu' || gpu === 'cpu'
                      ? 'System RAM'
                      : 'GPU Video Memory (VRAM)'}
                  </span>
                  <span className="font-semibold text-emerald-400">{memoryGb} GB</span>
                </div>
                <input
                  type="range"
                  min={4}
                  max={128}
                  step={4}
                  value={memoryGb}
                  onChange={(e) => setMemoryGb(Number(e.target.value))}
                  className="mt-2 w-full accent-emerald-500"
                />
                <div className="mt-1 flex justify-between text-[11px] text-zinc-500">
                  <span>4 GB</span>
                  <span>16 GB</span>
                  <span>32 GB</span>
                  <span>64 GB</span>
                  <span>128 GB</span>
                </div>
              </div>
            </div>

            <div className="rounded-2xl border border-emerald-500/25 bg-emerald-950/20 p-5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
                  Auto-Configured Plan
                </span>
                <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-xs font-semibold text-emerald-300">
                  {rec.tier}
                </span>
              </div>
              <p className="mt-2 text-sm text-zinc-200">{rec.summary}</p>
              <dl className="mt-4 space-y-2 text-xs">
                <div className="flex justify-between gap-2 border-b border-zinc-800/70 pb-1.5">
                  <dt className="text-zinc-400">Coding Harness(es)</dt>
                  <dd className="text-right font-medium text-white">
                    {activeHarnessObjects.map((h) => h.name).join(' + ')}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 border-b border-zinc-800/70 pb-1.5">
                  <dt className="text-zinc-400">Interface Mode</dt>
                  <dd className="font-medium text-emerald-300">{activeUiOption.shortLabel}</dd>
                </div>
                <div className="flex justify-between gap-2 border-b border-zinc-800/70 pb-1.5">
                  <dt className="text-zinc-400">Hardware Acceleration</dt>
                  <dd className="font-medium text-white">{rec.accel}</dd>
                </div>
                <div className="flex justify-between gap-2 border-b border-zinc-800/70 pb-1.5">
                  <dt className="text-zinc-400">AI Memory (Context)</dt>
                  <dd className="font-medium text-white">{rec.ctx.toLocaleString()} tokens</dd>
                </div>
                <div className="flex justify-between gap-2 border-b border-zinc-800/70 pb-1.5">
                  <dt className="text-zinc-400">Cache Mode</dt>
                  <dd className="font-medium text-white">{rec.kvCache}</dd>
                </div>
                <div className="pt-1">
                  <dt className="text-zinc-400">Recommended Starter Pack</dt>
                  <dd className="mt-1 font-semibold text-emerald-300">{rec.packName}</dd>
                  <dd className="mt-1.5 flex flex-wrap gap-1.5">
                    {rec.models.map((mdl) => (
                      <span
                        key={mdl}
                        className="rounded-lg border border-zinc-700 bg-zinc-900 px-2 py-0.5 font-mono text-[11px] text-zinc-200"
                      >
                        {mdl}
                      </span>
                    ))}
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        </section>

        {/* Plain-English Glossary */}
        <section className="mt-8 rounded-3xl border border-zinc-800 bg-zinc-900/50 p-6 sm:p-8">
          <div className="flex items-center gap-2">
            <Laptop className="h-5 w-5 text-sky-400" />
            <h2 className="text-xl font-bold text-white">Plain-English Glossary</h2>
          </div>
          <p className="mt-1 text-sm text-zinc-400">
            New to running AI on your own computer? Here is what each piece does in everyday terms.
          </p>
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            {GLOSSARY_ITEMS.map((item) => (
              <div
                key={item.term}
                className="rounded-2xl border border-zinc-800/90 bg-zinc-950/70 p-4"
              >
                <div className="text-sm font-semibold text-white">{item.term}</div>
                <p className="mt-1 text-xs leading-relaxed text-zinc-400">{item.plain}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Beginner FAQ */}
        <section className="mt-8 rounded-3xl border border-zinc-800 bg-zinc-900/50 p-6 sm:p-8">
          <div className="flex items-center gap-2">
            <HelpCircle className="h-5 w-5 text-violet-400" />
            <h2 className="text-xl font-bold text-white">Common Questions</h2>
          </div>
          <div className="mt-4 divide-y divide-zinc-800">
            {FAQ_ITEMS.map((item, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div key={item.q} className="py-3.5">
                  <button
                    type="button"
                    onClick={() => setOpenFaq(isOpen ? null : idx)}
                    className="flex w-full items-center justify-between gap-4 text-left text-sm font-semibold text-white hover:text-emerald-300"
                  >
                    <span>{item.q}</span>
                    {isOpen ? (
                      <ChevronUp className="h-4 w-4 shrink-0 text-zinc-400" />
                    ) : (
                      <ChevronDown className="h-4 w-4 shrink-0 text-zinc-400" />
                    )}
                  </button>
                  {isOpen && (
                    <p className="mt-2 text-sm leading-relaxed text-zinc-400">{item.a}</p>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        <footer className="mt-8 pb-6 text-center text-xs text-zinc-500">
          Zero-dependency Python 3.8+ standard-library installer •{' '}
          <a
            href={REPO_URL}
            target="_blank"
            rel="noreferrer"
            className="text-zinc-400 underline underline-offset-2 hover:text-white"
          >
            View Repository on GitHub
          </a>
        </footer>
      </div>
    </div>
  );
}
