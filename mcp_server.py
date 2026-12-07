"""
Servidor MCP da Ferramentaria (FastMCP)
=======================================

Expõe o sistema de solicitações do MVP (API REST em Node/Express) como
ferramentas MCP padronizadas. Qualquer agente compatível com MCP (Agno,
LangChain, Claude Desktop...) pode usar estas ferramentas sem conhecer a API.

    python mcp_server.py        ->  http://localhost:8000/mcp

O servidor entra no MVP com a conta definida em MVP_EMAIL / MVP_SENHA e guarda
o token JWT. As regras de permissão do backend valem para essa conta.
"""

import os
from pathlib import Path
from typing import Literal, Optional

import requests
from dotenv import load_dotenv
from fastmcp import FastMCP
from pypdf import PdfReader

load_dotenv()

API_URL = os.getenv("MVP_API_URL", "http://localhost:3000/api").rstrip("/")
MVP_EMAIL = os.getenv("MVP_EMAIL", "")
MVP_SENHA = os.getenv("MVP_SENHA", "")
# Pasta onde o Streamlit e o bot do Telegram salvam os desenhos recebidos.
PASTA_RECEBIDOS = Path(os.getenv("PASTA_RECEBIDOS", Path(__file__).parent / "recebidos")).resolve()

# Mesmos formatos aceitos pelo backend (ferramentaria-backend/src/middleware/upload.js).
EXTENSOES_ACEITAS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".dwg", ".dxf", ".step", ".stp", ".iges", ".igs"}
MAX_LISTA = 15

mcp = FastMCP("Ferramentaria-MCP")


# =============================================================================
# Cliente da API do MVP
# =============================================================================
class ErroApi(Exception):
    pass


_token: Optional[str] = None


def _login() -> str:
    global _token
    if not MVP_EMAIL or not MVP_SENHA:
        raise ErroApi("Configure MVP_EMAIL e MVP_SENHA no .env do agente.")
    r = requests.post(f"{API_URL}/auth/login", json={"email": MVP_EMAIL, "senha": MVP_SENHA}, timeout=30)
    if not r.ok:
        raise ErroApi(f"Login no MVP falhou: {r.json().get('erro', r.status_code)}")
    _token = r.json()["token"]
    return _token


def _api(metodo: str, caminho: str, **kwargs):
    """Chama a API com o JWT; se o token expirou (401), entra de novo e repete."""
    for tentativa in range(2):
        token = _token or _login()
        try:
            r = requests.request(
                metodo, f"{API_URL}{caminho}", headers={"Authorization": f"Bearer {token}"}, timeout=60, **kwargs
            )
        except requests.RequestException as e:
            raise ErroApi(f"Não foi possível falar com o sistema: {e}") from e
        if r.status_code == 401 and tentativa == 0:
            _login()
            continue
        if r.status_code == 204:
            return None
        dados = r.json() if r.content else None
        if not r.ok:
            raise ErroApi((dados or {}).get("erro", f"Erro {r.status_code} na API."))
        return dados


def _data(valor) -> Optional[str]:
    return str(valor)[:10] if valor else None


def _resumo(s: dict) -> dict:
    descricao = s.get("descricao") or ""
    return {
        "id": s["id_solicitacao"],
        "numero_desenho": s["numero_desenho"],
        "descricao": descricao[:120] + ("…" if len(descricao) > 120 else ""),
        "quantidade": s["quantidade"],
        "prioridade": s["prioridade"],
        "status": s["status"],
        "prazo": _data(s.get("data_prazo")),
        "aberta_em": _data(s.get("data_abertura")),
        "solicitante": s.get("nome_solicitante"),
    }


def _arquivo_recebido(nome: str) -> Path:
    """Só aceita arquivos da pasta de recebidos (nunca um caminho qualquer do disco)."""
    caminho = (PASTA_RECEBIDOS / Path(nome).name).resolve()
    if caminho.parent != PASTA_RECEBIDOS or not caminho.is_file():
        raise ErroApi(f"Arquivo '{nome}' não encontrado entre os desenhos recebidos.")
    if caminho.suffix.lower() not in EXTENSOES_ACEITAS:
        raise ErroApi(f"O sistema não aceita arquivos {caminho.suffix or 'sem extensão'}.")
    return caminho


def _anexar(id_solicitacao: int, nome: str) -> dict:
    caminho = _arquivo_recebido(nome)
    # O nome salvo tem um prefixo único (ex.: "a1b2c3_desenho.pdf"); no sistema vai o nome original.
    nome_original = caminho.name.split("_", 1)[1] if "_" in caminho.name else caminho.name
    with caminho.open("rb") as f:
        return _api("POST", f"/solicitacoes/{id_solicitacao}/anexos", files={"arquivo": (nome_original, f)})


def _tipos_ativos() -> list[dict]:
    return [t for t in _api("GET", "/tipos-processo") if t["ativo"]]


# =============================================================================
# Ferramentas MCP
# =============================================================================
@mcp.tool()
def listar_solicitacoes(
    status: Optional[Literal["aberta", "em_andamento", "concluida", "cancelada"]] = None,
    prioridade: Optional[Literal["urgente", "alta", "normal", "baixa"]] = None,
    busca: Optional[str] = None,
) -> dict:
    """Lista solicitações de fabricação, ordenadas por prioridade e prazo.

    Args:
        status: filtra pelo status da solicitação.
        prioridade: filtra pela prioridade.
        busca: trecho do número do desenho ou da descrição da peça (ex.: "1234", "eixo").
    """
    params = {k: v for k, v in {"status": status, "prioridade": prioridade}.items() if v}
    lista = _api("GET", "/solicitacoes", params=params)
    if busca:
        termo = busca.lower()
        lista = [s for s in lista if termo in f"{s['numero_desenho']} {s.get('descricao') or ''}".lower()]
    return {"total": len(lista), "mostrando": min(len(lista), MAX_LISTA), "solicitacoes": [_resumo(s) for s in lista[:MAX_LISTA]]}


@mcp.tool()
def detalhar_solicitacao(id_solicitacao: int) -> dict:
    """Mostra o andamento de uma solicitação: roteiro de etapas com status e operador,
    etapa atual, anexos e as últimas mudanças do histórico.

    Args:
        id_solicitacao: número (id) da solicitação.
    """
    s = _api("GET", f"/solicitacoes/{id_solicitacao}")
    etapas = [
        {
            "ordem": p["ordem_execucao"],
            "processo": p["nome_tipo_processo"],
            "status": p["status"],
            "operador": p.get("nome_operador"),
            "inicio": _data(p.get("data_inicio")),
            "conclusao": _data(p.get("data_conclusao")),
        }
        for p in s.get("processos", [])
    ]
    atual = next((e for e in etapas if e["status"] == "em_andamento"), None) or next(
        (e for e in etapas if e["status"] == "pendente"), None
    )
    return {
        **_resumo(s),
        "descricao": s.get("descricao"),
        "observacoes": s.get("observacoes"),
        "concluida_em": _data(s.get("data_conclusao")),
        "etapas": etapas,
        "etapa_atual": atual,
        "etapas_concluidas": f"{sum(e['status'] == 'concluido' for e in etapas)} de {len(etapas)}",
        "anexos": [a["nome_arquivo"] for a in s.get("anexos", [])],
        "ultimas_mudancas": [
            {
                "quando": h["alterado_em"],
                "o_que": f"etapa {h['ordem_execucao']} ({h['nome_tipo_processo']})" if h["entidade"] == "processo" else "solicitação",
                "de": h["status_anterior"],
                "para": h["status_novo"],
                "por": h.get("nome_usuario"),
            }
            for h in s.get("historico", [])[-5:]
        ],
    }


@mcp.tool()
def listar_tipos_processo() -> list[dict]:
    """Lista os processos de fabricação disponíveis na ferramentaria (ex.: Torno, Fresa, Retífica)."""
    return [{"id": t["id_tipo_processo"], "nome": t["nome"], "descricao": t.get("descricao")} for t in _tipos_ativos()]


@mcp.tool()
def ler_desenho(arquivo: str) -> dict:
    """Extrai o texto de um desenho técnico em PDF recebido do usuário (carimbo, notas,
    código, material, revisão). Use para preencher a solicitação a partir do desenho.

    Args:
        arquivo: nome do arquivo recebido, exatamente como informado na mensagem.
    """
    caminho = _arquivo_recebido(arquivo)
    if caminho.suffix.lower() != ".pdf":
        return {"arquivo": caminho.name, "texto": None, "aviso": "Só PDFs têm o texto extraído. Imagens são lidas pelo próprio modelo."}
    leitor = PdfReader(caminho)
    texto = "\n".join((pagina.extract_text() or "") for pagina in leitor.pages[:5]).strip()
    return {
        "arquivo": caminho.name,
        "paginas": len(leitor.pages),
        "texto": texto[:6000] or None,
        "aviso": None if texto else "O PDF não tem texto selecionável (provavelmente escaneado). Pergunte os dados ao usuário.",
    }


@mcp.tool()
def criar_solicitacao(
    numero_desenho: str,
    quantidade: int,
    data_prazo: str,
    prioridade: Literal["urgente", "alta", "normal", "baixa"] = "normal",
    descricao: Optional[str] = None,
    observacoes: Optional[str] = None,
    processos: Optional[list[str]] = None,
    arquivos: Optional[list[str]] = None,
) -> dict:
    """Abre uma nova solicitação de fabricação no sistema e anexa os desenhos.
    Esta ação pede confirmação do usuário antes de ser executada.

    Args:
        numero_desenho: código/número do desenho técnico (até 50 caracteres).
        quantidade: quantidade de peças (1 a 10000).
        data_prazo: prazo de entrega no formato AAAA-MM-DD.
        prioridade: urgente, alta, normal ou baixa. Use "normal" se o usuário não disser.
        descricao: nome ou descrição da peça.
        observacoes: material, revisão, tratamento térmico etc.
        processos: roteiro na ordem de execução, pelos nomes (ex.: ["Torno", "Fresa"]).
        arquivos: nomes dos desenhos recebidos na conversa, para anexar.
    """
    # Converte os nomes dos processos em ids (sem diferenciar maiúsculas/acentos simples).
    roteiro = []
    if processos:
        tipos = {t["nome"].strip().lower(): t["id_tipo_processo"] for t in _tipos_ativos()}
        desconhecidos = [p for p in processos if p.strip().lower() not in tipos]
        if desconhecidos:
            return {"ok": False, "erro": f"Processos inexistentes: {', '.join(desconhecidos)}. Disponíveis: {', '.join(tipos)}."}
        roteiro = [{"id_tipo_processo": tipos[p.strip().lower()]} for p in processos]

    for nome in arquivos or []:
        _arquivo_recebido(nome)  # valida antes de criar, para não deixar solicitação sem o desenho

    criada = _api(
        "POST",
        "/solicitacoes",
        json={
            "numero_desenho": numero_desenho,
            "quantidade": quantidade,
            "data_prazo": data_prazo,
            "prioridade": prioridade,
            "descricao": descricao,
            "observacoes": observacoes,
            "processos": roteiro,
        },
    )
    enviados, falhas = [], []
    for nome in arquivos or []:
        try:
            enviados.append(_anexar(criada["id_solicitacao"], nome)["nome_arquivo"])
        except ErroApi as e:
            falhas.append({"arquivo": nome, "erro": str(e)})

    return {
        "ok": True,
        "id_solicitacao": criada["id_solicitacao"],
        "numero_desenho": criada["numero_desenho"],
        "status": criada["status"],
        "prazo": _data(criada.get("data_prazo")),
        "etapas_no_roteiro": len(criada.get("processos", [])),
        "anexos_enviados": enviados,
        "anexos_com_falha": falhas,
    }


@mcp.tool()
def anexar_desenho(id_solicitacao: int, arquivo: str) -> dict:
    """Anexa um desenho recebido na conversa a uma solicitação que já existe.

    Args:
        id_solicitacao: número (id) da solicitação.
        arquivo: nome do arquivo recebido, exatamente como informado na mensagem.
    """
    anexo = _anexar(id_solicitacao, arquivo)
    return {"ok": True, "id_solicitacao": id_solicitacao, "anexo": anexo["nome_arquivo"]}


if __name__ == "__main__":
    PASTA_RECEBIDOS.mkdir(parents=True, exist_ok=True)
    mcp.run(transport="http", host="127.0.0.1", port=int(os.getenv("MCP_PORT", "8000")))
