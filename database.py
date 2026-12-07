import os
import sqlite3
import hashlib

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "starplast_rh.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def hash_senha(senha: str) -> str:
    return hashlib.sha256(senha.encode("utf-8")).hexdigest()


def init_db():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS usuarios_candidatos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            senha_hash TEXT NOT NULL,
            criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS candidaturas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER,
            nome TEXT NOT NULL,
            email TEXT NOT NULL,
            telefone TEXT,
            vaga TEXT NOT NULL,
            arquivo_nome TEXT,
            texto_extraido_pdf TEXT,
            habilidades_detectadas TEXT,
            score_compatibilidade INTEGER DEFAULT 70,
            status TEXT DEFAULT 'Em Análise',
            mensagem_rh TEXT DEFAULT '',
            criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


def registrar_candidato(nome: str, email: str, senha: str):
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO usuarios_candidatos (nome, email, senha_hash) VALUES (?, ?, ?)",
            (nome, email.lower(), hash_senha(senha))
        )
        conn.commit()
        user_id = cur.lastrowid
        return {"id": user_id, "nome": nome, "email": email.lower()}
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def autenticar_candidato(email: str, senha: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, nome, email FROM usuarios_candidatos WHERE email = ? AND senha_hash = ?",
        (email.lower(), hash_senha(senha))
    )
    row = cur.fetchone()
    conn.close()
    if row:
        return {"id": row["id"], "nome": row["nome"], "email": row["email"]}
    return None


def salvar_candidatura(usuario_id, nome, email, telefone, vaga, arquivo_nome, texto_extraido, habilidades, score):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO candidaturas (
            usuario_id, nome, email, telefone, vaga,
            arquivo_nome, texto_extraido_pdf, habilidades_detectadas,
            score_compatibilidade, status, mensagem_rh
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Em Análise', '')
    """, (
        usuario_id, nome, email.lower(), telefone, vaga,
        arquivo_nome, texto_extraido, habilidades, score
    ))
    conn.commit()
    cand_id = cur.lastrowid
    conn.close()
    return cand_id


def listar_candidaturas_por_email(email: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM candidaturas WHERE email = ? ORDER BY id DESC",
        (email.lower(),)
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def listar_todas_candidaturas():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM candidaturas ORDER BY id DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def atualizar_status_candidatura(cand_id: int, status: str, mensagem: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE candidaturas SET status = ?, mensagem_rh = ? WHERE id = ?",
        (status, mensagem, cand_id)
    )
    conn.commit()
    conn.close()