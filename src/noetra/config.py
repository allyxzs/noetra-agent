"""Configurações e carregamento automático de .env do agente Noetra."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_IGNORED_DIRS: set[str] = {
    ".git",
    ".hg",
    ".svn",
    ".noetra",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "coverage",
    "target",
    ".idea",
    ".vscode",
}

DEFAULT_ALLOWED_EXTENSIONS: set[str] = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".mjs",
    ".cjs",
    ".md",
    ".txt",
    ".rst",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".env.example",
    ".html",
    ".css",
    ".scss",
    ".sql",
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".glsl",
    ".wgsl",
}

VALID_PROVIDERS = {"none", "ollama", "openai"}


def _warn(message: str) -> None:
    print(f"[Noetra] Aviso: {message}", file=sys.stderr)


def load_dotenv_file(env_path: Path) -> dict[str, str]:
    """Lê pares KEY=VALUE de um arquivo .env sem sobrescrever variáveis já definidas.

    Suporta prefixo ``export``, valores entre aspas simples/duplas e
    comentários inline em valores sem aspas (``KEY=valor # comentário``).
    """
    loaded: dict[str, str] = {}
    if not env_path.exists() or not env_path.is_file():
        return loaded

    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key:
            loaded[key] = value
            os.environ.setdefault(key, value)
    return loaded


def _env(key: str, default: str) -> str:
    return os.getenv(key, default)


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        _warn(f"{key}={raw!r} não é um inteiro válido; usando {default}.")
        return default


def _env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "sim", "on"}:
        return True
    if value in {"0", "false", "no", "nao", "não", "off"}:
        return False
    _warn(f"{key}={raw!r} não é um booleano válido; usando {default}.")
    return default


@dataclass
class NoetraConfig:
    """Configuração de indexação, busca e síntese do Noetra."""

    chunk_size_lines: int = field(default_factory=lambda: _env_int("NOETRA_CHUNK_SIZE", 40))
    chunk_overlap_lines: int = field(default_factory=lambda: _env_int("NOETRA_CHUNK_OVERLAP", 8))
    max_file_size_bytes: int = field(
        default_factory=lambda: _env_int("NOETRA_MAX_FILE_SIZE_BYTES", 512 * 1024)
    )
    cache_dir_name: str = ".noetra"
    respect_gitignore: bool = field(
        default_factory=lambda: _env_bool("NOETRA_RESPECT_GITIGNORE", True)
    )
    ignored_dirs: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORED_DIRS))
    allowed_extensions: set[str] = field(default_factory=lambda: set(DEFAULT_ALLOWED_EXTENSIONS))

    # LLM Synthesis settings
    llm_provider: str = field(default_factory=lambda: _env("NOETRA_LLM_PROVIDER", "none"))
    llm_model: str = field(default_factory=lambda: _env("NOETRA_LLM_MODEL", "llama3.2"))
    ollama_base_url: str = field(
        default_factory=lambda: _env("OLLAMA_BASE_URL", "http://localhost:11434")
    )
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY", ""))
    openai_base_url: str = field(
        default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.openai.com/v1")
    )
    llm_timeout_seconds: int = field(default_factory=lambda: _env_int("NOETRA_LLM_TIMEOUT", 45))

    def __post_init__(self) -> None:
        provider = (self.llm_provider or "none").strip().lower()
        if provider not in VALID_PROVIDERS:
            _warn(
                f"provedor de LLM desconhecido {self.llm_provider!r}; "
                "usando modo extrativo offline (none)."
            )
            provider = "none"
        self.llm_provider = provider
        self.llm_model = (self.llm_model or "").strip() or "llama3.2"

        if self.chunk_size_lines < 1:
            raise ValueError("chunk_size_lines deve ser >= 1")
        if self.chunk_overlap_lines < 0:
            raise ValueError("chunk_overlap_lines deve ser >= 0")
        if self.chunk_overlap_lines >= self.chunk_size_lines:
            adjusted = self.chunk_size_lines - 1
            _warn(
                "chunk_overlap_lines maior ou igual ao chunk_size_lines; "
                f"limitando overlap para {adjusted}."
            )
            self.chunk_overlap_lines = adjusted
        if self.max_file_size_bytes < 1:
            raise ValueError("max_file_size_bytes deve ser >= 1")
        if self.llm_timeout_seconds < 1:
            raise ValueError("llm_timeout_seconds deve ser >= 1")

    @classmethod
    def from_project(cls, project_path: str | Path = ".") -> NoetraConfig:
        """Cria uma configuração carregando o .env do próprio projeto.

        Apenas o ``.env`` da raiz do projeto é lido (não o do diretório
        corrente), para um projeto não herdar provedor/chave de outro.
        """
        root = Path(project_path).resolve()
        load_dotenv_file(root / ".env")
        return cls()

    def index_file_path(self, root: Path) -> Path:
        return root / self.cache_dir_name / "index.json"
