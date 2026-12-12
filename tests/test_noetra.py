"""Testes unitários e de integração do agente Noetra."""

import json
import os
from pathlib import Path

import pytest

import noetra.synthesizer as synthesizer_module
from noetra import NoetraAgent, NoetraConfig
from noetra.cli import main as cli_main
from noetra.config import load_dotenv_file
from noetra.models import DocumentChunk, SearchResult
from noetra.retriever import tokenize
from noetra.synthesizer import ContextSynthesizer


def _create_sample_project(tmp_path: Path) -> Path:
    (tmp_path / "README.md").write_text(
        "# Atlas API\n\nServiço de autenticação JWT e processamento de pagamentos.\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "atlas-api"\nversion = "1.0.0"\n',
        encoding="utf-8",
    )
    (tmp_path / ".gitignore").write_text("ignored_dir/\n*.log\n", encoding="utf-8")

    ignored_dir = tmp_path / "ignored_dir"
    ignored_dir.mkdir()
    (ignored_dir / "secret.py").write_text("SECRET_TOKEN = 'do-not-index'\n", encoding="utf-8")
    (tmp_path / "debug.log").write_text("log line\n", encoding="utf-8")

    src = tmp_path / "src"
    src.mkdir()
    (src / "auth.py").write_text(
        "def verify_jwt_token(token: str) -> dict:\n"
        '    """Valida assinatura e expiração de tokens JWT."""\n'
        "    if not token:\n"
        "        raise ValueError('Token inválido')\n"
        "    return {'sub': 'user_123', 'role': 'admin'}\n",
        encoding="utf-8",
    )
    (src / "billing.py").write_text(
        "class InvoiceProcessor:\n"
        "    def charge_subscription(self, customer_id: str, amount_cents: int) -> bool:\n"
        "        return amount_cents > 0\n",
        encoding="utf-8",
    )
    return tmp_path


def test_index_respects_gitignore_and_metadata(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    agent = NoetraAgent(project, config=NoetraConfig(llm_provider="none"))
    meta = agent.index_project(persist=True)

    assert meta.total_files == 4
    assert meta.total_chunks >= 4
    assert "Python" in meta.detected_stack
    assert "README.md" in meta.key_files
    assert "ignored_dir/secret.py" not in meta.indexed_files
    assert (project / ".noetra" / "index.json").exists()


def test_search_accent_insensitive_and_symbols(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    agent = NoetraAgent(project, config=NoetraConfig(llm_provider="none"))
    results = agent.search("expiracao token JWT", top_k=2)

    assert len(results) >= 1
    assert results[0].chunk.file_path == "src/auth.py"
    assert "verify_jwt_token" in results[0].chunk.symbols


def test_search_with_path_filter(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    agent = NoetraAgent(project, config=NoetraConfig(llm_provider="none"))
    results = agent.search("JWT", top_k=5, path_filter="README")

    assert len(results) == 1
    assert results[0].chunk.file_path == "README.md"


def test_ask_returns_grounded_report(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    agent = NoetraAgent(project, config=NoetraConfig(llm_provider="none"))
    report = agent.ask("onde fica o processamento de subscription e invoice?", top_k=2)

    assert report.provider_used == "extractive"
    assert len(report.results) >= 1
    assert report.results[0].chunk.file_path == "src/billing.py"
    assert "src/billing.py" in report.answer


def test_dotenv_loader_and_cli(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    env_file = project / ".env"
    env_file.write_text("NOETRA_TEST_VAR=ok\n# comment\n", encoding="utf-8")

    loaded = load_dotenv_file(env_file)
    assert loaded["NOETRA_TEST_VAR"] == "ok"

    assert cli_main(["inspect", str(project)]) == 0
    assert cli_main(["tree", str(project)]) == 0
    assert cli_main(["ask", "JWT", "--path", str(project), "--json"]) == 0


# --- Regressões da v0.3.0 (bugs medidos na v0.2.0) ---


def _agent(project: Path, **kwargs) -> NoetraAgent:
    kwargs.setdefault("llm_provider", "none")
    return NoetraAgent(project, config=NoetraConfig(**kwargs))


def test_cli_missing_path_and_file_are_clean_errors(tmp_path: Path) -> None:
    assert cli_main(["inspect", str(tmp_path / "nao-existe")]) == 2
    file_path = tmp_path / "arquivo.py"
    file_path.write_text("x = 1\n", encoding="utf-8")
    assert cli_main(["inspect", str(file_path)]) == 2


def test_cli_empty_query_and_bad_top_k(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    assert cli_main(["ask", "", "--path", str(project)]) == 2
    assert cli_main(["search", "  ", "--path", str(project)]) == 2
    with pytest.raises(SystemExit):
        cli_main(["search", "jwt", "--path", str(project), "--top-k", "-1"])
    with pytest.raises(SystemExit):
        cli_main(["search", "jwt", "--path", str(project), "--top-k", "0"])


def test_search_validation_and_duplicate_terms(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    agent = _agent(project)
    with pytest.raises(ValueError):
        agent.search("")
    with pytest.raises(ValueError):
        agent.search("jwt", top_k=0)
    with pytest.raises(ValueError):
        agent.search("jwt", top_k=-1)
    single = agent.search("jwt")[0].score
    repeated = agent.search("jwt jwt jwt")[0].score
    assert single == pytest.approx(repeated)


def test_tokenize_acronyms() -> None:
    assert tokenize("JWTToken") == ["jwt", "token"]
    assert tokenize("verifyJWT") == ["verify", "jwt"]


def test_cache_detects_changed_and_new_files(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    _agent(project).index_project()
    (project / "src" / "auth.py").write_text(
        "def processar_reembolso():\n    return 'refund'\n", encoding="utf-8"
    )
    fresh = _agent(project)
    assert fresh.search("reembolso")[0].chunk.file_path == "src/auth.py"
    assert all(r.chunk.file_path != "src/auth.py" for r in fresh.search("verify_jwt_token"))
    (project / "src" / "novo.py").write_text(
        "def enviar_email():\n    return 'smtp'\n", encoding="utf-8"
    )
    assert _agent(project).search("smtp")[0].chunk.file_path == "src/novo.py"


def test_corrupt_or_foreign_cache_reindexes(tmp_path: Path) -> None:
    project = _create_sample_project(tmp_path)
    _agent(project).index_project()
    index_file = project / ".noetra" / "index.json"
    for payload in ("{quebrado", json.dumps(["lista"]), json.dumps({"chunks": []})):
        index_file.write_text(payload, encoding="utf-8")
        results = _agent(project).search("jwt")
        assert results and results[0].chunk.file_path == "src/auth.py"


def test_gitignore_negation_anchor_and_nested(tmp_path: Path) -> None:
    (tmp_path / "generated").mkdir()
    (tmp_path / "other" / "generated").mkdir(parents=True)
    (tmp_path / "sub").mkdir()
    (tmp_path / ".gitignore").write_text("/generated\n*.py\n!main.py\n", encoding="utf-8")
    (tmp_path / "generated" / "a.md").write_text("# gerado\n", encoding="utf-8")
    (tmp_path / "other" / "generated" / "b.md").write_text("# aninhado\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("def main(): pass\n", encoding="utf-8")
    (tmp_path / "other.py").write_text("def other(): pass\n", encoding="utf-8")
    (tmp_path / "sub" / ".gitignore").write_text("hidden.md\n", encoding="utf-8")
    (tmp_path / "sub" / "hidden.md").write_text("# oculto\n", encoding="utf-8")
    (tmp_path / "sub" / "visible.md").write_text("# visivel\n", encoding="utf-8")

    meta = _agent(tmp_path).index_project(persist=False)
    assert "generated/a.md" not in meta.indexed_files
    assert "other/generated/b.md" in meta.indexed_files
    assert "main.py" in meta.indexed_files
    assert "other.py" not in meta.indexed_files
    assert "sub/hidden.md" not in meta.indexed_files
    assert "sub/visible.md" in meta.indexed_files


def test_symlink_escaping_project_is_not_indexed(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("SENHA_EXTERNA = 'xyz'\n", encoding="utf-8")
    os.symlink(outside, project / "link.py")
    (project / "main.py").write_text("def main(): pass\n", encoding="utf-8")

    agent = _agent(project)
    meta = agent.index_project(persist=False)
    assert meta.indexed_files == ["main.py"]
    assert agent.search("SENHA_EXTERNA") == []


def test_binary_file_with_code_extension_is_skipped(tmp_path: Path) -> None:
    (tmp_path / "bin.py").write_bytes(b"\x00\x01binary\x00jwt\x00" * 10)
    (tmp_path / "ok.py").write_text("jwt = True\n", encoding="utf-8")
    meta = _agent(tmp_path).index_project(persist=False)
    assert meta.indexed_files == ["ok.py"]


def test_env_example_variants_indexed(tmp_path: Path) -> None:
    (tmp_path / "prod.env.example").write_text("CHAVE=exemplo\n", encoding="utf-8")
    meta = _agent(tmp_path).index_project(persist=False)
    assert meta.indexed_files == ["prod.env.example"]
    assert meta.extensions_count == {".env.example": 1}


def test_config_validation_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError):
        NoetraConfig(chunk_size_lines=0)
    with pytest.raises(ValueError):
        NoetraConfig(max_file_size_bytes=0)
    clamped = NoetraConfig(chunk_size_lines=5, chunk_overlap_lines=8)
    assert clamped.chunk_overlap_lines == 4
    assert NoetraConfig(llm_provider=" ollama ").llm_provider == "ollama"
    assert NoetraConfig(llm_provider="banana").llm_provider == "none"

    monkeypatch.setenv("NOETRA_CHUNK_SIZE", "12")
    monkeypatch.setenv("NOETRA_LLM_TIMEOUT", "3")
    monkeypatch.setenv("NOETRA_MAX_FILE_SIZE_BYTES", "abc")
    config = NoetraConfig()
    assert config.chunk_size_lines == 12
    assert config.llm_timeout_seconds == 3
    assert config.max_file_size_bytes == 512 * 1024


def test_dotenv_export_and_inline_comment(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "export NOETRA_A=1\nNOETRA_B=valor # comentario\nNOETRA_C='com # dentro'\n",
        encoding="utf-8",
    )
    loaded = load_dotenv_file(env_file)
    assert loaded == {"NOETRA_A": "1", "NOETRA_B": "valor", "NOETRA_C": "com # dentro"}


class _FakeResponse:
    def __init__(self, payload) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False


def _one_result() -> list[SearchResult]:
    chunk = DocumentChunk("a", "app.py", 1, 2, "jwt token", [])
    return [SearchResult(chunk, 1.0, ["jwt"])]


def test_llm_empty_or_malformed_response_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ollama = ContextSynthesizer(NoetraConfig(llm_provider="ollama"))
    for payload in ({"response": ""}, {"response": "  "}, ["lista"], {"outro": 1}):
        monkeypatch.setattr(
            synthesizer_module.urllib.request,
            "urlopen",
            lambda req, timeout=None, p=payload: _FakeResponse(p),
        )
        answer, provider = ollama.synthesize("jwt", _one_result())
        assert provider == "extractive"
        assert answer

    openai = ContextSynthesizer(NoetraConfig(llm_provider="openai", openai_api_key="chave-teste"))
    for payload in (
        {"choices": [{"message": {"content": ""}}]},
        {"choices": []},
        {"erro": "x"},
    ):
        monkeypatch.setattr(
            synthesizer_module.urllib.request,
            "urlopen",
            lambda req, timeout=None, p=payload: _FakeResponse(p),
        )
        answer, provider = openai.synthesize("jwt", _one_result())
        assert provider == "extractive"
        assert answer


def test_llm_valid_response_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        synthesizer_module.urllib.request,
        "urlopen",
        lambda req, timeout=None: _FakeResponse({"response": "Resposta do modelo."}),
    )
    synth = ContextSynthesizer(NoetraConfig(llm_provider="ollama"))
    answer, provider = synth.synthesize("jwt", _one_result())
    assert answer == "Resposta do modelo."
    assert provider.startswith("ollama:")


def test_tree_json(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    project = _create_sample_project(tmp_path)
    assert cli_main(["tree", str(project), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_files"] == len(payload["files"]) >= 1
