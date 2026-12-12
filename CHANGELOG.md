# Changelog

## 0.3.0 — 2026-12-12

Super update com bugs caçados por medição na v0.2.0 e corrigidos:

### Corrigido
- **Cache velho respondia busca**: depois de editar um arquivo, a busca achava o conteúdo removido e não achava o novo. O índice agora guarda um manifesto (tamanho + mtime) e reindexa sozinho quando algo muda, entra ou sai.
- **Cache corrompido derrubava tudo**: JSON quebrado, formato errado ou metadados de outro projeto geravam traceback. Agora o cache inválido é descartado e o projeto é reindexado; a escrita do índice é atômica.
- **Symlink escapava do projeto**: um link simbólico para fora da raiz era indexado e o conteúdo externo aparecia nas respostas. Symlinks para fora e diretórios symlink nunca são seguidos.
- **`.gitignore` incompleto**: negação (`!main.py`), âncora (`/gerado`) e `.gitignore` aninhados eram ignorados. Agora são respeitados, com `*` sem cruzar `/` e suporte a `**`.
- **Arquivo binário com extensão de código** (ex.: `bin.py` com bytes nulos) era indexado como texto. Agora é detectado e pulado.
- **CLI com traceback cru**: caminho inexistente ou arquivo no lugar do diretório explodiam; consulta vazia e `--top-k` negativo/zero eram aceitos em silêncio (top-k negativo devolvia “todos menos o último”). Agora erros limpos com exit 2 e validação de argumentos.
- **`python -m noetra` não existia**: adicionado `__main__.py`.
- **Resposta vazia do LLM era “sucesso”**: Ollama/OpenAI retornando texto vazio ou payload malformado produziam resposta vazia creditada ao provedor. Agora cai para o resumo extrativo.
- **Configuração silenciosamente ignorada**: provedor com espaços/caixa (`" ollama "`) ou desconhecido caía no extrativo sem aviso; variáveis de chunk/timeout/tamanho não eram lidas; `chunk_size` 0/negativo gerava índice vazio sem erro. Agora há normalização, avisos e validação.
- **`.env` limitado**: prefixo `export` quebrava a chave e comentário inline entrava no valor. Ambos suportados; apenas o `.env` do próprio projeto é lido.
- **Busca**: termos repetidos na consulta inflavam o score; siglas coladas (`JWTToken`) não casavam com “jwt”. Ambos corrigidos.
- `prod.env.example` não era indexado (só o nome exato `.env.example`).

### Adicionado
- `noetra tree --json`.
- Variáveis `NOETRA_CHUNK_SIZE`, `NOETRA_CHUNK_OVERLAP`, `NOETRA_MAX_FILE_SIZE_BYTES`, `NOETRA_LLM_TIMEOUT` e `NOETRA_RESPECT_GITIGNORE`.
- Testes: 5 → 20 (88% de cobertura), incluindo regressões de todos os itens acima; `pytest-cov` nas dependências de desenvolvimento.
- README com capturas reais (demo.gif + prints) e limites honestos.

### Limites
- Ollama/OpenAI reais não testados (stub HTTP + provedor fora do ar).
- Busca lexical BM25, sem embeddings; `.gitignore` cobre o subconjunto comum, não 100% da especificação do Git.

## 0.2.0

- Correções de lint (ruff) e upgrade do Noetra para v0.2.0.

## 0.1.0

- Lançamento inicial do agente de pesquisa de contexto Noetra.
