"""
Chat web do agente (Streamlit), no formato do exemplo4 da aula.

    streamlit run app_streamlit.py
"""

import hmac
import os
import uuid
from pathlib import Path

import streamlit as st

import cliente_agentos as agente

ASSETS = Path(__file__).parent / "assets"
st.set_page_config(page_title="Agente da Ferramentaria", page_icon=str(ASSETS / "icone.svg"))
st.html(f"<style>{(ASSETS / 'estilo.css').read_text(encoding='utf-8')}</style>")
st.title("Agente da Ferramentaria")
st.caption("Abra solicitações a partir do desenho, consulte o andamento e tire dúvidas sobre o sistema.")

# 0 - Senha de acesso (só quando CHAT_SENHA está definida, como no Render) ===
CHAT_SENHA = os.getenv("CHAT_SENHA", "")
if CHAT_SENHA and not st.session_state.get("liberado"):
    with st.form("acesso"):
        senha = st.text_input("Senha de acesso", type="password")
        enviou = st.form_submit_button("Entrar", type="primary")
    if enviou:
        if hmac.compare_digest(senha.encode(), CHAT_SENHA.encode()):
            st.session_state.liberado = True
            st.rerun()
        st.error("Senha incorreta.")
    st.stop()

# 1 - Estado da sessão ======================================================
if "session_id" not in st.session_state:
    st.session_state.session_id = f"web-{uuid.uuid4().hex[:8]}"
    st.session_state.mensagens = []
    st.session_state.pendente = None  # resposta pausada esperando confirmação
USER_ID = "web"

with st.sidebar:
    st.html('<div class="marca">Ferramentaria</div><div class="marca-sub">Gestão de Solicitações</div>')
    if st.button("Nova conversa", use_container_width=True):
        for chave in ("session_id", "mensagens", "pendente"):
            st.session_state.pop(chave, None)
        st.rerun()
    st.markdown(
        "**Exemplos**\n"
        "- Anexe o PDF do desenho e escreva: *preciso de 10 peças até dia 20, torno e fresa*\n"
        "- *Como está o desenho EX-4471?*\n"
        "- *Quais solicitações estão atrasadas?*\n"
        "- *Como eu cancelo uma solicitação?*"
    )
    st.caption(f"Conversa {st.session_state.session_id}")


def registrar(resposta: agente.Resposta):
    """Guarda a resposta do agente no histórico da tela."""
    if resposta.aguardando_confirmacao:
        st.session_state.pendente = resposta
        texto = agente.resumo_confirmacao(resposta)
    else:
        st.session_state.pendente = None
        texto = resposta.texto
    st.session_state.mensagens.append({"role": "assistant", "content": texto, "processo": resposta.ferramentas})


def chamar(funcao, *args, **kwargs):
    try:
        with st.spinner("Consultando..."):
            registrar(funcao(*args, **kwargs))
    except Exception as e:  # noqa: BLE001 - mostra qualquer falha na tela
        st.session_state.mensagens.append({"role": "assistant", "content": f"**Erro:** {e}"})


# 2 - Histórico ==============================================================
for msg in st.session_state.mensagens:
    with st.chat_message(msg["role"]):
        if msg.get("processo"):
            with st.expander("Processo (ferramentas usadas)", expanded=False):
                st.json(msg["processo"])
        st.markdown(msg["content"])

# 3 - Confirmação (human-in-the-loop) =======================================
if st.session_state.pendente:
    col1, col2 = st.columns(2)
    if col1.button("Confirmar e abrir", type="primary", use_container_width=True):
        pendente = st.session_state.pendente
        st.session_state.mensagens.append({"role": "user", "content": "Confirmado"})
        chamar(agente.continuar, pendente, st.session_state.session_id, USER_ID, confirmar=True)
        st.rerun()
    if col2.button("Corrigir", use_container_width=True):
        pendente = st.session_state.pendente
        st.session_state.mensagens.append({"role": "user", "content": "Quero corrigir"})
        chamar(agente.continuar, pendente, st.session_state.session_id, USER_ID, confirmar=False)
        st.rerun()
    st.caption("Ou escreva abaixo o que deve mudar.")

# 4 - Entrada do usuário =====================================================
entrada = st.chat_input(
    "Escreva sua mensagem ou anexe o desenho...",
    accept_file="multiple",
    file_type=sorted(e.strip(".") for e in agente.EXTENSOES_ACEITAS),
    max_upload_size=20,
)
if entrada:
    texto = entrada.text or ""
    nomes = [arquivo.name for arquivo in entrada.files]
    st.session_state.mensagens.append(
        {"role": "user", "content": texto + ("\n\nAnexo: " + ", ".join(nomes) if nomes else "")}
    )
    try:
        salvos = [agente.salvar_recebido(a.name, a.getvalue()) for a in entrada.files]
    except ValueError as e:
        st.session_state.mensagens.append({"role": "assistant", "content": f"**Erro:** {e}"})
        st.rerun()

    if st.session_state.pendente and not salvos:
        # Texto durante a confirmação = recusa com a correção pedida.
        chamar(agente.continuar, st.session_state.pendente, st.session_state.session_id, USER_ID,
               confirmar=False, observacao=texto)
    else:
        st.session_state.pendente = None
        chamar(agente.executar, texto, st.session_state.session_id, USER_ID, desenhos=salvos)
    st.rerun()
