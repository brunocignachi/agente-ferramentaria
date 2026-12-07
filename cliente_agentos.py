"""
Cliente HTTP do AgentOS, usado pelo Streamlit e pelo bot do Telegram.

Os dois conversam com o agente pela API do AgentOS (como no exemplo3/exemplo4
da aula), então o agente roda num lugar só e as interfaces são "magras".
"""

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

AGENT_OS_URL = os.getenv("AGENT_OS_URL", "http://localhost:7777").rstrip("/")
AGENT_ID = "agente_ferramentaria"
PASTA_RECEBIDOS = Path(os.getenv("PASTA_RECEBIDOS", Path(__file__).parent / "recebidos")).resolve()

EXTENSOES_ACEITAS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".dwg", ".dxf", ".step", ".stp", ".iges", ".igs"}
# Imagens que o modelo consegue "ver"; vão junto na execução, além de ficarem salvas.
IMAGENS_VISIVEIS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


@dataclass
class Resposta:
    status: str  # COMPLETED, PAUSED, ERROR...
    texto: str
    run_id: str
    pendentes: list = field(default_factory=list)  # ferramentas esperando confirmação
    ferramentas: list = field(default_factory=list)  # ferramentas executadas, para mostrar o "processo"

    @property
    def aguardando_confirmacao(self) -> bool:
        return self.status == "PAUSED" and bool(self.pendentes)


def _converter(dados: dict) -> Resposta:
    tools = dados.get("tools") or []
    return Resposta(
        status=dados.get("status", ""),
        texto=dados.get("content") or "",
        run_id=dados.get("run_id", ""),
        pendentes=[t for t in tools if t.get("requires_confirmation") and t.get("confirmed") is None],
        ferramentas=[
            {"nome": t["tool_name"], "argumentos": t.get("tool_args"), "resultado": (t.get("result") or "")[:1500]}
            for t in tools
            if t.get("result") is not None
        ],
    )


def _post(caminho: str, dados: dict, arquivos=None) -> Resposta:
    r = requests.post(f"{AGENT_OS_URL}{caminho}", data={**dados, "stream": "false"}, files=arquivos, timeout=300)
    if not r.ok:
        raise RuntimeError(f"AgentOS respondeu {r.status_code}: {r.text[:300]}")
    return _converter(r.json())


# DESENHOS ===================================================================
def salvar_recebido(nome_original: str, conteudo: bytes) -> str:
    """Salva o desenho na pasta compartilhada com o servidor MCP e devolve o nome salvo."""
    nome = Path(nome_original).name
    extensao = Path(nome).suffix.lower()
    if extensao not in EXTENSOES_ACEITAS:
        raise ValueError(f"O sistema não aceita arquivos {extensao or 'sem extensão'}. Aceitos: {', '.join(sorted(EXTENSOES_ACEITAS))}")
    seguro = re.sub(r"[^\w.\-]", "_", nome)[-80:]
    PASTA_RECEBIDOS.mkdir(parents=True, exist_ok=True)
    salvo = f"{uuid.uuid4().hex[:6]}_{seguro}"
    (PASTA_RECEBIDOS / salvo).write_bytes(conteudo)
    return salvo


def mensagem_com_desenho(texto: str, nome_salvo: str) -> str:
    """O agente encontra o arquivo pelo marcador [Desenho recebido: ...]."""
    return f"{texto.strip()}\n\n[Desenho recebido: {nome_salvo}]".strip()


# AGENTE =====================================================================
def executar(mensagem: str, session_id: str, user_id: str, desenhos: list[str] | None = None) -> Resposta:
    """Envia uma mensagem ao agente. 'desenhos' são nomes já salvos com salvar_recebido."""
    arquivos = []
    for nome in desenhos or []:
        mime = IMAGENS_VISIVEIS.get(Path(nome).suffix.lower())
        if mime:
            arquivos.append(("files", (nome, (PASTA_RECEBIDOS / nome).read_bytes(), mime)))
    for nome in desenhos or []:
        mensagem = mensagem_com_desenho(mensagem, nome)
    return _post(
        f"/agents/{AGENT_ID}/runs",
        {"message": mensagem or "Segue o desenho.", "session_id": session_id, "user_id": user_id},
        arquivos or None,
    )


def continuar(resposta: Resposta, session_id: str, user_id: str, confirmar: bool, observacao: str | None = None) -> Resposta:
    """Responde à pausa de confirmação (human-in-the-loop) e retoma a execução."""
    ferramentas = []
    for t in resposta.pendentes:
        t = dict(t, confirmed=confirmar)
        if not confirmar:
            # O Agno entrega esta nota ao modelo como resultado da ferramenta. Ela precisa dizer que nada
            # foi criado; só com o texto do usuário, o modelo pode responder "criada com sucesso".
            t["confirmation_note"] = (
                "NÃO EXECUTADO: a solicitação NÃO foi criada, o usuário não confirmou. Pergunte o que ele quer corrigir."
            )
        ferramentas.append(t)
    nova = _post(
        f"/agents/{AGENT_ID}/runs/{resposta.run_id}/continue",
        {"tools": json.dumps(ferramentas), "session_id": session_id, "user_id": user_id},
    )
    if observacao and not confirmar:
        # A correção vai como mensagem do usuário: o modelo a segue melhor do que como resultado de ferramenta.
        nova = executar(
            f"{observacao}\n\n[Aviso do sistema: a solicitação ainda não foi criada. Se a mensagem acima for uma "
            "correção, chame criar_solicitacao agora com todos os dados anteriores (inclusive os arquivos) e a "
            "correção aplicada, sem pedir confirmação por texto. Se for uma desistência, não chame.]",
            session_id,
            user_id,
        )
    if not confirmar and not nova.aguardando_confirmacao:
        # Aviso fixo, que não depende do modelo: sem confirmação, nada é criado.
        nova.texto = f"ℹ️ A solicitação ainda não foi criada.\n\n{nova.texto}"
    return nova


# TEXTO PARA O USUÁRIO =======================================================
def _data_br(iso: str) -> str:
    partes = str(iso).split("-")
    return "/".join(reversed(partes)) if len(partes) == 3 else str(iso)


def resumo_confirmacao(resposta: Resposta) -> str:
    """Resumo da solicitação que o agente quer abrir, para o usuário confirmar."""
    linhas = []
    for t in resposta.pendentes:
        a = t.get("tool_args") or {}
        if t["tool_name"] != "criar_solicitacao":
            linhas.append(f"Executar {t['tool_name']} com {a}?")
            continue
        linhas += [
            "Confira a solicitação antes de abrir:",
            f"- Desenho: {a.get('numero_desenho')}",
            f"- Peça: {a.get('descricao') or '(sem descrição)'}",
            f"- Quantidade: {a.get('quantidade')}",
            f"- Prazo: {_data_br(a.get('data_prazo'))}",
            f"- Prioridade: {a.get('prioridade') or 'normal'}",
        ]
        if a.get("processos"):
            linhas.append(f"- Roteiro: {' → '.join(a['processos'])}")
        if a.get("observacoes"):
            linhas.append(f"- Observações: {a['observacoes']}")
        if a.get("arquivos"):
            linhas.append(f"- Anexos: {', '.join(n.split('_', 1)[-1] for n in a['arquivos'])}")
    return "\n".join(linhas)
