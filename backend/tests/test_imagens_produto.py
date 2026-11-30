"""Fotos de produtos enviadas pelo painel admin e guardadas no banco."""
import shutil

import pytest
from fastapi.testclient import TestClient

from main import app
from routes import admin
from services import db_service

client = TestClient(app)
H = {"X-Admin-Key": admin.ADMIN_KEY}
JPEG_MINIMO = b"\xff\xd8\xff\xe0" + b"0" * 64 + b"\xff\xd9"


@pytest.fixture(autouse=True)
def banco_temporario(tmp_path, monkeypatch):
    # Copia do banco: os testes criam e apagam produtos sem tocar no banco do projeto
    copia = tmp_path / "produtos.db"
    shutil.copy(db_service.SQLITE_PATH, copia)
    monkeypatch.setattr(db_service, "SQLITE_PATH", str(copia))
    monkeypatch.setattr(db_service, "DATABASE_URL", None)
    monkeypatch.setattr(db_service, "_tabela_imagens_pronta", False)


def _criar_produto(sku="teste_foto"):
    corpo = {
        "nome": "Jaqueta Teste", "categoria": "Roupas", "tipo": "Jaqueta", "cor": "Preta",
        "tamanho": "M, G", "marca": "Teste", "preco": 199.9, "estoque": 2, "setor": "Casacos",
        "corredor": "6", "prateleira": "A", "descricao": "Jaqueta de teste.", "sku": sku,
    }
    resposta = client.post("/admin/produto", json=corpo, headers=H)
    assert resposta.status_code == 200
    return resposta.json()["produto"]["id"]


def test_envio_de_foto_salva_no_banco_e_aponta_o_produto():
    produto_id = _criar_produto()

    resposta = client.post(
        f"/admin/produto/{produto_id}/imagem",
        files={"foto": ("foto.jpg", JPEG_MINIMO, "image/jpeg")},
        headers=H,
    )
    assert resposta.status_code == 200
    url = resposta.json()["imagem"]
    assert url.startswith(f"/imagens/produto/{produto_id}?v=")

    produto = db_service.fetchone("SELECT imagem FROM produtos WHERE id = ?", (produto_id,))
    assert produto["imagem"] == url

    foto = client.get(url)
    assert foto.status_code == 200
    assert foto.headers["content-type"] == "image/jpeg"
    assert foto.content == JPEG_MINIMO


def test_trocar_foto_substitui_a_anterior():
    produto_id = _criar_produto()
    for conteudo in (JPEG_MINIMO, JPEG_MINIMO + b"x"):
        client.post(f"/admin/produto/{produto_id}/imagem",
                    files={"foto": ("f.jpg", conteudo, "image/jpeg")}, headers=H)
    assert client.get(f"/imagens/produto/{produto_id}").content == JPEG_MINIMO + b"x"
    linhas = db_service.fetchall("SELECT produto_id FROM produto_imagens WHERE produto_id = ?", (produto_id,))
    assert len(linhas) == 1


def test_excluir_produto_apaga_a_foto():
    produto_id = _criar_produto()
    client.post(f"/admin/produto/{produto_id}/imagem",
                files={"foto": ("f.jpg", JPEG_MINIMO, "image/jpeg")}, headers=H)

    assert client.delete(f"/admin/produto/{produto_id}", headers=H).status_code == 200
    assert client.get(f"/imagens/produto/{produto_id}").status_code == 404


def test_envio_exige_chave_e_tipo_de_imagem():
    produto_id = _criar_produto()
    sem_chave = client.post(f"/admin/produto/{produto_id}/imagem",
                            files={"foto": ("f.jpg", JPEG_MINIMO, "image/jpeg")})
    assert sem_chave.status_code == 401

    texto = client.post(f"/admin/produto/{produto_id}/imagem",
                        files={"foto": ("f.txt", b"ola", "text/plain")}, headers=H)
    assert texto.status_code == 400

    inexistente = client.post("/admin/produto/999999/imagem",
                              files={"foto": ("f.jpg", JPEG_MINIMO, "image/jpeg")}, headers=H)
    assert inexistente.status_code == 404


def test_produto_cadastrado_aparece_no_catalogo_da_ia():
    from services import pipeline_service

    _criar_produto()
    assert "jaqueta" in pipeline_service.tipos_do_catalogo()
