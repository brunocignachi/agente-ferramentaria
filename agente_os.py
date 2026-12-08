"""
Agente da Ferramentaria (Agno + AgentOS)
========================================

Agentic RAG via MCP:
  - RAG ......... base de conhecimento (ChromaDB) com o guia do sistema
  - MCP ......... ferramentas do servidor FastMCP (mcp_server.py) sobre a API do MVP
  - Memória ..... histórico das conversas em SQLite
  - HITL ........ "criar_solicitacao" só roda depois que o usuário confirma

    python mcp_server.py      # 1º terminal (porta 8000)
    python agente_os.py       # 2º terminal (porta 7777)
"""

import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge.chunking.document import DocumentChunking
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reader.markdown_reader import MarkdownReader
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from agno.vectordb.chroma import ChromaDb
from dotenv import load_dotenv

load_dotenv()

# gemini (gratuito), openai, groq ou nvidia
PROVEDOR = os.getenv("PROVEDOR", "gemini").lower()
MODELO_PADRAO = {
    "gemini": "gemini-3.6-flash",
    "openai": "gpt-5-nano",
    "groq": "openai/gpt-oss-120b",
    "nvidia": "nvidia/nemotron-3-super-120b-a12b",
}
MODELO = os.getenv("MODELO") or MODELO_PADRAO.get(PROVEDOR, "gemini-3.6-flash")
# Embeddings do RAG: gemini (gratuito) ou openai. Groq e NVIDIA usam os do Gemini.
EMBEDDER = os.getenv("EMBEDDER") or ("openai" if PROVEDOR == "openai" else "gemini")
MCP_URL = os.getenv("MCP_URL", "http://127.0.0.1:8000/mcp")


# MODELO ===================================================================
# Provedores gratuitos às vezes respondem 503 (sobrecarga) ou 429 (limite): tenta de novo
# 3 vezes, esperando 2, 4 e 8 segundos, antes de devolver o erro ao usuário.
REPETICOES = {"retries": 3, "delay_between_retries": 2, "exponential_backoff": True}


def criar_modelo():
    """Troque de provedor pelo .env, sem mexer no código."""
    if PROVEDOR == "gemini":
        from agno.models.google import Gemini

        return Gemini(id=MODELO, **REPETICOES)
    if PROVEDOR == "groq":
        from agno.models.groq import Groq

        return Groq(id=MODELO, **REPETICOES)
    if PROVEDOR == "nvidia":
        from agno.models.nvidia import Nvidia

        return Nvidia(id=MODELO, **REPETICOES)
    from agno.models.openai import OpenAIChat

    return OpenAIChat(id=MODELO, **REPETICOES)


# STORAGE ==================================================================
db = SqliteDb(db_file="tmp/agente.db")


# RAG ======================================================================
def criar_embedder():
    if EMBEDDER == "openai":
        return OpenAIEmbedder(id=os.getenv("MODELO_EMBEDDING", "text-embedding-3-small"))
    from agno.knowledge.embedder.google import GeminiEmbedder

    return GeminiEmbedder(id=os.getenv("MODELO_EMBEDDING", "gemini-embedding-001"))


vector_db = ChromaDb(
    # Uma coleção por embedder: vetores de modelos diferentes não podem se misturar.
    collection=f"guia_ferramentaria_{EMBEDDER}",
    path="tmp/chromadb",
    embedder=criar_embedder(),
    persistent_client=True,
)
knowledge = Knowledge(
    name="Guia do sistema da ferramentaria",
    vector_db=vector_db,
    contents_db=db,
)


# MCP ======================================================================
ferramentaria_mcp = MCPTools(
    transport="streamable-http",
    url=MCP_URL,
    # Human-in-the-loop: o Agno pausa a execução antes de criar a solicitação e
    # só continua quando o usuário confirma (no Streamlit ou no Telegram).
    requires_confirmation_tools=["criar_solicitacao"],
    timeout_seconds=60,
)


# AGENTE ===================================================================
INSTRUCOES = [
    "Você é o assistente da ferramentaria metalmecânica. Atende solicitantes pelo Telegram e pelo chat web.",
    "Você faz três coisas: (1) abre solicitações de fabricação a partir do desenho técnico, "
    "(2) informa o andamento das solicitações e (3) tira dúvidas sobre o uso do sistema.",
    # Abrir solicitação
    "Para abrir uma solicitação são obrigatórios: número do desenho, quantidade e prazo. Opcionais: prioridade "
    "(padrão normal), descrição da peça, observações (material, revisão, tratamento) e roteiro de processos.",
    "Quando a mensagem disser que um desenho foi recebido: se for PDF, chame ler_desenho com o nome do arquivo; "
    "se for imagem, leia a imagem anexada. Procure no carimbo o número/código do desenho, o nome da peça, o "
    "material e a revisão, e diga ao usuário o que encontrou.",
    "Nunca invente valores. Se faltar um campo obrigatório ou algo estiver ilegível, pergunte.",
    "Converta datas relativas (sexta, dia 15, daqui a 10 dias) para AAAA-MM-DD usando a data atual.",
    "Se o usuário citar processos, use os nomes de listar_tipos_processo no campo processos.",
    "Quando tiver os dados, chame criar_solicitacao passando em 'arquivos' os nomes dos desenhos recebidos. "
    "O sistema pede a confirmação do usuário automaticamente; não peça confirmação por texto antes.",
    "Se o usuário recusar a criação sem dizer o motivo, pergunte o que deve ser corrigido. Se ele já disser a "
    "correção, chame criar_solicitacao de novo com os dados corrigidos.",
    "Só diga que a solicitação foi criada se criar_solicitacao tiver devolvido o id dela, e informe esse id.",
    # Consultas
    "Para andamento, use listar_solicitacoes (com 'busca' para achar pelo número do desenho) e "
    "detalhar_solicitacao. Informe status, etapa atual e operador, etapas concluídas, prazo e se está "
    "atrasada (prazo antes de hoje e não concluída).",
    # RAG
    "Para dúvidas sobre como o sistema funciona (perfis, status, prioridade, cancelamento, anexos, OTD), "
    "busque na base de conhecimento antes de responder e responda com base nela.",
    # Limites e estilo
    "Você não cancela, não exclui e não edita solicitações: oriente a usar o site para isso.",
    "Responda em português do Brasil, de forma curta e direta, própria para celular. Datas em DD/MM/AAAA. "
    "Não use tabelas nem emojis.",
]

agente = Agent(
    id="agente_ferramentaria",
    name="Agente da Ferramentaria",
    model=criar_modelo(),
    tools=[ferramentaria_mcp],
    knowledge=knowledge,
    search_knowledge=True,
    db=db,
    add_history_to_context=True,
    num_history_runs=6,
    add_datetime_to_context=True,
    timezone_identifier="America/Sao_Paulo",
    instructions=INSTRUCOES,
    markdown=True,
    debug_mode=os.getenv("DEBUG", "false").lower() == "true",
)


# AGENTOS ==================================================================
agent_os = AgentOS(
    id="ferramentaria-os",
    name="Ferramentaria AgentOS",
    agents=[agente],
)
app = agent_os.get_app()


# RUN ======================================================================
if __name__ == "__main__":
    knowledge.insert(
        name="Guia do sistema",
        path="conhecimento/",
        # Pedaços (chunks) de ~1200 caracteres, quebrados nos parágrafos: a busca devolve só o trecho do assunto.
        reader=MarkdownReader(chunking_strategy=DocumentChunking(chunk_size=1200)),
        metadata={"fonte": "guia_do_sistema", "tipo": "manual"},
        skip_if_exists=True,
    )
    agent_os.serve(app="agente_os:app", host=os.getenv("AGENT_HOST", "0.0.0.0"), port=int(os.getenv("AGENT_PORT", "7777")))
