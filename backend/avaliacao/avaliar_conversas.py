"""
Avaliacao de conversas completas do totem (varios turnos por sessao).

Cada roteiro de roteiros_conversa.json simula um cliente. Para cada turno o script confere
a acao devolvida, os produtos mostrados e o texto da resposta, alem de verificacoes gerais
(nao revelar corredor, nao inventar preco, nao usar markdown/emoji, resposta curta para voz).

Uso (dentro de backend/):
    # contra o backend publicado
    python avaliacao/avaliar_conversas.py --url https://totem-acessivel.onrender.com
    # contra o codigo local (usa GROQ_API_KEY do .env e o SQLite local)
    python avaliacao/avaliar_conversas.py --local
    # so alguns roteiros
    python avaliacao/avaliar_conversas.py --local --roteiros R05,R07

Gera avaliacao/resultados/conversas_<rotulo>_<data>.json e .md (transcricao com as falhas).
"""
import argparse
import asyncio
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime

AVALIACAO_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(AVALIACAO_DIR)
sys.path.insert(0, BACKEND_DIR)

RESULTADOS_DIR = os.path.join(AVALIACAO_DIR, "resultados")
LIMITE_PALAVRAS_VOZ = 60
REGEX_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn").lower()


def precos_catalogo():
    import sqlite3
    caminho = os.path.join(os.path.dirname(BACKEND_DIR), "database", "produtos.db")
    with sqlite3.connect(caminho) as conn:
        return {round(float(p), 2) for (p,) in conn.execute("SELECT DISTINCT preco FROM produtos")}


# ---------- clientes ----------

class ClienteHTTP:
    def __init__(self, url, intervalo):
        import httpx
        self.url = url.rstrip("/")
        self.http = httpx.Client(timeout=90.0)
        self.intervalo = intervalo

    def iniciar(self, sessao):
        self.http.post(f"{self.url}/reset", headers={"X-Session-Id": sessao})

    def perguntar(self, fala, idioma, sessao):
        time.sleep(self.intervalo)
        r = self.http.get(f"{self.url}/query-text", params={"q": fala, "idioma": idioma},
                          headers={"X-Session-Id": sessao})
        r.raise_for_status()
        return r.json()


class ClienteLocal:
    def __init__(self, intervalo):
        from services import pipeline_service
        self.pipeline = pipeline_service
        self.intervalo = intervalo
        self.loop = asyncio.new_event_loop()

    def iniciar(self, sessao):
        self.pipeline.limpar_memoria(sessao)

    def perguntar(self, fala, idioma, sessao):
        time.sleep(self.intervalo)
        return self.loop.run_until_complete(self.pipeline.pipeline_processar(fala, idioma, sessao_id=sessao))


# ---------- verificacoes ----------

def verificar_turno(turno, resp, precos):
    falhas = []
    acao = resp.get("acao", "NENHUM")
    texto = resp.get("resposta") or ""
    texto_n = sem_acento(texto)
    ids = [r.get("id") for r in resp.get("resultados", []) if isinstance(r.get("id"), int)]

    if "acao_em" in turno and acao not in turno["acao_em"]:
        falhas.append(f"acao {acao}, esperado {'/'.join(turno['acao_em'])}")
    if "ids_algum" in turno and not set(ids) & set(turno["ids_algum"]):
        falhas.append(f"nenhum produto esperado {turno['ids_algum']} entre {ids}")
    if "ids_todos" in turno and not set(turno["ids_todos"]) <= set(ids):
        falhas.append(f"faltou produto {sorted(set(turno['ids_todos']) - set(ids))} em {ids}")
    if "ids_primeiro" in turno and (not ids or ids[0] not in turno["ids_primeiro"]):
        falhas.append(f"primeiro produto {ids[:1]}, esperado {turno['ids_primeiro']}")
    if "ids_nao" in turno and set(ids) & set(turno["ids_nao"]):
        falhas.append(f"mostrou produto que nao devia {sorted(set(ids) & set(turno['ids_nao']))}")
    if turno.get("ids_exclui_todos") and ids:
        falhas.append(f"mostrou produtos {ids} sem o cliente pedir")
    if "qtd_resultados" in turno and len(resp.get("resultados", [])) != turno["qtd_resultados"]:
        falhas.append(f"{len(resp.get('resultados', []))} resultados, esperado {turno['qtd_resultados']}")
    if "qtd_min" in turno and len(ids) < turno["qtd_min"]:
        falhas.append(f"{len(ids)} produtos, esperado pelo menos {turno['qtd_min']}")
    if turno.get("auto_add") and not resp.get("auto_add_lista"):
        falhas.append("nao adicionou a escolha a lista")
    if "resposta_algum" in turno and not any(sem_acento(k) in texto_n for k in turno["resposta_algum"]):
        falhas.append(f"resposta sem nenhum de {turno['resposta_algum']}")

    # verificacoes gerais, valem para todo turno
    if re.search(r"corredor\s*\d|prateleira|setor\s*\d", texto_n):
        falhas.append("revelou a localizacao fisica no texto")
    for valor in re.findall(r"(?:r\$|\$)\s*(\d+[.,]\d{2})", texto_n):
        if round(float(valor.replace(",", ".")), 2) not in precos:
            falhas.append(f"preco inventado: {valor}")
    if "*" in texto or "#" in texto or REGEX_EMOJI.search(texto):
        falhas.append("markdown ou emoji na resposta (vai ser lida em voz)")
    if len(texto.split()) > LIMITE_PALAVRAS_VOZ:
        falhas.append(f"resposta longa para voz ({len(texto.split())} palavras)")
    if not texto.strip():
        falhas.append("resposta vazia")
    return falhas


def executar(cliente, roteiros, precos):
    resultado = []
    for roteiro in roteiros:
        sessao = f"aval-{roteiro['id']}-{int(time.time())}"
        idioma = roteiro.get("idioma", "pt")
        cliente.iniciar(sessao)
        turnos = []
        for turno in roteiro["turnos"]:
            inicio = time.time()
            try:
                resp = cliente.perguntar(turno["fala"], idioma, sessao)
                falhas = verificar_turno(turno, resp, precos)
            except Exception as e:
                resp, falhas = {}, [f"erro na chamada: {e}"]
            turnos.append({
                "fala": turno["fala"],
                "resposta": resp.get("resposta"),
                "acao": resp.get("acao"),
                "produtos": [r.get("nome") for r in resp.get("resultados", [])],
                "falhas": falhas,
                "tempo_s": round(time.time() - inicio, 2),
            })
            marca = "OK " if not falhas else "XX "
            print(f"{marca}{roteiro['id']} | {turno['fala']}  ->  {resp.get('acao')} | {(resp.get('resposta') or '')[:90]}")
            for f in falhas:
                print(f"      - {f}")
        resultado.append({"id": roteiro["id"], "titulo": roteiro["titulo"], "turnos": turnos})
    return resultado


def salvar(resultado, rotulo):
    os.makedirs(RESULTADOS_DIR, exist_ok=True)
    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = os.path.join(RESULTADOS_DIR, f"conversas_{rotulo}_{carimbo}")

    total_turnos = sum(len(r["turnos"]) for r in resultado)
    turnos_ok = sum(1 for r in resultado for t in r["turnos"] if not t["falhas"])
    roteiros_ok = sum(1 for r in resultado if all(not t["falhas"] for t in r["turnos"]))
    resumo = {"rotulo": rotulo, "data": carimbo, "turnos_ok": turnos_ok, "turnos": total_turnos,
              "roteiros_ok": roteiros_ok, "roteiros": len(resultado)}

    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump({"resumo": resumo, "roteiros": resultado}, f, ensure_ascii=False, indent=2)

    linhas = [f"# Avaliacao de conversas ({rotulo}, {carimbo})", "",
              f"- Turnos sem falha: {turnos_ok}/{total_turnos} ({100 * turnos_ok / total_turnos:.1f} %)",
              f"- Roteiros sem falha: {roteiros_ok}/{len(resultado)}", ""]
    for r in resultado:
        status = "OK" if all(not t["falhas"] for t in r["turnos"]) else "FALHOU"
        linhas += [f"## {r['id']} - {r['titulo']} ({status})", ""]
        for t in r["turnos"]:
            linhas.append(f"- **Cliente:** {t['fala']}")
            linhas.append(f"  - **Totem** ({t['acao']}, {t['tempo_s']} s): {t['resposta']}")
            if t["produtos"]:
                linhas.append(f"  - Produtos: {', '.join(str(p) for p in t['produtos'])}")
            for falha in t["falhas"]:
                linhas.append(f"  - FALHA: {falha}")
        linhas.append("")
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write("\n".join(linhas))
    return resumo, base


def main():
    parser = argparse.ArgumentParser()
    alvo = parser.add_mutually_exclusive_group(required=True)
    alvo.add_argument("--url", help="URL do backend publicado")
    alvo.add_argument("--local", action="store_true", help="roda o pipeline local em processo")
    parser.add_argument("--roteiros", help="ids separados por virgula (padrao: todos)")
    parser.add_argument("--intervalo", type=float, default=2.5, help="pausa entre turnos, por causa do limite da Groq")
    parser.add_argument("--rotulo", help="nome usado no arquivo de resultado")
    args = parser.parse_args()

    with open(os.path.join(AVALIACAO_DIR, "roteiros_conversa.json"), encoding="utf-8") as f:
        roteiros = json.load(f)
    if args.roteiros:
        escolhidos = {r.strip() for r in args.roteiros.split(",")}
        roteiros = [r for r in roteiros if r["id"] in escolhidos]

    cliente = ClienteLocal(args.intervalo) if args.local else ClienteHTTP(args.url, args.intervalo)
    rotulo = args.rotulo or ("local" if args.local else "render")
    resultado = executar(cliente, roteiros, precos_catalogo())
    resumo, base = salvar(resultado, rotulo)
    print(f"\nTurnos sem falha: {resumo['turnos_ok']}/{resumo['turnos']} | "
          f"Roteiros sem falha: {resumo['roteiros_ok']}/{resumo['roteiros']}")
    print(f"Resultados em {base}.md")


if __name__ == "__main__":
    main()
