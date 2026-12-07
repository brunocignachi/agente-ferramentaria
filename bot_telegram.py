"""
Bot do Telegram do agente da ferramentaria.

    python bot_telegram.py

Crie o bot no @BotFather e coloque o token em TELEGRAM_BOT_TOKEN. O bot usa
long polling, então não precisa de ngrok nem de endereço público.
"""

import os
import re
import time

import requests
from dotenv import load_dotenv

import cliente_agentos as agente

load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
API = f"https://api.telegram.org/bot{TOKEN}"
# Todos os chats agem com a conta do MVP configurada no servidor MCP. Por isso,
# libere só quem pode abrir solicitações (IDs separados por vírgula).
PERMITIDOS = {int(i) for i in re.findall(r"-?\d+", os.getenv("TELEGRAM_USUARIOS_PERMITIDOS", ""))}

pendentes: dict[int, agente.Resposta] = {}  # chat -> execução pausada esperando confirmação
BOTOES = {"inline_keyboard": [[{"text": "✅ Confirmar", "callback_data": "sim"}, {"text": "✏️ Corrigir", "callback_data": "nao"}]]}


def telegram(metodo: str, **params):
    r = requests.post(f"{API}/{metodo}", json=params, timeout=60)
    dados = r.json()
    if not dados.get("ok"):
        raise RuntimeError(f"Telegram {metodo}: {dados.get('description')}")
    return dados["result"]


def enviar(chat_id: int, texto: str, botoes=None):
    # O agente responde em markdown; no Telegram vai como texto simples.
    texto = re.sub(r"\*\*(.+?)\*\*", r"\1", texto or "...")
    for i in range(0, len(texto), 4000):
        extra = {"reply_markup": botoes} if botoes and i + 4000 >= len(texto) else {}
        telegram("sendMessage", chat_id=chat_id, text=texto[i : i + 4000], **extra)


def baixar(file_id: str) -> bytes:
    caminho = telegram("getFile", file_id=file_id)["file_path"]
    return requests.get(f"https://api.telegram.org/file/bot{TOKEN}/{caminho}", timeout=120).content


def responder(chat_id: int, resposta: agente.Resposta):
    if resposta.aguardando_confirmacao:
        pendentes[chat_id] = resposta
        enviar(chat_id, agente.resumo_confirmacao(resposta) + "\n\nPosso abrir?", BOTOES)
    else:
        pendentes.pop(chat_id, None)
        enviar(chat_id, resposta.texto)


def ids(chat_id: int, de: dict) -> tuple[str, str]:
    return f"telegram-{chat_id}", f"telegram-{de.get('id')}"


def tratar_mensagem(msg: dict):
    chat_id = msg["chat"]["id"]
    if msg["chat"].get("type") != "private":
        return
    if PERMITIDOS and chat_id not in PERMITIDOS:
        enviar(chat_id, f"Acesso não liberado. Seu ID é {chat_id}; peça para incluí-lo em TELEGRAM_USUARIOS_PERMITIDOS.")
        return

    texto = msg.get("text") or msg.get("caption") or ""
    if texto.startswith("/start"):
        enviar(chat_id, "Olá! Sou o assistente da ferramentaria.\n\n"
                        "- Mande o desenho (PDF ou foto) com a quantidade e o prazo para abrir uma solicitação\n"
                        "- Pergunte o andamento: \"como está o desenho EX-4471?\"\n"
                        "- Tire dúvidas: \"como cancelo uma solicitação?\"")
        return

    session_id, user_id = ids(chat_id, msg.get("from", {}))
    telegram("sendChatAction", chat_id=chat_id, action="typing")

    # Desenho anexado (documento ou foto)
    desenhos = []
    if msg.get("document"):
        doc = msg["document"]
        if (doc.get("file_size") or 0) > 20 * 1024 * 1024:
            return enviar(chat_id, "O arquivo passa de 20 MB, o limite do sistema.")
        try:
            desenhos.append(agente.salvar_recebido(doc.get("file_name") or "desenho", baixar(doc["file_id"])))
        except ValueError as e:
            return enviar(chat_id, str(e))
    elif msg.get("photo"):
        foto = msg["photo"][-1]  # o maior tamanho
        desenhos.append(agente.salvar_recebido(f"foto_{msg['message_id']}.jpg", baixar(foto["file_id"])))

    if chat_id in pendentes and not desenhos:
        # Texto enquanto espera confirmação = recusa com a correção pedida.
        resposta = agente.continuar(pendentes.pop(chat_id), session_id, user_id, confirmar=False, observacao=texto)
    else:
        pendentes.pop(chat_id, None)
        resposta = agente.executar(texto, session_id, user_id, desenhos=desenhos)
    responder(chat_id, resposta)


def tratar_botao(callback: dict):
    chat_id = callback["message"]["chat"]["id"]
    telegram("answerCallbackQuery", callback_query_id=callback["id"])
    # Tira os botões da mensagem para não serem clicados duas vezes.
    telegram("editMessageReplyMarkup", chat_id=chat_id, message_id=callback["message"]["message_id"],
             reply_markup={"inline_keyboard": []})
    pendente = pendentes.pop(chat_id, None)
    if not pendente:
        return enviar(chat_id, "Essa confirmação já foi respondida.")
    session_id, user_id = ids(chat_id, callback.get("from", {}))
    telegram("sendChatAction", chat_id=chat_id, action="typing")
    responder(chat_id, agente.continuar(pendente, session_id, user_id, confirmar=callback.get("data") == "sim"))


def main():
    if not TOKEN:
        raise SystemExit("Defina TELEGRAM_BOT_TOKEN no .env")
    bot = telegram("getMe")
    telegram("deleteWebhook")
    print(f"Bot @{bot['username']} ouvindo. AgentOS: {agente.AGENT_OS_URL}")
    offset = 0
    while True:
        try:
            atualizacoes = telegram("getUpdates", offset=offset, timeout=30, allowed_updates=["message", "callback_query"])
        except Exception as e:  # noqa: BLE001
            print("Erro no polling:", e)
            time.sleep(5)
            continue
        for att in atualizacoes:
            offset = att["update_id"] + 1
            try:
                if "message" in att:
                    tratar_mensagem(att["message"])
                elif "callback_query" in att:
                    tratar_botao(att["callback_query"])
            except Exception as e:  # noqa: BLE001
                print("Erro ao tratar mensagem:", e)
                chat = (att.get("message") or att.get("callback_query", {}).get("message") or {}).get("chat", {}).get("id")
                if chat:
                    try:
                        enviar(chat, "Ocorreu um erro. Tente de novo em instantes.")
                    except Exception:  # noqa: BLE001
                        pass


if __name__ == "__main__":
    main()
