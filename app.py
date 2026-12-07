import os
import re
import json
import time
import socket
import requests
from flask import Flask, render_template, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename
import database as db

app = Flask(__name__)

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# Credenciais corporativas do RH (altere conforme necessário)
RH_EMAIL_AUTORIZADO = "rh@starplast.com.br"
RH_SENHA_AUTORIZADA = "starplast2026"


def obter_ip_local():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def extrair_texto_arquivo(caminho_arquivo):
    """Extrai texto de PDFs, TXTs ou imagens via OCR local (WinOCR / PyPDF2 / fallback)."""
    ext = os.path.splitext(caminho_arquivo)[1].lower()
    texto = ""

    if ext == ".txt":
        try:
            with open(caminho_arquivo, "r", encoding="utf-8", errors="ignore") as f:
                texto = f.read()
        except Exception:
            pass

    elif ext == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(caminho_arquivo)
            texto = "\n".join([page.extract_text() or "" for page in reader.pages])
        except Exception:
            try:
                import PyPDF2
                with open(caminho_arquivo, "rb") as f:
                    reader = PyPDF2.PdfReader(f)
                    texto = "\n".join([page.extract_text() or "" for page in reader.pages])
            except Exception:
                texto = ""

    elif ext in [".jpg", ".jpeg", ".png", ".bmp", ".webp"]:
        try:
            import asyncio
            import winocr
            from PIL import Image

            img = Image.open(caminho_arquivo)
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            res = loop.run_until_complete(winocr.recognize_pil(img, lang="pt"))
            loop.close()
            texto = res.text if hasattr(res, "text") else str(res)
        except Exception as e:
            texto = f"[Imagem digitalizada - OCR local: {os.path.basename(caminho_arquivo)}]"

    return texto.strip()


def gerar_pdf_digitado(texto_completo, nome_candidato, vaga, timestamp_id):
    """Gera um PDF limpo e pesquisável a partir do texto extraído das fotos."""
    nome_pdf = f"curriculo_digitalizado_{timestamp_id}.pdf"
    caminho_pdf = os.path.join(app.config["UPLOAD_FOLDER"], nome_pdf)

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        c = canvas.Canvas(caminho_pdf, pagesize=A4)
        largura, altura = A4
        y = altura - 50

        c.setFont("Helvetica-Bold", 14)
        c.drawString(40, y, f"STARPLAST - CURRÍCULO DIGITALIZADO")
        y -= 20
        c.setFont("Helvetica", 10)
        c.drawString(40, y, f"Candidato: {nome_candidato} | Vaga: {vaga}")
        y -= 25
        c.line(40, y, largura - 40, y)
        y -= 20

        c.setFont("Helvetica", 10)
        for linha in texto_completo.splitlines():
            partes = [linha[i:i + 90] for i in range(0, len(linha), 90)] or [""]
            for p in partes:
                if y < 50:
                    c.showPage()
                    y = altura - 50
                    c.setFont("Helvetica", 10)
                c.drawString(40, y, p)
                y -= 14

        c.save()
        return nome_pdf
    except Exception:
        return None


def analisar_curriculo_local(texto, vaga):
    """Calcula score, identifica habilidades e gera análise resumida."""
    texto_lower = (texto or "").lower()
    palavras_chave = [
        "produção", "qualidade", "iso 9001", "injeção", "engenharia", "solidworks",
        "autocad", "excel", "manutenção", "laboratório", "metrologia", "logística",
        "liderança", "design", "illustrator", "photoshop", "erp", "industrial", "segurança"
    ]
    encontradas = [p.title() for p in palavras_chave if p in texto_lower]
    habilidades = ", ".join(encontradas[:6]) if encontradas else "Perfil Geral / Operacional"

    base_score = 62 + min(len(encontradas) * 5, 33)
    if any(p in texto_lower for p in vaga.lower().split() if len(p) > 3):
        base_score = min(base_score + 5, 98)

    analise = {
        "resumo": f"Candidato(a) interessado(a) na vaga de {vaga}. Competências identificadas: {habilidades}.",
        "pontos_positivos": [
            f"Aderência inicial de {base_score}% com os critérios técnicos.",
            f"Palavras-chave identificadas: {habilidades}."
        ],
        "pontos_negativos": [
            "Confirmar disponibilidade de horário e turno na entrevista.",
            "Validar experiência prática presencial."
        ]
    }
    return base_score, habilidades, analise


# ==============================================================================
# ROTAS PRINCIPAIS E ARQUIVOS
# ==============================================================================

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


# ==============================================================================
# AUTENTICAÇÃO (CANDIDATO E RH)
# ==============================================================================

@app.route("/api/auth/candidato", methods=["POST"])
def auth_candidato():
    try:
        data = request.get_json(force=True, silent=True) or {}
        acao = (data.get("acao") or "login").strip()
        email = (data.get("email") or "").strip().lower()
        senha = (data.get("senha") or "").strip()

        if not email or not senha:
            return jsonify({"status": "erro", "mensagem": "Preencha e-mail e senha."}), 400

        if acao == "cadastro":
            nome = (data.get("nome") or "").strip()
            if not nome:
                return jsonify({"status": "erro", "mensagem": "Preencha seu nome completo."}), 400
            user = db.registrar_candidato(nome, email, senha)
            if user:
                return jsonify({"status": "ok", "usuario": user}), 201
            return jsonify({"status": "erro", "mensagem": "E-mail já cadastrado."}), 400
        else:
            user = db.autenticar_candidato(email, senha)
            if user:
                return jsonify({"status": "ok", "usuario": user}), 200
            return jsonify({"status": "erro", "mensagem": "E-mail ou senha inválidos."}), 401
    except Exception as e:
        print("ERRO EM /api/auth/candidato:", e)
        return jsonify({"status": "erro", "mensagem": f"Erro interno no banco: {e}"}), 500


@app.route("/api/auth/rh", methods=["POST"])
def auth_rh():
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    senha = (data.get("senha") or "").strip()

    if email == RH_EMAIL_AUTORIZADO and senha == RH_SENHA_AUTORIZADA:
        return jsonify({"status": "ok"}), 200
    return jsonify({"status": "erro", "mensagem": "Credenciais do RH inválidas."}), 401


# ==============================================================================
# CANDIDATURAS E PAINEL RH
# ==============================================================================

@app.route("/api/candidaturas", methods=["POST"])
def criar_candidatura():
    try:
        nome = (request.form.get("nome") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        telefone = (request.form.get("telefone") or "").strip()
        vaga = (request.form.get("vaga") or "Banco de Talentos").strip()
        usuario_id = request.form.get("usuario_id") or None

        arquivos = request.files.getlist("arquivos")
        if not arquivos:
            return jsonify({"status": "erro", "mensagem": "Nenhum arquivo enviado."}), 400

        nomes_salvos = []
        textos_extraidos = []
        houve_imagem = False
        ts = int(time.time() * 1000)

        for idx, arq in enumerate(arquivos):
            if not arq or not arq.filename:
                continue
            seguro = secure_filename(arq.filename)
            nome_final = f"{ts}_{idx}_{seguro}"
            caminho = os.path.join(app.config["UPLOAD_FOLDER"], nome_final)
            arq.save(caminho)
            nomes_salvos.append(nome_final)

            ext = os.path.splitext(nome_final)[1].lower()
            if ext in [".jpg", ".jpeg", ".png", ".bmp", ".webp"]:
                houve_imagem = True

            txt = extrair_texto_arquivo(caminho)
            if txt:
                textos_extraidos.append(f"--- Página {idx + 1} ---\n{txt}")

        texto_completo = "\n\n".join(textos_extraidos) or "Currículo anexado sem texto legível extraído."

        # Se enviou foto/imagem, gera também o PDF digitado consolidado
        if houve_imagem:
            pdf_gerado = gerar_pdf_digitado(texto_completo, nome, vaga, ts)
            if pdf_gerado:
                nomes_salvos.insert(0, pdf_gerado)

        score, habilidades, analise = analisar_curriculo_local(texto_completo, vaga)
        bloco_analise = (
            f"\n\n=== ANALISE_JSON ===\n"
            f"{json.dumps(analise, ensure_ascii=False)}\n"
            f"=== FIM_ANALISE_JSON ==="
        )
        texto_para_banco = texto_completo + bloco_analise

        db.salvar_candidatura(
            usuario_id=usuario_id,
            nome=nome,
            email=email,
            telefone=telefone,
            vaga=vaga,
            arquivo_nome=json.dumps(nomes_salvos),
            texto_extraido=texto_para_banco,
            habilidades=habilidades,
            score=score
        )

        return jsonify({"status": "ok", "score": score, "habilidades": habilidades}), 201
    except Exception as e:
        print("ERRO EM /api/candidaturas:", e)
        return jsonify({"status": "erro", "mensagem": str(e)}), 500


@app.route("/api/candidaturas/usuario/<path:email>", methods=["GET"])
def listar_candidaturas_usuario(email):
    lista = db.listar_candidaturas_por_email(email.strip().lower())
    return jsonify(lista)


@app.route("/api/rh/candidaturas", methods=["GET"])
def listar_candidaturas_rh():
    lista = db.listar_todas_candidaturas()
    return jsonify(lista)


@app.route("/api/rh/candidaturas/<int:cand_id>/decisao", methods=["POST"])
def decisao_rh(cand_id):
    data = request.get_json(force=True, silent=True) or {}
    status = (data.get("status") or "Em Análise").strip()
    mensagem = (data.get("mensagem") or "").strip()

    db.atualizar_status_candidatura(cand_id, status, mensagem)
    return jsonify({"status": "ok"})


# ==============================================================================
# CHATBOT INTELIGENTE E SEGURO (CANDIDATO E RH)
# ==============================================================================

@app.route("/api/chat", methods=["POST"])
def chat_assistente():
    data = request.get_json(force=True, silent=True) or {}
    perfil = (data.get("perfil") or "candidato").strip().lower()
    mensagem = (data.get("mensagem") or "").strip()
    vagas = data.get("vagas") or []

    if not mensagem:
        return jsonify({"resposta": "Digite sua pergunta para que eu possa ajudar."})

    msg_lower = mensagem.lower()

    # 1. REGRA DE SEGURANÇA: Bloqueia qualquer tentativa de obter acesso, senha ou login do RH
    termos_restritos = [
        "acesso ao rh", "acesso rh", "entrar no rh", "login do rh", "login rh",
        "senha do rh", "senha rh", "email do rh", "e-mail do rh", "credencial",
        "painel do rh", "painel rh", "como acesso o rh", "como entro no rh",
        "qual a senha", "qual o login", "area restrita", "área restrita"
    ]
    if perfil != "rh" and any(t in msg_lower for t in termos_restritos):
        return jsonify({
            "resposta": "🔒 O acesso ao Painel RH é restrito somente para quem tem acesso autorizado."
        })

    # 2. RESPOSTAS INTELIGENTES E INSTANTÂNEAS PARA O CANDIDATO
    if perfil != "rh":
        if any(k in msg_lower for k in ["vaga", "oportunidade", "aberta", "cargo", "trabalhar"]):
            if vagas:
                lista_txt = "\n".join([
                    f"• {v.get('titulo')} ({v.get('local')} • {v.get('modalidade', 'Presencial')}) — Escolaridade: {v.get('escolaridade', 'A consultar')}"
                    for v in vagas
                ])
                return jsonify({
                    "resposta": f"Temos {len(vagas)} vaga(s) aberta(s) no momento na STARPLAST:\n\n{lista_txt}\n\n💡 Faça login como candidato e clique em 'Portal de Vagas' para ver experiência, idiomas e informática exigidos em cada uma."
                })

        if any(k in msg_lower for k in ["foto", "imagem", "pdf", "camera", "câmera", "impresso", "papel", "enviar"]):
            return jsonify({
                "resposta": "📄 Você pode enviar seu currículo em PDF pronto OU tirar fotos do seu currículo impresso (frente e verso) usando o botão 'Tirar Fotos Agora'. O sistema lê o texto automaticamente via OCR local e converte tudo em um PDF digitado para o RH."
            })

        if any(k in msg_lower for k in ["banco de talentos", "futura", "não achei", "nao achei", "sem vaga"]):
            return jsonify({
                "resposta": "🗂️ Mesmo que não haja uma vaga aberta para o seu perfil hoje, selecione a opção 'Banco de Talentos — Guardar para Futuras Vagas' ao enviar seu currículo. Seu perfil ficará salvo para futuras oportunidades nas plantas de Iracemápolis (SP) e Salvador (BA)."
            })

        if any(k in msg_lower for k in ["onde", "planta", "fábrica", "fabrica", "endereço", "endereco", "iracemapolis", "iracemápolis", "salvador", "empresa", "starplast"]):
            return jsonify({
                "resposta": "🏭 A STARPLAST é líder na fabricação de capacetes na América Latina (marcas Bieffe, Peels, Fly e Polisport), com certificação ISO 9001:2015 e unidades industriais em Iracemápolis (SP) e Salvador (BA)."
            })

        if any(k in msg_lower for k in ["status", "acompanhar", "resultado", "aprovado", "retorno", "demora"]):
            return jsonify({
                "resposta": "⏱️ Assim que você envia seu currículo, ele aparece na aba 'Acompanhamento em Tempo Real' do seu Painel do Candidato. Quando o RH avaliar seu perfil, o status mudará automaticamente para Aprovado, Guardado no Banco de Dados ou Reprovado, junto com a mensagem de retorno."
            })

        if any(k in msg_lower for k in ["lgpd", "seguro", "dados", "privacidade", "sigilo"]):
            return jsonify({
                "resposta": "🛡️ Totalmente seguro! Todo o processamento (OCR, Inteligência Artificial e banco de dados) roda 100% na rede interna (Intranet) da STARPLAST, em total conformidade com a LGPD — seus dados nunca são enviados para servidores externos."
            })

    # 3. CONSULTA AO OLLAMA LOCAL COM CONTEXTO COMPLETO PARA PERGUNTAS ABERTAS OU ANÁLISE DO RH
    contexto_vagas = "\n".join([
        f"- {v.get('titulo')} | Local: {v.get('local')} | Modelo: {v.get('modalidade')} | Escolaridade: {v.get('escolaridade')} | Experiência: {v.get('experiencia')} | Idiomas: {v.get('idiomas')} | Informática: {v.get('informatica')}"
        for v in vagas
    ])

    if perfil == "rh":
        candidatos = db.listar_todas_candidaturas()
        resumo_cands = "\n".join([
            f"- {c['nome']} | Vaga: {c['vaga']} | Score: {c['score_compatibilidade']}% | Status: {c['status']} | Skills: {c['habilidades_detectadas']}"
            for c in candidatos[:25]
        ]) or "Nenhum currículo cadastrado ainda."

        prompt_sistema = (
            "Você é o Assistente Analítico de RH da STARPLAST (fábrica de capacetes Bieffe, Peels, Fly e Polisport). "
            "Responda em português de forma objetiva, profissional e útil usando os dados reais abaixo.\n\n"
            f"VAGAS ATIVAS:\n{contexto_vagas}\n\n"
            f"CANDIDATOS NO BANCO:\n{resumo_cands}\n\n"
            f"Pergunta do RH: {mensagem}"
        )
    else:
        prompt_sistema = (
            "Você é o Assistente Virtual de Carreiras da STARPLAST (fábrica de capacetes Bieffe, Peels, Fly e Polisport, unidades em Iracemápolis-SP e Salvador-BA). "
            "REGRA INVIOLÁVEL: Se o usuário perguntar qualquer coisa sobre acesso ao RH, senha do RH, login do RH ou área restrita, responda APENAS: "
            "'O acesso ao Painel RH é restrito somente para quem tem acesso autorizado.'\n"
            "Para dúvidas de candidatos, seja cordial, claro e objetivo usando as vagas abaixo:\n"
            f"{contexto_vagas}\n\n"
            f"Pergunta do candidato: {mensagem}"
        )

    try:
        resp_ollama = requests.post(
            "http://127.0.0.1:11434/api/generate",
            json={"model": "qwen2.5:0.5b", "prompt": prompt_sistema, "stream": False},
            timeout=25
        )
        if resp_ollama.ok:
            texto_ia = (resp_ollama.json().get("response") or "").strip()
            if texto_ia:
                return jsonify({"resposta": texto_ia})
    except Exception:
        pass

    if perfil == "rh":
        return jsonify({
            "resposta": "Posso ajudar você a filtrar candidatos por score, resumir currículos ou comparar perfis com as vagas ativas. Tente perguntar: 'Quais candidatos têm maior score?' ou 'Resuma os candidatos em análise'."
        })
    return jsonify({
        "resposta": "Posso ajudar com informações sobre nossas vagas abertas, requisitos (escolaridade, experiência, idiomas, informática), envio de currículo em PDF ou foto, unidades de Iracemápolis (SP) e Salvador (BA) ou Banco de Talentos. Como posso ajudar?"
    })


if __name__ == "__main__":
    db.init_db()
    ip_rede = obter_ip_local()
    print("=" * 60)
    print("  BANCO DE TALENTOS STARPLAST - MODO INTRANET (REDE INTERNA)")
    print("  Acesso neste computador : http://127.0.0.1:5000")
    print(f"  Acesso na rede da empresa: http://{ip_rede}:5000")
    print("=" * 60)
    app.run(host="0.0.0.0", port=5000, debug=False)