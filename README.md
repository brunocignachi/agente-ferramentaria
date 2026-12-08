# Agente de IA da Ferramentaria

Trabalho da disciplina de Inteligência Artificial II (IFRS – Campus Farroupilha).

Agente que atende os usuários do sistema de solicitações da ferramentaria (o MVP do TCC) pelo
**Telegram** e por um **chat web (Streamlit)**:

1. **Abre solicitações a partir do desenho técnico.** O usuário manda o PDF ou a foto, o agente lê o
   carimbo (código, peça, material), completa com quantidade e prazo e, **depois da confirmação do
   usuário**, cria a solicitação no MVP com o roteiro e o desenho anexado.
2. **Informa o andamento.** "Como está o desenho EX-4471?" mostra o status, a etapa atual, o operador
   e se está atrasada.
3. **Tira dúvidas de uso** com base no guia do sistema (RAG). Exemplo: "como cancelo uma solicitação?".

## Arquitetura: Agentic RAG via MCP

```mermaid
flowchart LR
  TG[Bot Telegram] -->|HTTP| OS
  ST[Chat Streamlit] -->|HTTP| OS
  subgraph OS[AgentOS :7777]
    AG[Agente Agno<br/>LLM + memória SQLite]
  end
  AG -->|search_knowledge_base| RAG[(ChromaDB<br/>guia do sistema)]
  AG -->|MCP streamable-http| MCP[Servidor FastMCP :8000<br/>Ferramentaria-MCP]
  MCP -->|REST + JWT| API[API do MVP<br/>Node + PostgreSQL]
```

Relação com a aula (slide "Quando usar RAG, MCP ou ambos?"):

| Cenário do slide | Neste projeto |
|---|---|
| Base documental estática → **RAG** | Guia do sistema (`conhecimento/`) vetorizado no ChromaDB |
| APIs transacionais e bancos → **MCP Server** | `mcp_server.py` expõe a API do MVP como ferramentas FastMCP |
| Agente corporativo multi-fonte → **Agentic RAG via MCP** | `agente_os.py`: o agente decide sozinho entre buscar no guia e chamar o MCP |

### Ferramentas MCP (`mcp_server.py`)

| Ferramenta | O que faz |
|---|---|
| `listar_solicitacoes` | lista e filtra, com busca pelo número do desenho |
| `detalhar_solicitacao` | roteiro, etapa atual, operador, anexos, histórico |
| `listar_tipos_processo` | processos disponíveis (Torno, Fresa...) |
| `ler_desenho` | extrai o texto do carimbo de um PDF recebido |
| `criar_solicitacao` | cria e anexa os desenhos (**exige confirmação**) |
| `anexar_desenho` | anexa desenho a uma solicitação existente |

### Decisões de projeto

- **Human-in-the-loop nativo do Agno.** `criar_solicitacao` está em `requires_confirmation_tools`: o
  Agno pausa a execução antes de criar, o Streamlit e o Telegram mostram o resumo com os botões
  Confirmar / Corrigir e só então a execução continua. A confirmação não depende do modelo
  "lembrar" de perguntar.
- **Leitura do desenho.** Em PDF, a ferramenta MCP `ler_desenho` extrai o texto (desenhos de CAD
  costumam ter o carimbo como texto). Em foto, a imagem vai direto para o modelo (visão).
- **Arquivos só da pasta `recebidos/`.** O servidor MCP recusa qualquer caminho fora dela.
- **Validação dupla.** O MCP converte e confere os processos; o backend valida tudo de novo.
- **Escopo limitado.** O agente não cancela, exclui nem edita: isso fica no site.
- **Memória** das conversas em SQLite (`tmp/agente.db`), por sessão: cada chat do Telegram é uma sessão.

## Como rodar

Pré-requisitos: Python 3.12+, o backend do MVP rodando (local ou no Render) e uma chave **gratuita** do
Gemini: entre em [aistudio.google.com/apikey](https://aistudio.google.com/apikey) com a conta Google e
clique em *Create API key*. Não pede cartão.

```bash
cd ferramentaria-agente
uv sync                  # ou: python -m venv .venv && pip install -r requirements.txt
cp .env.example .env     # preencha GOOGLE_API_KEY, MVP_API_URL, MVP_EMAIL e MVP_SENHA
```

No site do MVP, crie como administrador um usuário **solicitante** para o agente (ex.:
`assistente@ferramentaria.local`) e coloque o e-mail e a senha dele no `.env`.

Depois, um comando sobe tudo na ordem certa e abre o chat no navegador (no Windows, dois cliques
no `iniciar.bat` fazem o mesmo):

```bash
python iniciar.py
```

Ou, se preferir, um terminal para cada parte:

```bash
python mcp_server.py           # 1. servidor MCP        -> http://127.0.0.1:8000/mcp
python agente_os.py            # 2. agente (AgentOS)    -> http://localhost:7777
streamlit run app_streamlit.py # 3. chat web            -> http://localhost:8501
python bot_telegram.py         # 4. bot do Telegram (opcional)
```

Na primeira execução, o `agente_os.py` vetoriza o guia no ChromaDB (`tmp/chromadb`). Para
reindexar depois de editar o guia, apague a pasta `tmp/`.

O AgentOS também funciona com o painel do Agno em [os.agno.com](https://os.agno.com): conecte em
`http://localhost:7777` para ver as sessões, a memória e as chamadas de ferramenta.

### Publicar no Render

O `render.yaml` cria um único serviço com as três partes (elas compartilham a pasta `recebidos/`).

1. Envie este repositório para o GitHub.
2. No Render, **New > Blueprint** e escolha o repositório.
3. Preencha `GOOGLE_API_KEY`, `MVP_API_URL`, `MVP_EMAIL`, `MVP_SENHA` e `CHAT_SENHA` (a senha que o
   chat pede ao abrir; invente uma).
4. Espere aparecer `Tudo no ar` nos logs e abra o link do serviço.

No plano gratuito, o serviço dorme sem uso e o disco é temporário: o histórico do chat some quando ele
reinicia, mas as solicitações criadas ficam no MVP. O bot do Telegram não sobe junto.

### Telegram

1. No Telegram, fale com o **@BotFather**, envie `/newbot` e copie o token para `TELEGRAM_BOT_TOKEN`.
2. Rode `python bot_telegram.py` e mande uma mensagem ao bot. Ele responde com o seu ID.
3. Coloque o ID em `TELEGRAM_USUARIOS_PERMITIDOS` e reinicie o bot. Como todos os chats usam a conta
   do agente no MVP, só os IDs liberados podem abrir solicitações.

### Trocar o modelo

O padrão é o **Gemini** (`gemini-3.6-flash` + embeddings `gemini-embedding-001`): gratuito, lê PDF e
foto e faz os embeddings do RAG. O plano gratuito tem limite de requisições por minuto e por dia; para
a disciplina sobra, mas se aparecer erro 429 é só esperar um pouco.

Outras opções no `.env`:

| PROVEDOR | Modelo padrão | Custo | Observação |
|---|---|---|---|
| `gemini` | gemini-3.6-flash | grátis | recomendado |
| `openai` | gpt-5-nano | pago | o dos exemplos do professor; embeddings da OpenAI |
| `groq` | openai/gpt-oss-120b | grátis | não lê foto; usa os embeddings do Gemini |
| `nvidia` | nemotron-3-super | créditos grátis | o do slide; usa os embeddings do Gemini |

Ao trocar de embedder (Gemini ↔ OpenAI), o guia é vetorizado de novo numa coleção separada.

## Roteiro de demonstração

1. No chat, anexe o PDF do desenho e escreva: *preciso de 10 peças até dia 20, torno e fresa*.
2. O agente chama `ler_desenho`, mostra o resumo e pausa. Abra "Processo" para mostrar as ferramentas.
3. Clique em Confirmar e abrir e mostre a solicitação criada no site do MVP, com o PDF anexado.
4. Pergunte *como está o desenho EX-4471?* (MCP: listar → detalhar).
5. Pergunte *como eu cancelo uma solicitação?* (RAG no guia).
6. Repita o passo 1 pelo Telegram.

## Testes

`tests/teste_ponta_a_ponta.py` roda 10 cenários contra a pilha real (backend, MCP, AgentOS,
Streamlit e bot), usando o modelo **simulado** `tests/fake_openai.py`. Assim os testes não gastam
créditos. Para rodar, aponte o agente para o simulador no `.env` (`PROVEDOR=openai`,
`OPENAI_API_KEY=sk-fake` e `OPENAI_BASE_URL=http://127.0.0.1:8099/v1`), suba `tests/fake_openai.py`, o MVP e os passos 1 e 2,
e execute `python tests/teste_ponta_a_ponta.py`.

## Problemas comuns

- **O agente diz que não tem a ferramenta / não consegue consultar:** o `mcp_server.py` não estava
  rodando quando o `agente_os.py` subiu. Suba o MCP primeiro e reinicie o agente.
- **"Login no MVP falhou":** confira `MVP_EMAIL`/`MVP_SENHA` e se o backend está no ar.
- **Erro 429:** limite do plano gratuito; espere um minuto.

## Estrutura

```
iniciar.py             sobe tudo com um comando (local e Render)
render.yaml            configuração do Render
mcp_server.py          servidor FastMCP sobre a API do MVP
agente_os.py           agente Agno + RAG (ChromaDB) + memória (SQLite) + AgentOS
cliente_agentos.py     cliente HTTP do AgentOS (usado pelas interfaces)
app_streamlit.py       chat web
bot_telegram.py        bot do Telegram
.streamlit/, assets/    tema, ícone e estilo do chat web
conhecimento/          documentos do RAG (guia do sistema)
tests/                 modelo simulado e teste de ponta a ponta
```
