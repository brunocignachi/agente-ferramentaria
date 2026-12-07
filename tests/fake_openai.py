"""
Servidor que imita a API da OpenAI (chat/completions e embeddings) com regras
fixas, para testar a pilha inteira (AgentOS + MCP + RAG + confirmação) sem
chave de API e sem custo. NÃO é o modelo de verdade: só segue um roteiro.

    python tests/fake_openai.py      ->  http://127.0.0.1:8099/v1
"""

import hashlib
import json
import re
import time
import uuid

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()
DIM = 1536


# EMBEDDINGS: vetor "saco de palavras" com hash, só para a busca funcionar ===
def _vetor(texto: str, dim: int) -> list[float]:
    v = [0.0] * dim
    for palavra in re.findall(r"\w+", texto.lower()):
        if len(palavra) < 4:
            continue
        v[int(hashlib.md5(palavra.encode()).hexdigest(), 16) % dim] += 1.0
    norma = sum(x * x for x in v) ** 0.5 or 1.0
    return [x / norma for x in v]


@app.post("/v1/embeddings")
async def embeddings(req: Request):
    corpo = await req.json()
    entradas = corpo["input"] if isinstance(corpo["input"], list) else [corpo["input"]]
    dim = corpo.get("dimensions") or DIM
    return {
        "object": "list",
        "model": corpo.get("model"),
        "data": [{"object": "embedding", "index": i, "embedding": _vetor(t, dim)} for i, t in enumerate(entradas)],
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }


# CHAT: regras do roteiro ===================================================
def _texto(msg) -> str:
    c = msg.get("content")
    if isinstance(c, list):
        return " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return c or ""


def _tem_imagem(msg) -> bool:
    c = msg.get("content")
    return isinstance(c, list) and any(p.get("type") == "image_url" for p in c if isinstance(p, dict))


def _chamada(nome, args):
    return {"tool_calls": [{"id": f"call_{uuid.uuid4().hex[:8]}", "name": nome, "args": args}]}


def decidir(mensagens: list[dict]) -> dict:
    ultima = mensagens[-1]
    usuario = next(m for m in reversed(mensagens) if m["role"] == "user")
    pedido = _texto(usuario)

    if ultima["role"] == "tool":
        # Qual ferramenta gerou este resultado?
        id_chamada = ultima.get("tool_call_id")
        nome = None
        for m in reversed(mensagens):
            for tc in m.get("tool_calls") or []:
                if tc["id"] == id_chamada:
                    nome = tc["function"]["name"]
        resultado = _texto(ultima)

        if nome == "ler_desenho":
            numero = re.search(r"DESENHO:\s*(\S+)", resultado)
            peca = re.search(r"PE[ÇC]A:\s*([^\\\n\"]+?)\s*(?:MATERIAL|\\n|\"|$)", resultado)
            material = re.search(r"MATERIAL:\s*([^\\\n\"]+?)\s*(?:REV|\\n|\"|$)", resultado)
            arquivo = re.search(r"\[Desenho recebido: ([^\]]+)\]", pedido).group(1)
            qtd = int(re.search(r"(\d+)\s*pe[çc]as", pedido).group(1))
            prazo = re.search(r"\d{4}-\d{2}-\d{2}", pedido).group(0)
            return _chamada(
                "criar_solicitacao",
                {
                    "numero_desenho": numero.group(1) if numero else "SEM-NUMERO",
                    "quantidade": qtd,
                    "data_prazo": prazo,
                    "descricao": peca.group(1).strip() if peca else None,
                    "observacoes": f"Material: {material.group(1).strip()}" if material else None,
                    "processos": ["Torno", "Fresa"],
                    "arquivos": [arquivo],
                },
            )
        if nome == "criar_solicitacao":
            if '"id_solicitacao"' in resultado:
                ident = re.search(r'"id_solicitacao":\s*(\d+)', resultado).group(1)
                return {"text": f"Pronto! Solicitação #{ident} aberta com o desenho anexado."}
            return {"text": "Tudo bem, não abri. O que devo corrigir?"}
        if nome == "listar_solicitacoes":
            ident = re.search(r'"id":\s*(\d+)', resultado)
            if not ident:
                return {"text": "Não encontrei essa solicitação."}
            return _chamada("detalhar_solicitacao", {"id_solicitacao": int(ident.group(1))})
        if nome == "detalhar_solicitacao":
            dados = json.loads(resultado) if resultado.strip().startswith("{") else {}
            etapa = (dados.get("etapa_atual") or {}).get("processo")
            return {"text": f"Status: {dados.get('status')}. Etapa atual: {etapa}. Concluídas: {dados.get('etapas_concluidas')}."}
        if nome == "search_knowledge_base":
            trecho = "cancelar" if "Cancelar solicitação" in resultado else "nada"
            return {"text": f"Segundo o guia: use 'Cancelar solicitação' na página da peça. [{trecho}]"}
        if nome == "anexar_desenho":
            return {"text": "Desenho anexado."}
        return {"text": f"Resultado de {nome}: {resultado[:200]}"}

    if "[Desenho recebido:" in pedido and ".pdf" in pedido:
        arquivo = re.search(r"\[Desenho recebido: ([^\]]+)\]", pedido).group(1)
        return _chamada("ler_desenho", {"arquivo": arquivo})
    if "[Desenho recebido:" in pedido and _tem_imagem(usuario):
        arquivo = re.search(r"\[Desenho recebido: ([^\]]+)\]", pedido).group(1)
        ident = int(re.search(r"#(\d+)", pedido).group(1))
        return _chamada("anexar_desenho", {"id_solicitacao": ident, "arquivo": arquivo})
    if pedido.lower().startswith("como está"):
        return _chamada("listar_solicitacoes", {"busca": pedido.split()[-1].strip("?")})
    if "cancelo" in pedido.lower():
        return _chamada("search_knowledge_base", {"query": "como cancelar uma solicitação"})
    return {"text": "Olá! Posso abrir solicitações, consultar andamento e tirar dúvidas."}


def _resposta_completa(modelo, decisao):
    msg = {"role": "assistant", "content": decisao.get("text")}
    if "tool_calls" in decisao:
        msg["tool_calls"] = [
            {"id": t["id"], "type": "function", "function": {"name": t["name"], "arguments": json.dumps(t["args"])}}
            for t in decisao["tool_calls"]
        ]
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:8]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": modelo,
        "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if "tool_calls" in decisao else "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
    }


def _resposta_stream(modelo, decisao):
    base = {"id": f"chatcmpl-{uuid.uuid4().hex[:8]}", "object": "chat.completion.chunk", "created": int(time.time()), "model": modelo}

    def pedaco(delta, fim=None, uso=None):
        d = {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": fim}]}
        if uso:
            d["usage"] = uso
        return f"data: {json.dumps(d)}\n\n"

    def gerar():
        yield pedaco({"role": "assistant", "content": ""})
        if "tool_calls" in decisao:
            for i, t in enumerate(decisao["tool_calls"]):
                yield pedaco({"tool_calls": [{"index": i, "id": t["id"], "type": "function", "function": {"name": t["name"], "arguments": json.dumps(t["args"])}}]})
            yield pedaco({}, "tool_calls")
        else:
            for palavra in re.findall(r"\S+\s*", decisao["text"]):
                yield pedaco({"content": palavra})
            yield pedaco({}, "stop")
        yield f"data: {json.dumps({**base, 'choices': [], 'usage': {'prompt_tokens': 10, 'completion_tokens': 10, 'total_tokens': 20}})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(gerar(), media_type="text/event-stream")


@app.post("/v1/chat/completions")
async def chat(req: Request):
    corpo = await req.json()
    with open("/tmp/fake_openai_requests.jsonl", "a") as f:
        f.write(json.dumps({"tools": [t["function"]["name"] for t in corpo.get("tools", [])], "ultima": corpo["messages"][-1]}, default=str)[:3000] + "\n")
    decisao = decidir(corpo["messages"])
    if corpo.get("stream"):
        return _resposta_stream(corpo.get("model"), decisao)
    return JSONResponse(_resposta_completa(corpo.get("model"), decisao))


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8099, log_level="warning")
