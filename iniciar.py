"""
Sobe o agente inteiro com um comando só: MCP -> AgentOS -> chat web.

    python iniciar.py

Serve para o computador local (abre o navegador) e para o Render (usa a porta da variável PORT).
Cada parte só sobe quando a anterior está respondendo. Se uma cair, todas são encerradas.
"""

import os
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).parent
load_dotenv(RAIZ / ".env")

NO_RENDER = bool(os.getenv("RENDER"))  # o Render define esta variável sozinho
PORTA_MCP = int(os.getenv("MCP_PORT", "8000"))
PORTA_AGENTE = int(os.getenv("AGENT_PORT", "7777"))
PORTA_CHAT = int(os.getenv("PORT", "8501"))
ESPERA_MAXIMA = 300  # segundos para cada parte responder

processos: dict[str, subprocess.Popen] = {}


def porta_aberta(porta: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", porta)) == 0


def conferir_processos():
    for nome, processo in processos.items():
        if processo.poll() is not None:
            raise RuntimeError(f"{nome} parou (código {processo.returncode}). Veja o erro acima.")


def subir(nome: str, comando: list[str], porta: int, ambiente: dict):
    print(f"[iniciar] Subindo {nome} na porta {porta}...", flush=True)
    processos[nome] = subprocess.Popen([sys.executable, *comando], cwd=RAIZ, env=ambiente)
    limite = time.monotonic() + ESPERA_MAXIMA
    while not porta_aberta(porta):
        conferir_processos()
        if time.monotonic() > limite:
            raise RuntimeError(f"{nome} não respondeu em {ESPERA_MAXIMA} segundos.")
        time.sleep(0.5)
    conferir_processos()


def encerrar():
    for processo in reversed(list(processos.values())):
        if processo.poll() is None:
            # No Windows, o python do .venv cria um processo filho: encerra a árvore toda.
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(processo.pid)], capture_output=True)
            else:
                processo.terminate()
    for processo in processos.values():
        try:
            processo.wait(timeout=10)
        except subprocess.TimeoutExpired:
            processo.kill()


def main():
    if NO_RENDER and not os.getenv("CHAT_SENHA"):
        raise RuntimeError("Defina CHAT_SENHA no painel do Render: o link do chat é público.")
    for porta in (PORTA_MCP, PORTA_AGENTE, PORTA_CHAT):
        if porta_aberta(porta):
            raise RuntimeError(f"A porta {porta} já está em uso. Feche as janelas antigas do agente e tente de novo.")

    ambiente = {
        **os.environ,
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "MCP_PORT": str(PORTA_MCP),
        "AGENT_PORT": str(PORTA_AGENTE),
        # O MCP e o AgentOS só aceitam conexões de dentro da máquina; só o chat fica exposto.
        "AGENT_HOST": "127.0.0.1",
        "MCP_URL": f"http://127.0.0.1:{PORTA_MCP}/mcp",
        "AGENT_OS_URL": f"http://127.0.0.1:{PORTA_AGENTE}",
    }
    (RAIZ / "tmp").mkdir(exist_ok=True)

    subir("MCP", ["mcp_server.py"], PORTA_MCP, ambiente)
    subir("Agente", ["agente_os.py"], PORTA_AGENTE, ambiente)
    subir(
        "Chat",
        [
            "-m", "streamlit", "run", "app_streamlit.py",
            "--server.port", str(PORTA_CHAT),
            "--server.address", "0.0.0.0" if NO_RENDER else "127.0.0.1",
            "--server.headless", "true",  # não pergunta o e-mail na primeira execução
            "--server.fileWatcherType", "none",
            "--browser.gatherUsageStats", "false",
        ],
        PORTA_CHAT,
        ambiente,
    )

    print(f"[iniciar] Tudo no ar: http://localhost:{PORTA_CHAT}  (Ctrl+C encerra)", flush=True)
    if not NO_RENDER and os.getenv("ABRIR_NAVEGADOR", "true").lower() == "true":
        webbrowser.open(f"http://localhost:{PORTA_CHAT}")
    while True:
        conferir_processos()
        time.sleep(2)


if __name__ == "__main__":
    # O Render encerra o serviço com SIGTERM; trata igual ao Ctrl+C.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    codigo = 0
    try:
        main()
    except KeyboardInterrupt:
        print("[iniciar] Encerrando...", flush=True)
    except RuntimeError as e:
        print(f"[iniciar] ERRO: {e}", flush=True)
        codigo = 1
    finally:
        encerrar()
    sys.exit(codigo)
