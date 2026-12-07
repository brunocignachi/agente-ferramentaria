"""
Teste de ponta a ponta: backend do MVP + servidor MCP + AgentOS + clientes,
com o modelo de IA simulado (tests/fake_openai.py) para não gastar créditos.

Pré-requisitos rodando:
  - backend do MVP (com seed) e a conta MVP_EMAIL criada como solicitante
  - python tests/fake_openai.py
  - python mcp_server.py
  - python agente_os.py   (com OPENAI_BASE_URL=http://127.0.0.1:8099/v1 no .env)

    python tests/teste_ponta_a_ponta.py
"""

import asyncio
import io
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.chdir(RAIZ)
load_dotenv()

import cliente_agentos as agente  # noqa: E402

API = os.getenv("MVP_API_URL", "http://localhost:3000/api")
SUFIXO = str(int(time.time()))[-5:]
ok = 0


def caso(nome):
    def decorador(fn):
        global ok
        fn()
        ok += 1
        print(f"  ✓ {nome}")
        return fn
    return decorador


def token_admin():
    r = requests.post(f"{API}/auth/login", json={"email": "admin@ferramentaria.local", "senha": "admin123"})
    return r.json()["token"]


def mvp(caminho):
    return requests.get(f"{API}{caminho}", headers={"Authorization": f"Bearer {token_admin()}"}).json()


def pdf_desenho(numero: str) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(842, 595))
    c.drawString(510, 120, f"DESENHO: {numero}   REV: B")
    c.drawString(510, 100, "PEÇA: Eixo de transmissão   MATERIAL: Aço SAE 1045")
    c.save()
    return buf.getvalue()


DESENHO = f"EX-{SUFIXO}"
estado = {}
print("Teste ponta a ponta contra", agente.AGENT_OS_URL, "e", API)


@caso("PDF: agente lê o carimbo via MCP e PAUSA pedindo confirmação")
def _():
    salvo = agente.salvar_recebido(f"{DESENHO}.pdf", pdf_desenho(DESENHO))
    r = agente.executar("preciso de 10 peças até 2026-12-20, torno e fresa", f"teste-{SUFIXO}", "teste", desenhos=[salvo])
    assert r.aguardando_confirmacao, r
    assert [f["nome"] for f in r.ferramentas] == ["ler_desenho"], r.ferramentas
    resumo = agente.resumo_confirmacao(r)
    for trecho in (DESENHO, "Eixo de transmissão", "20/12/2026", "Torno → Fresa", f"{DESENHO}.pdf"):
        assert trecho in resumo, (trecho, resumo)
    assert not [s for s in mvp("/solicitacoes") if s["numero_desenho"] == DESENHO], "não pode criar antes da confirmação"
    estado["pausada"] = r


@caso("confirmar: cria no MVP com roteiro, observações e o PDF anexado")
def _():
    r = agente.continuar(estado["pausada"], f"teste-{SUFIXO}", "teste", confirmar=True)
    assert r.status == "COMPLETED" and "aberta" in r.texto, r
    s = next(s for s in mvp("/solicitacoes") if s["numero_desenho"] == DESENHO)
    det = mvp(f"/solicitacoes/{s['id_solicitacao']}")
    assert det["quantidade"] == 10 and str(det["data_prazo"]).startswith("2026-12-20")
    assert det["observacoes"] == "Material: Aço SAE 1045"
    assert [p["nome_tipo_processo"] for p in det["processos"]] == ["Torno", "Fresa"]
    assert [a["nome_arquivo"] for a in det["anexos"]] == [f"{DESENHO}.pdf"]
    estado["id"] = s["id_solicitacao"]


@caso("recusar: nada é criado e o agente pergunta o que corrigir")
def _():
    numero = f"RX-{SUFIXO}"
    salvo = agente.salvar_recebido(f"{numero}.pdf", pdf_desenho(numero))
    r = agente.executar("preciso de 3 peças até 2026-12-22", f"teste2-{SUFIXO}", "teste", desenhos=[salvo])
    assert r.aguardando_confirmacao
    r = agente.continuar(r, f"teste2-{SUFIXO}", "teste", confirmar=False, observacao="o prazo é dia 23")
    assert "corrigir" in r.texto, r.texto
    assert not [s for s in mvp("/solicitacoes") if s["numero_desenho"] == numero]


@caso("consulta de andamento pelo número do desenho (listar → detalhar)")
def _():
    r = agente.executar(f"como está o desenho {DESENHO}?", f"teste3-{SUFIXO}", "teste")
    assert "Etapa atual: Torno" in r.texto and "0 de 2" in r.texto, r.texto
    assert [f["nome"] for f in r.ferramentas] == ["listar_solicitacoes", "detalhar_solicitacao"]


@caso("RAG: dúvida de uso é respondida pela base de conhecimento (ChromaDB)")
def _():
    r = agente.executar("como cancelo uma solicitação?", f"teste4-{SUFIXO}", "teste")
    assert [f["nome"] for f in r.ferramentas] == ["search_knowledge_base"]
    assert "[cancelar]" in r.texto, r.texto  # o trecho certo do guia foi recuperado


@caso("foto: vai como imagem para o modelo e é anexada a uma solicitação existente")
def _():
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c63f8ffff3f0005fe02fea7d8d0a30000000049454e44ae426082")
    salvo = agente.salvar_recebido("foto_revisao.png", png)
    r = agente.executar(f"anexa na #{estado['id']}", f"teste5-{SUFIXO}", "teste", desenhos=[salvo])
    assert r.texto == "Desenho anexado.", r
    assert len(mvp(f"/solicitacoes/{estado['id']}")["anexos"]) == 2


@caso("salvar_recebido recusa formato que o sistema não aceita")
def _():
    try:
        agente.salvar_recebido("virus.exe", b"x")
    except ValueError as e:
        assert "não aceita" in str(e)
    else:
        raise AssertionError("deveria recusar .exe")


@caso("MCP: ferramentas expostas e arquivo fora da pasta de recebidos é bloqueado")
def _():
    from fastmcp import Client

    async def verificar():
        async with Client(os.getenv("MCP_URL", "http://127.0.0.1:8000/mcp")) as c:
            nomes = sorted(t.name for t in await c.list_tools())
            assert nomes == sorted(["listar_solicitacoes", "detalhar_solicitacao", "listar_tipos_processo",
                                    "ler_desenho", "criar_solicitacao", "anexar_desenho"]), nomes
            r = await c.call_tool("ler_desenho", {"arquivo": "../.env"}, raise_on_error=False)
            assert r.is_error and "não encontrado" in str(r.content)
            r = await c.call_tool("criar_solicitacao", {"numero_desenho": "Z", "quantidade": 1, "data_prazo": "2026-12-30",
                                                        "processos": ["Solda"]}, raise_on_error=False)
            assert "Processos inexistentes" in str(r.content)

    asyncio.run(verificar())


@caso("Telegram: PDF → botões de confirmação → ✅ cria a solicitação")
def _():
    import bot_telegram as bot

    numero = f"TG-{SUFIXO}"
    enviados = []

    def telegram_falso(metodo, **params):
        if metodo == "sendMessage":
            enviados.append(params)
        if metodo == "getFile":
            return {"file_path": "x"}
        return True

    bot.telegram = telegram_falso
    bot.baixar = lambda file_id: pdf_desenho(numero)
    bot.PERMITIDOS = {111}

    bot.tratar_mensagem({"chat": {"id": 999, "type": "private"}, "from": {"id": 999}, "message_id": 1, "text": "oi"})
    assert "Acesso não liberado" in enviados[-1]["text"]

    bot.tratar_mensagem({"chat": {"id": 111, "type": "private"}, "from": {"id": 111}, "message_id": 2,
                         "caption": "preciso de 4 peças até 2026-12-28",
                         "document": {"file_id": "f1", "file_name": f"{numero}.pdf", "file_size": 100}})
    assert "Posso abrir?" in enviados[-1]["text"] and enviados[-1]["reply_markup"] == bot.BOTOES
    assert 111 in bot.pendentes

    bot.tratar_botao({"id": "cb1", "data": "sim", "from": {"id": 111},
                      "message": {"message_id": 3, "chat": {"id": 111}}})
    assert "aberta" in enviados[-1]["text"], enviados[-1]
    assert [s for s in mvp("/solicitacoes") if s["numero_desenho"] == numero]


@caso("Streamlit: pergunta no chat e confirmação pelo botão")
def _():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(RAIZ / "app_streamlit.py"), default_timeout=120).run()
    at.chat_input[0].set_value(f"como está o desenho {DESENHO}?").run()
    assert "Etapa atual: Torno" in at.chat_message[-1].markdown[-1].value

    # Simula uma execução pausada e clica em "Confirmar".
    numero = f"ST-{SUFIXO}"
    salvo = agente.salvar_recebido(f"{numero}.pdf", pdf_desenho(numero))
    sessao = at.session_state["session_id"]
    at.session_state["pendente"] = agente.executar("preciso de 2 peças até 2026-12-29", sessao, "web", desenhos=[salvo])
    at.run()
    botao = next(b for b in at.button if b.label == "✅ Confirmar e abrir")
    botao.click().run()
    assert "aberta" in at.chat_message[-1].markdown[-1].value
    assert [s for s in mvp("/solicitacoes") if s["numero_desenho"] == numero]


print(f"\n{ok} casos passaram.")
