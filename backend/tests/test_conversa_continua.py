"""Conversa que continua depois do mapa, pedidos com duas pecas, fim da sessao e ingles."""
import asyncio

import pytest

from services import pipeline_service


def peca(id, nome, tipo, cor, corredor, setor):
    return {
        "id": id, "sku": f"SKU{id}", "nome": nome, "categoria": setor, "tipo": tipo, "cor": cor,
        "tamanho": "P, M, G, GG", "marca": "", "preco": 100.0 + id, "estoque": 2, "setor": setor,
        "corredor": corredor, "prateleira": "1", "descricao": nome,
    }


CATALOGO = [
    peca(1, "Camisa Branca Feminina", "Camisa", "Branca", "5", "Camisas"),
    peca(2, "Camisa Preta Feminina", "Camisa", "Preta", "5", "Camisas"),
    peca(3, "Camisa Marrom Masculina", "Camisa", "Marrom", "5", "Camisas"),
    peca(4, "Camisa Verde Feminina", "Camisa", "Verde", "5", "Camisas"),
    peca(5, "Calça Jeans Feminina", "Calça", "Jeans", "4", "Calças"),
    peca(6, "Calça Preta Feminina", "Calça", "Preta", "4", "Calças"),
    peca(7, "Calça Bege Masculina", "Calça", "Bege", "4", "Calças"),
    peca(8, "Boné Azul", "Boné", "Azul", "1", "Acessórios"),
]


@pytest.fixture
def conversa(monkeypatch):
    """Devolve falar(texto, intencao, palavras): simula um turno com a classificacao da IA."""
    pipeline_service.limpar_memoria()
    monkeypatch.setattr(
        pipeline_service.db_service, "fetchall",
        lambda sql, *a, **k: [{"tipo": p["tipo"]} for p in CATALOGO] if "DISTINCT" in sql else [dict(p) for p in CATALOGO],
    )
    contextos = []

    async def fake_perguntar(pergunta, contexto_produtos=None, **kwargs):
        contextos.append(contexto_produtos)
        return "resposta da IA"

    monkeypatch.setattr(pipeline_service, "perguntar_llm", fake_perguntar)

    def falar(texto, intencao="OUTROS", palavras=(), idioma="pt"):
        async def fake_classificar(pergunta, idioma="pt"):
            return {"intencao": intencao, "palavras_chave": list(palavras)}

        monkeypatch.setattr(pipeline_service, "classificar_intencao", fake_classificar)
        return asyncio.run(pipeline_service.pipeline_processar(texto, idioma))

    falar.contextos = contextos
    yield falar
    pipeline_service.limpar_memoria()


def tipos(resposta):
    return [p["tipo"] for p in resposta["resultados"]]


# ---------- 1. Outro produto depois do mapa ----------

@pytest.mark.parametrize("palavra_da_ia", ["calça", "calca", "Calças"])
def test_calca_depois_do_mapa_da_camisa(conversa, palavra_da_ia):
    conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    assert conversa("mostra no mapa", "IR_PARA_MAPA")["acao"] in ("ABRIR_MAPA", "ABRIR_ROTAS")

    resposta = conversa("agora quero uma calça", "NOVA_BUSCA", [palavra_da_ia])

    assert set(tipos(resposta)) == {"Calça"}
    mapa = conversa("mostra no mapa", "IR_PARA_MAPA")
    assert tipos(mapa) == ["Calça"]


def test_so_o_nome_da_peca_depois_do_mapa(conversa):
    conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    conversa("mostra no mapa", "IR_PARA_MAPA")
    resposta = conversa("calça", "NOVA_BUSCA", ["calça"])
    assert set(tipos(resposta)) == {"Calça"}
    # Antes: "Nao encontrei calca camisa. Separei estas opcoes parecidas..."
    assert "camisa" not in resposta["resposta"].lower()


def test_peca_que_a_loja_nao_tem_nao_vira_a_peca_anterior(conversa):
    conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    resposta = conversa("tem gravata?", "NOVA_BUSCA", ["gravata"])
    assert resposta["resultados"] == []


def test_so_a_cor_continua_herdando_a_peca(conversa):
    conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    resposta = conversa("quero preta", "NOVA_BUSCA", ["preta"])
    assert resposta["resultados"][0]["nome"] == "Camisa Preta Feminina"


# ---------- 2. Duas pecas no mesmo pedido ----------

@pytest.mark.parametrize("frase", [
    "quero uma camisa e uma calça", "camisa e depois calça", "camisa calça", "camisa depois calça",
])
def test_duas_pecas_mostram_opcoes_das_duas(conversa, frase):
    resposta = conversa(frase, "NOVA_BUSCA", ["camisa", "calça"])
    assert tipos(resposta) == ["Camisa"] * 3 + ["Calça"] * 3
    assert "Nao encontrei" not in resposta["resposta"]


def test_escolha_de_uma_opcao_de_cada_peca(conversa):
    conversa("quero uma camisa e uma calça", "NOVA_BUSCA", ["camisa", "calça"])
    resposta = conversa("gostei da camisa preta e da calça jeans")
    assert [p["id"] for p in resposta["resultados"]] == [2, 5]
    assert resposta["auto_add_lista"] is True


def test_posicao_conta_dentro_da_peca_citada(conversa):
    exibidos = conversa("quero uma camisa e uma calça", "NOVA_BUSCA", ["camisa", "calça"])["resultados"]
    resposta = conversa("gostei da segunda calça")
    assert [p["id"] for p in resposta["resultados"]] == [exibidos[4]["id"]]


def test_gostei_generico_com_varias_opcoes_pergunta_qual(conversa):
    conversa("quero uma camisa e uma calça", "NOVA_BUSCA", ["camisa", "calça"])
    resposta = conversa("gostei")
    assert not resposta.get("auto_add_lista")
    assert "camisa" in resposta["resposta"].lower() and "calça" in resposta["resposta"].lower()
    assert pipeline_service.memoria["produtos_escolhidos"] == []


def test_outras_opcoes_valem_para_as_duas_pecas(conversa):
    primeira = conversa("quero uma camisa e uma calça", "NOVA_BUSCA", ["camisa", "calça"])
    resposta = conversa("tem outras opções?")
    assert not {p["id"] for p in primeira["resultados"]} & {p["id"] for p in resposta["resultados"]}


def test_mapa_de_duas_pecas_leva_as_duas_secoes(conversa):
    conversa("quero uma camisa e uma calça", "NOVA_BUSCA", ["camisa", "calça"])
    resposta = conversa("onde ficam?", "IR_PARA_MAPA")
    assert resposta["acao"] == "ABRIR_ROTAS"
    assert {p["corredor"] for p in resposta["resultados"]} == {"4", "5"}


# ---------- 3 e 4. Fim da sessao ----------

@pytest.mark.parametrize("despedida", ["tchau", "obrigado", "encerrar"])
def test_pergunta_antes_de_encerrar(conversa, despedida):
    primeira = conversa(despedida)
    assert primeira["acao"] == "NENHUM"
    assert "mais alguma coisa" in primeira["resposta"]
    assert conversa("não")["acao"] == "ENCERRAR"


def test_encerramento_pela_ia_tambem_pergunta(conversa):
    assert conversa("já terminei por aqui", "ENCERRAR")["acao"] == "NENHUM"
    assert conversa("não preciso de mais nada", "ENCERRAR")["acao"] == "ENCERRAR"


def test_pode_continuar_depois_da_pergunta(conversa):
    conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    conversa("tchau")
    assert conversa("sim")["acao"] == "NENHUM"
    assert set(tipos(conversa("quero uma calça", "NOVA_BUSCA", ["calça"]))) == {"Calça"}
    # A pergunta anterior ja foi respondida: uma nova despedida pergunta de novo
    assert conversa("tchau")["acao"] == "NENHUM"


def test_pedido_novo_no_lugar_da_resposta(conversa):
    conversa("tchau")
    assert set(tipos(conversa("não, quero ver uma calça", "NOVA_BUSCA", ["calça"]))) == {"Calça"}


def test_silencio_depois_da_pergunta_encerra(conversa):
    conversa("tchau")
    assert conversa("")["acao"] == "ENCERRAR"


def test_silencio_depois_do_mapa_pergunta_se_quer_mais(conversa):
    conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    conversa("mostra no mapa", "IR_PARA_MAPA")
    resposta = conversa("")
    assert resposta["acao"] == "NENHUM"
    assert "mais alguma coisa" in resposta["resposta"]
    assert conversa("não, obrigado")["acao"] == "ENCERRAR"


# ---------- 5. Ingles ----------

def en(conversa, texto, intencao="OUTROS", palavras=()):
    return conversa(texto, intencao, palavras, idioma="en")


def test_ingles_busca_mapa_e_fim(conversa):
    resposta = en(conversa, "I want a black shirt and blue jeans pants please", "NOVA_BUSCA", ["black", "shirt", "jeans", "pants"])
    assert resposta["resultados"][0]["id"] == 2
    assert "Calça" in tipos(resposta)
    assert "Women's Black Shirt" in resposta["resposta"]
    assert "Camisa" not in resposta["resposta"]

    escolha = en(conversa, "I like the black shirt")
    assert [p["id"] for p in escolha["resultados"]] == [2]
    assert en(conversa, "yes please")["acao"] == "ABRIR_MAPA"

    assert en(conversa, "thank you")["acao"] == "NENHUM"
    assert en(conversa, "no, that's all")["acao"] == "ENCERRAR"


@pytest.mark.parametrize("frase,acao", [
    ("where is the fitting room?", "ABRIR_ROTAS"),
    ("where can I pay?", "ABRIR_MAPA"),
    ("I need help from an attendant", "CHAMAR_ATENDENTE"),
    ("do you accept credit cards?", "NENHUM"),
    ("what do you have?", "MOSTRAR_PRODUTOS"),
])
def test_ingles_pedidos_comuns(conversa, frase, acao):
    assert en(conversa, frase)["acao"] == acao


def test_ingles_outra_peca_depois_do_mapa(conversa):
    en(conversa, "do you have a shirt?", "NOVA_BUSCA", ["shirt"])
    assert en(conversa, "show me the map", "IR_PARA_MAPA")["acao"].startswith("ABRIR")
    assert set(tipos(en(conversa, "now I want pants", "NOVA_BUSCA", ["pants"]))) == {"Calça"}


def test_ingles_mais_opcoes_e_tamanho(conversa):
    en(conversa, "do you have shirts?", "NOVA_BUSCA", ["shirt"])
    assert [p["id"] for p in en(conversa, "show me more options")["resultados"]] == [4]
    resposta = en(conversa, "black pants size L", "NOVA_BUSCA", ["black", "pants", "L"])
    assert resposta["resultados"][0]["id"] == 6
    assert "couldn't" not in resposta["resposta"]


def test_ingles_produtos_vao_traduzidos_para_a_tela_e_para_a_ia(conversa):
    en(conversa, "do you have a brown shirt?", "NOVA_BUSCA", ["brown", "shirt"])
    resposta = en(conversa, "how much is it?", "SOBRE_PRODUTO")
    produto = resposta["resultados"][0]
    assert produto["nome"] == "Camisa Marrom Masculina"  # o atendente continua recebendo em portugues
    assert produto["nome_en"] == "Men's Brown Shirt"
    assert produto["cor_en"] == "Brown"
    assert produto["setor_en"] == "Shirts"
    assert "Men's Brown Shirt" in conversa.contextos[-1]


def test_portugues_nao_ganha_campos_em_ingles(conversa):
    resposta = conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    assert not any(chave.endswith("_en") for p in resposta["resultados"] for chave in p)


@pytest.mark.parametrize("nome,esperado", [
    ("Camisa Social Branca Masculina", "Men's White Dress Shirt"),
    ("Camisa Estampa Carro Masculina", "Men's Car Print Shirt"),
    ("Óculos de Sol Feminino", "Women's Sunglasses"),
    ("Cinto de Couro Feminino", "Women's Leather Belt"),
    ("Garrafa Térmica Marrom", "Brown Thermal Bottle"),
    ("Touca Beanie Preta Feminina", "Women's Black Beanie"),
    ("Provadores", "Fitting Rooms"),
    ("Produto Novo", "Produto Novo"),
])
def test_nomes_em_ingles(nome, esperado):
    from services.i18n_service import traduzir_nome
    assert traduzir_nome(nome) == esperado


def test_audio_usa_o_idioma_e_pula_transcricao_sem_fala(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app
    from routes import query

    chamadas = []

    async def fake_stt(caminho, idioma="pt"):
        chamadas.append(("stt", idioma))
        return ""

    async def fake_tts(texto, idioma="pt"):
        chamadas.append(("tts", idioma))
        return None

    monkeypatch.setattr(query, "transcrever_audio", fake_stt)
    monkeypatch.setattr(query, "falar", fake_tts)
    cliente = TestClient(app)

    def enviar(**dados):
        resposta = cliente.post("/query-audio", headers={"X-Session-Id": "teste-idioma"},
                                files={"audio": ("a.webm", b"x", "audio/webm")}, data={"idioma": "en", **dados})
        assert resposta.status_code == 200

    enviar()
    assert chamadas == [("stt", "en"), ("tts", "en")]
    chamadas.clear()
    enviar(sem_fala="true")
    assert chamadas == [("tts", "en")]


def test_vou_levar_junta_a_peca_nova_com_a_ja_escolhida(conversa):
    conversa("quero uma camisa", "NOVA_BUSCA", ["camisa"])
    conversa("gostei da preta")
    conversa("agora quero um boné", "NOVA_BUSCA", ["boné"])
    resposta = conversa("vou levar")
    assert [p["id"] for p in resposta["resultados"]] == [8, 2, "caixa"]


def test_ingles_ignora_palavras_soltas(conversa):
    resposta = en(conversa, "and now I need black pants please", "NOVA_BUSCA", ["now", "black", "pants"])
    assert "couldn't" not in resposta["resposta"]


def test_preferencia_por_cor_fora_da_tela_faz_a_busca(conversa):
    conversa("quero uma camisa e uma calça", "NOVA_BUSCA", ["camisa", "calça"])
    resposta = conversa("gostei da camisa verde")
    assert [p["id"] for p in resposta["resultados"]] == [4]


def test_sim_por_favor_confirma_sem_passar_pela_ia(conversa):
    conversa("quero um boné", "NOVA_BUSCA", ["boné"])
    assert conversa("Sim, por favor.")["auto_add_lista"] is True
    assert conversa("Sim, por favor.")["acao"] == "ABRIR_MAPA"
