"""
Serviço de conexão ao banco de dados.
Prioriza PostgreSQL (DATABASE_URL) e cai para SQLite como fallback local.
"""
import os
import sqlite3
from contextlib import contextmanager
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, "..", ".env")
load_dotenv(ENV_PATH)

DATABASE_URL = os.getenv("DATABASE_URL")
SQLITE_PATH = os.path.join(BASE_DIR, "..", "..", "database", "produtos.db")

_usando_postgres = False

# Tenta importar psycopg2 (PostgreSQL)
try:
    import psycopg2
    import psycopg2.extras
    _psycopg2_disponivel = True
except ImportError:
    _psycopg2_disponivel = False


def usando_postgres() -> bool:
    return bool(DATABASE_URL and _psycopg2_disponivel)


@contextmanager
def get_conn():
    """Context manager que retorna uma conexão ao banco correto. Cai para SQLite em caso de falha."""
    conn_pg = None
    if usando_postgres():
        try:
            # Render fornece URLs com "postgres://", psycopg2 exige "postgresql://"
            url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
            conn_pg = psycopg2.connect(url, connect_timeout=5)
        except Exception as e:
            print(f"[DB] Erro de conexão com o PostgreSQL, caindo para SQLite: {e}")

    if conn_pg is not None:
        try:
            yield conn_pg
            conn_pg.commit()
        except Exception:
            conn_pg.rollback()
            raise
        finally:
            conn_pg.close()
    else:
        # Fallback para SQLite
        conn_lite = sqlite3.connect(SQLITE_PATH)
        conn_lite.row_factory = sqlite3.Row
        try:
            yield conn_lite
            conn_lite.commit()
        except Exception:
            conn_lite.rollback()
            raise
        finally:
            conn_lite.close()


def fetchall(query: str, params=()) -> list[dict]:
    """Executa SELECT e retorna lista de dicts."""
    with get_conn() as conn:
        if isinstance(conn, sqlite3.Connection):
            cur = conn.cursor()
            cur.execute(query, params)
            rows = cur.fetchall()
            if rows:
                cols = [d[0] for d in cur.description]
                return [dict(zip(cols, row)) for row in rows]
            return []
        else:
            cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            # SQLite usa ? como placeholder, PostgreSQL usa %s
            pg_query = query.replace("?", "%s")
            cur.execute(pg_query, params)
            return [dict(row) for row in cur.fetchall()]


def fetchone(query: str, params=()) -> dict | None:
    """Executa SELECT e retorna um dict ou None."""
    results = fetchall(query, params)
    return results[0] if results else None


def execute(query: str, params=()) -> int:
    """Executa INSERT/UPDATE/DELETE e retorna rowcount."""
    with get_conn() as conn:
        if isinstance(conn, sqlite3.Connection):
            cur = conn.cursor()
            cur.execute(query, params)
            return cur.rowcount
        else:
            pg_query = query.replace("?", "%s")
            cur = conn.cursor()
            cur.execute(pg_query, params)
            return cur.rowcount


def executemany(query: str, params_list) -> None:
    """Executa INSERT/UPDATE em batch."""
    with get_conn() as conn:
        if isinstance(conn, sqlite3.Connection):
            cur = conn.cursor()
            cur.executemany(query, params_list)
        else:
            pg_query = query.replace("?", "%s")
            cur = conn.cursor()
            cur.executemany(pg_query, params_list)



# ---------- Fotos dos produtos ----------
# Ficam no proprio banco: no plano gratuito do Render o disco do servidor e apagado a cada
# deploy/reinicio, e o PostgreSQL e permanente. Tabela separada para que as consultas de
# produtos (SELECT *) nao carreguem imagens.

_tabela_imagens_pronta = False


def garantir_tabela_imagens() -> None:
    global _tabela_imagens_pronta
    if _tabela_imagens_pronta:
        return
    tipo_binario = "BYTEA" if usando_postgres() else "BLOB"
    try:
        execute(
            f"""
            CREATE TABLE IF NOT EXISTS produto_imagens (
                produto_id INTEGER PRIMARY KEY,
                conteudo {tipo_binario} NOT NULL,
                mime TEXT NOT NULL,
                atualizado_em REAL NOT NULL
            )
            """
        )
        _tabela_imagens_pronta = True
    except Exception as e:
        print(f"[DB] Erro ao criar a tabela de imagens: {e}")


def salvar_imagem_produto(produto_id: int, conteudo: bytes, mime: str, quando: float) -> None:
    garantir_tabela_imagens()
    execute("DELETE FROM produto_imagens WHERE produto_id = ?", (produto_id,))
    execute(
        "INSERT INTO produto_imagens (produto_id, conteudo, mime, atualizado_em) VALUES (?, ?, ?, ?)",
        (produto_id, conteudo, mime, quando),
    )


def obter_imagem_produto(produto_id: int) -> dict | None:
    garantir_tabela_imagens()
    linha = fetchone("SELECT conteudo, mime FROM produto_imagens WHERE produto_id = ?", (produto_id,))
    if not linha:
        return None
    # psycopg2 devolve memoryview para BYTEA
    return {"conteudo": bytes(linha["conteudo"]), "mime": linha["mime"]}


def excluir_imagem_produto(produto_id: int) -> None:
    garantir_tabela_imagens()
    execute("DELETE FROM produto_imagens WHERE produto_id = ?", (produto_id,))


def excluir_imagens_da_categoria(categoria: str) -> None:
    garantir_tabela_imagens()
    execute(
        "DELETE FROM produto_imagens WHERE produto_id IN (SELECT id FROM produtos WHERE categoria = ?)",
        (categoria,),
    )
