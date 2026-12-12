"""Scanner de projetos, suporte a .gitignore, detecção de stack e chunks."""

from __future__ import annotations

import fnmatch
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .config import NoetraConfig
from .models import DocumentChunk, ProjectMetadata

SYMBOL_PATTERNS = [
    re.compile(r"^\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*="),
    re.compile(r"^\s*(?:export\s+)?(?:interface|type)\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"^\s*func\s+(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_]*)"),
    re.compile(r"^\s*#{1,3}\s+(.+)"),
]

STACK_INDICATORS: dict[str, str] = {
    "package.json": "Node.js / JavaScript",
    "tsconfig.json": "TypeScript",
    "next.config.js": "Next.js",
    "next.config.mjs": "Next.js",
    "next.config.ts": "Next.js",
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "pom.xml": "Java (Maven)",
    "build.gradle": "Java / Kotlin (Gradle)",
    "Dockerfile": "Docker",
    "docker-compose.yml": "Docker Compose",
    "docker-compose.yaml": "Docker Compose",
}

KEY_FILE_NAMES = {
    "README.md",
    "ARCHITECTURE.md",
    "CONTRIBUTING.md",
    "package.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    "Dockerfile",
    ".env.example",
}


@dataclass(frozen=True)
class GitignoreRule:
    """Uma regra de .gitignore já interpretada."""

    base: str  # diretório (relativo à raiz) onde o .gitignore vive; "" = raiz
    pattern: str
    negated: bool = False
    dir_only: bool = False
    anchored: bool = False


def parse_gitignore_lines(lines: list[str], base: str = "") -> list[GitignoreRule]:
    """Interpreta linhas de .gitignore (negação, âncora, só-diretório)."""
    rules: list[GitignoreRule] = []
    for raw in lines:
        line = raw.rstrip("\n").rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        negated = stripped.startswith("!")
        if negated:
            stripped = stripped[1:].strip()
        dir_only = stripped.endswith("/")
        if dir_only:
            stripped = stripped.rstrip("/")
        anchored = "/" in stripped
        pattern = stripped.lstrip("/")
        if not pattern:
            continue
        rules.append(
            GitignoreRule(
                base=base,
                pattern=pattern,
                negated=negated,
                dir_only=dir_only,
                anchored=anchored,
            )
        )
    return rules


def load_gitignore_patterns(root: Path) -> list[GitignoreRule]:
    """Carrega as regras do .gitignore da raiz do projeto."""
    gitignore = root / ".gitignore"
    if not gitignore.exists() or not gitignore.is_file():
        return []
    return parse_gitignore_lines(
        gitignore.read_text(encoding="utf-8", errors="ignore").splitlines(), base=""
    )


def _pattern_regex(pattern: str) -> re.Pattern[str]:
    """Traduz um padrão ancorado de gitignore para regex (* não cruza /)."""
    parts: list[str] = []
    i = 0
    while i < len(pattern):
        char = pattern[i]
        if pattern.startswith("**/", i):
            parts.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            parts.append("(?:/.*)?")
            i += 3
        elif pattern.startswith("**", i):
            parts.append(".*")
            i += 2
        elif char == "*":
            parts.append("[^/]*")
            i += 1
        elif char == "?":
            parts.append("[^/]")
            i += 1
        elif char == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                parts.append(re.escape(char))
                i += 1
            else:
                parts.append(pattern[i : end + 1])
                i = end + 1
        else:
            parts.append(re.escape(char))
            i += 1
    return re.compile("^" + "".join(parts) + "$")


def _rule_matches(rule: GitignoreRule, rel_path: str, is_dir: bool) -> bool:
    if rule.base:
        if rel_path != rule.base and not rel_path.startswith(rule.base + "/"):
            return False
        sub = rel_path[len(rule.base) :].lstrip("/")
    else:
        sub = rel_path
    if not sub:
        return False

    parts = sub.split("/")
    if rule.anchored:
        regex = _pattern_regex(rule.pattern)
        # Casa o caminho inteiro ou um diretório ancestral dele.
        for end in range(len(parts), 0, -1):
            candidate = "/".join(parts[:end])
            candidate_is_dir = end < len(parts) or is_dir
            if rule.dir_only and not candidate_is_dir:
                continue
            if regex.match(candidate):
                return True
        return False

    for idx, part in enumerate(parts):
        part_is_dir = idx < len(parts) - 1 or is_dir
        if rule.dir_only and not part_is_dir:
            continue
        if fnmatch.fnmatchcase(part, rule.pattern):
            return True
    return False


def is_ignored_by_patterns(
    rel_path: str, patterns: list[GitignoreRule], is_dir: bool = False
) -> bool:
    """Verifica se um caminho é ignorado; a última regra que casa decide."""
    ignored = False
    for rule in patterns:
        if _rule_matches(rule, rel_path, is_dir):
            ignored = not rule.negated
    return ignored


def _could_reinclude(dir_rel: str, rules: list[GitignoreRule]) -> bool:
    """Há alguma negação que possa re-incluir algo dentro deste diretório?"""
    for rule in rules:
        if not rule.negated:
            continue
        if rule.base and not (dir_rel == rule.base or dir_rel.startswith(rule.base + "/")):
            continue
        if not rule.anchored:
            return True
        pattern_dir = rule.pattern.rsplit("/", 1)[0] if "/" in rule.pattern else ""
        base_prefix = f"{rule.base}/" if rule.base else ""
        full_pattern_dir = base_prefix + pattern_dir
        if full_pattern_dir.startswith(dir_rel) or dir_rel.startswith(full_pattern_dir):
            return True
    return False


def extract_symbols(lines: list[str]) -> list[str]:
    """Extrai nomes de funções, classes, tipos e headings de um trecho."""
    symbols: list[str] = []
    seen: set[str] = set()
    for line in lines:
        for pattern in SYMBOL_PATTERNS:
            match = pattern.match(line)
            if match:
                symbol = match.group(1).strip()
                if symbol and symbol not in seen:
                    seen.add(symbol)
                    symbols.append(symbol)
                break
    return symbols


def is_allowed_file(path: Path, config: NoetraConfig) -> bool:
    """Verifica se o arquivo deve ser indexado."""
    if path.name in KEY_FILE_NAMES or path.name == "Makefile":
        return True
    if path.name.lower().endswith(".env.example"):
        return ".env.example" in config.allowed_extensions
    if path.suffix.lower() in config.allowed_extensions:
        return True
    return False


def _extension_label(path: Path) -> str:
    if path.name.lower().endswith(".env.example"):
        return ".env.example"
    return path.suffix.lower() or path.name


def _is_binary(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return b"\x00" in handle.read(8192)
    except OSError:
        return True


def _inside_root(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
        return True
    except (ValueError, RuntimeError):
        return False


def _collect_candidates(
    root: Path, config: NoetraConfig
) -> tuple[dict[str, tuple[Path, int, int]], set[str], list[str]]:
    """Percorre o projeto e coleta arquivos candidatos à indexação.

    Retorna (candidatos rel -> (path, tamanho, mtime_ns), stack, key_files).
    Respeita diretórios ignorados, .gitignore (raiz e aninhados), não segue
    symlinks para fora da raiz e aplica extensão/tamanho máximos.
    """
    candidates: dict[str, tuple[Path, int, int]] = {}
    detected_stack: set[str] = set()
    key_files: list[str] = []
    ignored_dir_names = set(config.ignored_dirs) | {config.cache_dir_name}
    rules_by_dir: dict[str, list[GitignoreRule]] = {}

    def rules_for(rel_dir: str) -> list[GitignoreRule]:
        if not config.respect_gitignore:
            return []
        if rel_dir not in rules_by_dir:
            gitignore = root / rel_dir / ".gitignore" if rel_dir else root / ".gitignore"
            if gitignore.is_file() and _inside_root(gitignore, root):
                rules_by_dir[rel_dir] = parse_gitignore_lines(
                    gitignore.read_text(encoding="utf-8", errors="ignore").splitlines(),
                    base=rel_dir,
                )
            else:
                rules_by_dir[rel_dir] = []
        return rules_by_dir[rel_dir]

    def active_rules(rel_dir: str) -> list[GitignoreRule]:
        if not rel_dir:
            return rules_for("")
        parts = rel_dir.split("/")
        rules = list(rules_for(""))
        for end in range(1, len(parts) + 1):
            rules.extend(rules_for("/".join(parts[:end])))
        return rules

    for dirpath, dirnames, filenames in os.walk(root):
        current_dir = Path(dirpath)
        rel_dir = current_dir.relative_to(root).as_posix()
        if rel_dir == ".":
            rel_dir = ""
        rules = active_rules(rel_dir)

        filtered_dirs: list[str] = []
        for dirname in sorted(dirnames):
            dir_path = current_dir / dirname
            if dirname in ignored_dir_names:
                continue
            if dir_path.is_symlink():
                # Nunca descer por symlink de diretório (evita escapar da raiz
                # e ciclos); o conteúdo real é indexado pelo caminho real.
                continue
            rel_child = f"{rel_dir}/{dirname}" if rel_dir else dirname
            if rules and is_ignored_by_patterns(rel_child, rules, is_dir=True):
                if not _could_reinclude(rel_child, rules):
                    continue
            filtered_dirs.append(dirname)
        dirnames[:] = filtered_dirs

        for filename in sorted(filenames):
            file_path = current_dir / filename
            rel_path = f"{rel_dir}/{filename}" if rel_dir else filename

            if rules and is_ignored_by_patterns(rel_path, rules):
                continue
            if file_path.is_symlink() and not _inside_root(file_path, root):
                continue

            if filename in STACK_INDICATORS:
                detected_stack.add(STACK_INDICATORS[filename])
            if filename in KEY_FILE_NAMES:
                key_files.append(rel_path)

            if not is_allowed_file(file_path, config):
                continue
            try:
                stat = file_path.stat()
            except OSError:
                continue
            if stat.st_size > config.max_file_size_bytes:
                continue
            candidates[rel_path] = (file_path, stat.st_size, stat.st_mtime_ns)

    return candidates, detected_stack, sorted(key_files)


def list_indexable_files(root_path: str | Path, config: NoetraConfig) -> dict[str, list[int]]:
    """Manifesto leve (rel -> [tamanho, mtime_ns]) para checar frescor do cache."""
    root = Path(root_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Diretório de projeto não encontrado: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Caminho do projeto não é um diretório: {root}")
    candidates, _, _ = _collect_candidates(root, config)
    return {rel: [size, mtime] for rel, (_, size, mtime) in sorted(candidates.items())}


def scan_project(
    root_path: str | Path,
    config: NoetraConfig,
) -> tuple[list[DocumentChunk], ProjectMetadata]:
    """Percorre o diretório do projeto e gera chunks indexáveis + metadados."""
    root = Path(root_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Diretório de projeto não encontrado: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Caminho do projeto não é um diretório: {root}")

    candidates, detected_stack, key_files = _collect_candidates(root, config)
    chunks: list[DocumentChunk] = []
    extensions_counter: Counter[str] = Counter()
    indexed_files_list: list[str] = []
    step = config.chunk_size_lines - config.chunk_overlap_lines

    for rel_path in sorted(candidates):
        file_path, _, _ = candidates[rel_path]
        if _is_binary(file_path):
            continue
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if not text.strip():
            continue

        indexed_files_list.append(rel_path)
        extensions_counter[_extension_label(file_path)] += 1

        lines = text.splitlines()
        for start_idx in range(0, len(lines), step):
            end_idx = min(len(lines), start_idx + config.chunk_size_lines)
            slice_lines = lines[start_idx:end_idx]
            content = "\n".join(slice_lines).strip()
            if content:
                chunks.append(
                    DocumentChunk(
                        chunk_id=f"{rel_path}:{start_idx + 1}-{end_idx}",
                        file_path=rel_path,
                        start_line=start_idx + 1,
                        end_line=end_idx,
                        content=content,
                        symbols=extract_symbols(slice_lines),
                    )
                )
            if end_idx >= len(lines):
                break

    metadata = ProjectMetadata(
        root_path=str(root),
        total_files=len(indexed_files_list),
        total_chunks=len(chunks),
        detected_stack=sorted(detected_stack),
        extensions_count=dict(extensions_counter.most_common()),
        key_files=key_files,
        indexed_files=indexed_files_list,
        file_stats={rel: [size, mtime] for rel, (_, size, mtime) in sorted(candidates.items())},
    )
    return chunks, metadata
