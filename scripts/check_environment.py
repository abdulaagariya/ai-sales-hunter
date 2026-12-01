"""AI Sales Hunter - environment inspection.

Run:  .venv\\Scripts\\python scripts\\check_environment.py
Prints a hardware/tooling report and a recommended local AI model.
Exit code 0 when every hard requirement is met, 1 otherwise.
"""
from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import psutil

PROJECT_ROOT = Path(__file__).resolve().parents[1]

MIN_PYTHON = (3, 10)
MIN_NODE_MAJOR = 18
MIN_RAM_GB = 8
MIN_FREE_DISK_GB = 10


@dataclass
class ToolInfo:
    name: str
    found: bool
    path: str | None = None
    version: str | None = None


@dataclass
class GpuInfo:
    name: str
    vram_mb: int | None = None


@dataclass
class EnvironmentReport:
    os: str
    python_version: str
    cpu_physical_cores: int
    cpu_logical_cores: int
    ram_total_gb: float
    ram_available_gb: float
    disk_free_gb: float
    gpus: list[GpuInfo] = field(default_factory=list)
    tools: dict[str, ToolInfo] = field(default_factory=dict)
    recommended_model: str = ""
    model_reason: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _run(cmd: list[str]) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return (out.stdout or out.stderr).strip()


def _known_locations(name: str) -> list[Path]:
    """Install paths for tools whose PATH entry may not be visible to this shell yet."""
    local = Path.home() / "AppData" / "Local" / "Programs"
    return {"ollama": [local / "Ollama" / "ollama.exe"]}.get(name, [])


def inspect_tool(name: str, version_args: list[str]) -> ToolInfo:
    path = shutil.which(name) or next((str(p) for p in _known_locations(name) if p.exists()), None)
    if not path:
        return ToolInfo(name=name, found=False)
    version = _run([path, *version_args])
    return ToolInfo(name=name, found=True, path=path,
                    version=version.splitlines()[0] if version else None)


def inspect_gpus() -> list[GpuInfo]:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return []
    out = _run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    gpus: list[GpuInfo] = []
    for line in (out or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 2:
            try:
                gpus.append(GpuInfo(name=parts[0], vram_mb=int(parts[1])))
            except ValueError:
                gpus.append(GpuInfo(name=parts[0]))
    return gpus


def recommend_model(ram_gb: float, max_vram_mb: int) -> tuple[str, str]:
    """Pick a quantized Qwen model for this machine (project default: qwen3:8b)."""
    gpu = f" The {max_vram_mb // 1024} GB GPU speeds it up." if max_vram_mb >= 3000 else ""
    if ram_gb >= 16:
        return ("qwen3:8b",
                "16 GB+ RAM: Qwen3 8B Q4 (~5.2 GB) gives the best Arabic/Hindi quality." + gpu)
    if ram_gb >= 8:
        return "qwen2.5:3b", "8-16 GB RAM: the 3B Q4 model (~1.9 GB) keeps the PC responsive."
    return "qwen2.5:1.5b", "Under 8 GB RAM: the 1.5B Q4 model (~1 GB) is the only comfortable fit."


def build_report() -> EnvironmentReport:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(PROJECT_ROOT.anchor))
    report = EnvironmentReport(
        os=f"{platform.system()} {platform.release()} ({platform.version()})",
        python_version=platform.python_version(),
        cpu_physical_cores=psutil.cpu_count(logical=False) or 0,
        cpu_logical_cores=psutil.cpu_count(logical=True) or 0,
        ram_total_gb=round(vm.total / 1024**3, 1),
        ram_available_gb=round(vm.available / 1024**3, 1),
        disk_free_gb=round(disk.free / 1024**3, 1),
        gpus=inspect_gpus(),
    )
    report.tools = {
        "node": inspect_tool("node", ["--version"]),
        "npm": inspect_tool("npm.cmd" if sys.platform == "win32" else "npm", ["--version"]),
        "git": inspect_tool("git", ["--version"]),
        "ollama": inspect_tool("ollama", ["--version"]),
    }

    if sys.version_info < MIN_PYTHON:
        report.problems.append(f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ required")
    node = report.tools["node"]
    if not node.found:
        report.problems.append("Node.js not found")
    elif node.version:
        try:
            if int(node.version.lstrip("v").split(".")[0]) < MIN_NODE_MAJOR:
                report.problems.append(f"Node.js {MIN_NODE_MAJOR}+ required")
        except ValueError:
            pass
    if not report.tools["npm"].found:
        report.problems.append("npm not found")
    if not report.tools["git"].found:
        report.problems.append("git not found")
    if report.ram_total_gb < MIN_RAM_GB:
        report.problems.append(f"At least {MIN_RAM_GB} GB RAM required")
    if report.disk_free_gb < MIN_FREE_DISK_GB:
        report.problems.append(f"At least {MIN_FREE_DISK_GB} GB free disk required")
    if not report.tools["ollama"].found:
        report.problems.append("Ollama not installed (local AI unavailable)")

    max_vram = max((g.vram_mb or 0 for g in report.gpus), default=0)
    report.recommended_model, report.model_reason = recommend_model(report.ram_total_gb, max_vram)
    return report


def main() -> int:
    report = build_report()
    if "--json" in sys.argv:
        print(json.dumps({**asdict(report), "ok": report.ok}, indent=2))
        return 0 if report.ok else 1

    print("=== AI Sales Hunter - Environment Report ===")
    print(f"OS            : {report.os}")
    print(f"Python        : {report.python_version}")
    print(f"CPU cores     : {report.cpu_physical_cores} physical / {report.cpu_logical_cores} logical")
    print(f"RAM           : {report.ram_total_gb} GB total, {report.ram_available_gb} GB available")
    print(f"Disk free     : {report.disk_free_gb} GB")
    for g in report.gpus or [GpuInfo("none detected (CPU inference)")]:
        print(f"GPU           : {g.name}" + (f" ({g.vram_mb} MB VRAM)" if g.vram_mb else ""))
    for t in report.tools.values():
        print(f"{t.name:<14}: " + (t.version or "found") if t.found else f"{t.name:<14}: NOT INSTALLED")
    print(f"Recommended AI: {report.recommended_model}")
    print(f"  Why         : {report.model_reason}")
    print("Status        : " + ("READY" if report.ok else "PROBLEMS: " + "; ".join(report.problems)))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
