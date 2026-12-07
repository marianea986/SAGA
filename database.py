import sqlite3
from datetime import datetime


class BancoStarplast:
    def __init__(self, db_path="starplast_rh.db"):
        self.db_path = db_path
        self._criar_tabelas()

    def _conectar(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _criar_tabelas(self):
        with self._conectar() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS usuarios_candidatos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    senha TEXT NOT NULL,
                    criado_em TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS candidaturas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    usuario_id INTEGER,
                    nome TEXT NOT NULL,
                    email TEXT NOT NULL,
                    telefone TEXT,
                    vaga TEXT NOT NULL,
                    arquivo_nome TEXT,
                    arquivo_path TEXT,
                    texto_extraido_pdf TEXT,
                    habilidades_detectadas TEXT,
                    score_compatibilidade INTEGER DEFAULT 70,
                    status TEXT DEFAULT 'Em Análise',
                    mensagem_rh TEXT DEFAULT '',
                    data_envio TEXT NOT NULL
                )
            """)
            conn.commit()

    def registrar_candidato(self, nome, email, senha):
        try:
            with self._conectar() as conn:
                cur = conn.execute(
                    "INSERT INTO usuarios_candidatos (nome, email, senha, criado_em) VALUES (?, ?, ?, ?)",
                    (nome.strip(), email.strip().lower(), senha, datetime.now().strftime("%d/%m/%Y %H:%M"))
                )
                conn.commit()
                return {"id": cur.lastrowid, "nome": nome.strip(), "email": email.strip().lower()}
        except sqlite3.IntegrityError:
            return None

    def autenticar_candidato(self, email, senha):
        with self._conectar() as conn:
            row = conn.execute(
                "SELECT id, nome, email FROM usuarios_candidatos WHERE email = ? AND senha = ?",
                (email.strip().lower(), senha)
            ).fetchone()
            return dict(row) if row else None

    def salvar_candidatura(self, dados):
        with self._conectar() as conn:
            cur = conn.execute("""
                INSERT INTO candidaturas (
                    usuario_id, nome, email, telefone, vaga,
                    arquivo_nome, arquivo_path, texto_extraido_pdf,
                    habilidades_detectadas, score_compatibilidade,
                    status, mensagem_rh, data_envio
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Em Análise', '', ?)
            """, (
                dados.get("usuario_id"),
                dados.get("nome"),
                (dados.get("email") or "").strip().lower(),
                dados.get("telefone"),
                dados.get("vaga"),
                dados.get("arquivo_nome"),
                dados.get("arquivo_path"),
                dados.get("texto_extraido_pdf"),
                dados.get("habilidades_detectadas"),
                dados.get("score_compatibilidade", 70),
                datetime.now().strftime("%d/%m/%Y %H:%M")
            ))
            conn.commit()
            return cur.lastrowid

    def listar_por_email_candidato(self, email):
        with self._conectar() as conn:
            rows = conn.execute(
                "SELECT * FROM candidaturas WHERE email = ? ORDER BY id DESC",
                (email.strip().lower(),)
            ).fetchall()
            return [dict(r) for r in rows]

    def listar_todas_candidaturas(self):
        with self._conectar() as conn:
            rows = conn.execute(
                "SELECT * FROM candidaturas ORDER BY id DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def atualizar_status_rh(self, cand_id, novo_status, mensagem_rh):
        with self._conectar() as conn:
            conn.execute(
                """
                UPDATE candidaturas
                SET status = ?, mensagem_rh = ?
                WHERE id = ?
                """,
                (novo_status, mensagem_rh, cand_id)
            )
            conn.commit()