# Noetra

[![CI](https://github.com/allyxzs/noetra-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/allyxzs/noetra-agent/actions/workflows/ci.yml)
![versão](https://img.shields.io/badge/vers%C3%A3o-0.3.0-blue)
![Python](https://img.shields.io/badge/Python-3.10--3.12-blue)
![testes](https://img.shields.io/badge/testes-20_passando-brightgreen)
![cobertura](https://img.shields.io/badge/cobertura-88%25-brightgreen)
![dependências](https://img.shields.io/badge/depend%C3%AAncias-0-brightgreen)
![idioma](https://img.shields.io/badge/idioma-pt--BR-green)
![licença](https://img.shields.io/badge/licen%C3%A7a-MIT-lightgrey)

**Noetra** é um agente leve de pesquisa de contexto de projetos: ele indexa o seu código, recupera os trechos mais relevantes para uma pergunta (com arquivo, linhas e símbolos) e sintetiza uma resposta fundamentada nas evidências.

Roda **100% offline por padrão**, usando apenas a biblioteca padrão do Python (ranqueamento BM25 + boost de símbolos/caminhos), e integra opcionalmente **Ollama** ou **APIs compatíveis com OpenAI** para a síntese.

![Demonstração do Noetra: inspect, search, ask e testes](assets/demo.gif)

---

## Recursos

- **Scanner com `.gitignore` de verdade:** regras da raiz e aninhadas, negação (`!arquivo`), âncora (`/gerado`), padrões só-diretório e `**`; ignora `node_modules`, `.git`, `.venv`, `dist` etc., detecta a stack e extrai símbolos (Python, JS/TS, Rust, Go, Markdown).
- **Segurança do índice:** symlinks que apontam para fora do projeto nunca são indexados e arquivos binários com extensão de código são pulados.
- **Recuperação BM25 insensível a acentos:** tokenização ciente de `camelCase`, siglas (`JWTToken` → `jwt` + `token`), `snake_case` e diacríticos (`autenticacao` == `autenticação`), com boost para caminhos e símbolos. Termos repetidos na consulta não inflam o score.
- **Cache persistente com frescor:** o índice em `.noetra/index.json` guarda um manifesto (tamanho + mtime de cada arquivo); arquivo novo, removido ou alterado invalida o cache e reindexa sozinho — nada de responder com conteúdo velho. Cache corrompido ou de outro projeto também é descartado sem crash, e a escrita é atômica.
- **Síntese flexível com fallback honesto:** modo extrativo offline (`none`), Ollama local ou OpenAI-compatible. Provedor fora do ar, resposta vazia ou malformada caem para o resumo extrativo, e o `provider_used` diz quem respondeu de verdade.
- **Configuração por ambiente:** `.env` do projeto (com `export`, aspas e comentários inline) e variáveis `NOETRA_*` para chunk, timeout e limites, com avisos claros em vez de falhas silenciosas.
- **CLI e SDK Python:** `noetra` ou `python -m noetra`, saída em JSON para pipelines e outros agentes, erros limpos com exit 2 (sem traceback).

---

## Capturas

Inspecionando e indexando um projeto:

![noetra inspect](assets/print-inspect.png)

Busca insensível a acentos com citações de arquivo e linha:

![noetra search](assets/print-search.png)

Pergunta contextualizada no modo extrativo offline:

![noetra ask](assets/print-ask.png)

Suíte de testes e cobertura:

![pytest com cobertura](assets/print-testes.png)

---

## Instalação

```bash
git clone https://github.com/allyxzs/noetra-agent.git
cd noetra-agent
pip install -e .
```

Para desenvolvimento (testes, cobertura e linter):

```bash
pip install -e ".[dev]"
```

---

## Uso rápido (CLI)

### 1. Inspecionar e indexar um projeto
```bash
noetra inspect ./meu-projeto
noetra tree ./meu-projeto          # lista os arquivos indexados
noetra tree ./meu-projeto --json
noetra index ./meu-projeto --json  # metadados estruturados
```

### 2. Pesquisar trechos relevantes
```bash
noetra search "autenticacao JWT" --path ./meu-projeto --top-k 5
noetra search "invoice" --path ./meu-projeto --filter billing --json
```

### 3. Fazer uma pergunta contextualizada
```bash
# Modo offline (extrativo)
noetra ask "Onde ficam as regras de cobrança?" --path ./meu-projeto

# Com Ollama local
noetra ask "Explique o fluxo de autenticação" --path ./meu-projeto --provider ollama --model llama3.2

# Saída estruturada em JSON (ideal para pipelines e outros agentes)
noetra ask "Qual é a arquitetura do projeto?" --path ./meu-projeto --json
```

O cache em `.noetra/index.json` é reutilizado enquanto estiver fresco; use `--reindex` para forçar uma nova indexação.

---

## Uso como SDK (Python)

```python
from noetra import NoetraAgent, NoetraConfig

config = NoetraConfig(llm_provider="none")
agent = NoetraAgent(project_path="./meu-projeto", config=config)

report = agent.ask("Como o índice de busca é salvo em disco?", top_k=3)
print(report.answer)

for item in report.results:
    print(item.chunk.file_path, item.chunk.start_line, item.score)
```

---

## Configuração (.env)

Copie `.env.example` para `.env` na raiz do projeto consultado e ajuste:

```env
# Provedor de síntese: none | ollama | openai
NOETRA_LLM_PROVIDER=none
NOETRA_LLM_MODEL=llama3.2
OLLAMA_BASE_URL=http://localhost:11434
OPENAI_API_KEY=
OPENAI_BASE_URL=https://api.openai.com/v1

# Indexação e limites (opcionais)
NOETRA_CHUNK_SIZE=40
NOETRA_CHUNK_OVERLAP=8
NOETRA_MAX_FILE_SIZE_BYTES=524288
NOETRA_LLM_TIMEOUT=45
NOETRA_RESPECT_GITIGNORE=true
```

Apenas o `.env` do próprio projeto é lido. Valores inválidos geram aviso no stderr e caem para o padrão, em vez de quebrar ou serem ignorados em silêncio.

---

## Testes e Lint

```bash
ruff check src tests
ruff format --check src tests
pytest -q --cov=noetra
```

São **20 testes** (88% de cobertura), incluindo regressões de cache velho/corrompido, gitignore com negação/âncora/aninhado, symlink escapando do projeto, arquivo binário, config inválida e fallback de LLM com respostas vazias/malformadas (via stub HTTP — nenhum provedor real é chamado nos testes).

---

## Limites honestos

- **Ollama/OpenAI reais não foram testados** nesta versão: a síntese com LLM foi verificada com stub HTTP e provedor fora do ar (fallback). Com um servidor de verdade, confira modelo e endpoint.
- A busca é **BM25 lexical**, não embeddings: sinônimos sem termo em comum não são encontrados, e consultas só com stopwords retornam vazio.
- O suporte a `.gitignore` cobre o subconjunto comum (negação, âncora, só-diretório, `*`, `?`, `**`, arquivos aninhados), mas não é 100% da especificação do Git (ex.: escapes com `\#`/`\!` e espaços escapados no fim da linha).
- Arquivos acima do limite de tamanho (512 KB por padrão) e binários ficam fora do índice; o cache vive em `.noetra/` dentro do projeto.
- A resposta extrativa lista evidências com citações; ela não interpreta o código como um LLM faria.

---

## Licença

Distribuído sob a licença MIT. Consulte o arquivo `LICENSE` para mais detalhes.
