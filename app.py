import os
import json
import time
import socket
import asyncio
import textwrap
import requests
from flask import Flask, render_template, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename
from pypdf import PdfReader
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
from fpdf import FPDF
from database import BancoStarplast

try:
    import winocr
    TEM_WINOCR = True
except Exception:
    TEM_WINOCR = False

try:
    from rapidocr_onnxruntime import RapidOCR
    ocr_engine = RapidOCR()
except Exception:
    ocr_engine = None

app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = "uploads"
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

db = BancoStarplast("starplast_rh.db")

RH_EMAIL_OFICIAL = "contato@starplast.com.br"
RH_SENHA_OFICIAL = "Starplast2026@"


def obter_ip_rede_interna():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def melhorar_qualidade_imagem_para_ocr(caminho_imagem):
    img = Image.open(caminho_imagem)
    img = ImageOps.exif_transpose(img)

    largura, altura = img.size
    if largura < 1600:
        fator = 2.0
        img = img.resize((int(largura * fator), int(altura * fator)), Image.Resampling.LANCZOS)

    img_gray = ImageOps.grayscale(img)
    img_gray = ImageOps.autocontrast(img_gray, cutoff=2)
    img_gray = ImageEnhance.Contrast(img_gray).enhance(1.6)
    img_gray = ImageEnhance.Sharpness(img_gray).enhance(2.0)
    img_gray = img_gray.filter(ImageFilter.MedianFilter(size=3))

    caminho_tratado = caminho_imagem + "_ocr_clean.png"
    img_gray.save(caminho_tratado, "PNG")
    img.close()
    img_gray.close()
    return caminho_tratado


def _rodar_winocr_sync(img_pil):
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        for lang in ["pt-BR", "pt", "en-US"]:
            try:
                res = loop.run_until_complete(winocr.recognize_pil(img_pil, lang=lang))
                if res and getattr(res, "text", "").strip():
                    return res.text.strip()
            except Exception:
                continue
        res = loop.run_until_complete(winocr.recognize_pil(img_pil))
        return getattr(res, "text", "").strip() if res else ""
    finally:
        loop.close()


def extrair_texto_ordenado_imagem(caminho_imagem):
    caminho_tratado = None
    try:
        caminho_tratado = melhorar_qualidade_imagem_para_ocr(caminho_imagem)

        if TEM_WINOCR:
            img_clean = Image.open(caminho_tratado)
            texto_win = _rodar_winocr_sync(img_clean)
            img_clean.close()
            if texto_win and len(texto_win.strip()) > 10:
                return texto_win.strip()

        if ocr_engine:
            resultado, _ = ocr_engine(caminho_tratado)
            if resultado:
                blocos_ordenados = sorted(resultado, key=lambda b: (round(b[0][0][1] / 15), b[0][0][0]))
                linhas_formatadas = []
                y_anterior = None
                linha_atual = []
                for box, texto, conf in blocos_ordenados:
                    y_atual = box[0][1]
                    if y_anterior is not None and abs(y_atual - y_anterior) > 18:
                        linhas_formatadas.append(" ".join(linha_atual))
                        linha_atual = [texto]
                    else:
                        linha_atual.append(texto)
                    y_anterior = y_atual
                if linha_atual:
                    linhas_formatadas.append(" ".join(linha_atual))
                return "\n".join(linhas_formatadas)

        if not TEM_WINOCR and not ocr_engine:
            return "Nenhum motor OCR ativo. Execute no terminal: py -m pip install winocr"

        return ""
    except Exception as e:
        return f"Erro ao reconhecer texto da imagem: {e}"
    finally:
        if caminho_tratado and os.path.exists(caminho_tratado):
            try:
                os.remove(caminho_tratado)
            except Exception:
                pass


def organizar_texto_com_ia(texto_bruto_ocr, nome_candidato, vaga):
    if not texto_bruto_ocr or len(texto_bruto_ocr.strip()) < 15:
        return texto_bruto_ocr

    prompt = f"""
Você é um especialista de digitalização de documentos do RH da STARPLAST.
Abaixo está o texto extraído via OCR de uma foto do currículo de "{nome_candidato}" para a vaga "{vaga}".
Corrija palavras quebradas ou erros evidentes de leitura OCR e organize o currículo de forma limpa e legível em português.
NÃO invente informações que não estejam no texto original:

Texto OCR:
{texto_bruto_ocr[:3500]}
"""
    try:
        resp = requests.post(
            "http://localhost:11434/api/generate",
            json={"model": "qwen2.5:0.5b", "prompt": prompt, "stream": False},
            timeout=25
        )
        if resp.status_code == 200:
            organizado = resp.json().get("response", "").strip()
            if len(organizado) > 30:
                return organizado
    except Exception:
        pass

    return texto_bruto_ocr


def gerar_pdf_em_texto(texto_reconhecido, nome_candidato, vaga, pasta_destino):
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    pdf.set_fill_color(9, 47, 87)
    pdf.rect(0, 0, 210, 26, "F")

    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_xy(15, 7)
    pdf.cell(0, 6, "STARPLAST - CURRICULO DIGITALIZADO (OCR TEXTO)", ln=True)

    pdf.set_font("Helvetica", "", 9)
    pdf.set_x(15)
    cabecalho_sub = f"Candidato: {nome_candidato or 'Nao informado'}  |  Vaga: {vaga or 'Banco de Talentos'}"
    pdf.cell(0, 5, cabecalho_sub.encode("latin-1", "replace").decode("latin-1"), ln=True)

    pdf.set_xy(15, 34)
    pdf.set_text_color(30, 41, 59)
    pdf.set_font("Helvetica", "", 10.5)

    conteudo = texto_reconhecido.strip() or "Nenhum texto legivel foi detectado na imagem enviada. Tente aproximar a camera da folha."

    for paragrafo in conteudo.splitlines():
        linha_limpa = paragrafo.strip()
        if not linha_limpa:
            pdf.ln(3)
            continue

        linhas_quebradas = textwrap.wrap(linha_limpa, width=88) or [""]
        for l in linhas_quebradas:
            texto_seguro = l.encode("latin-1", "replace").decode("latin-1")
            pdf.set_x(15)
            pdf.cell(0, 5.5, texto_seguro, ln=True)

    nome_pdf = f"curriculo_texto_{int(time.time() * 1000)}.pdf"
    caminho_pdf = os.path.join(pasta_destino, nome_pdf)
    pdf.output(caminho_pdf)
    return caminho_pdf


def gerar_resumo_e_pontos(texto_curriculo, vaga, habilidades_lista):
    url = "http://localhost:11434/api/generate"
    prompt = f"""
Você é um especialista de Recursos Humanos da indústria STARPLAST (fabricante de capacetes).
Analise o currículo abaixo para a vaga: "{vaga}".
Retorne APENAS um JSON válido neste formato exato, sem markdown e sem texto fora do JSON:
{{
  "resumo": "Resumo objetivo de 2 a 3 frases sobre a trajetória e perfil do candidato.",
  "pontos_positivos": ["Ponto positivo 1", "Ponto positivo 2", "Ponto positivo 3"],
  "pontos_negativos": ["Ponto negativo ou de atenção 1", "Ponto negativo ou de atenção 2"]
}}

Texto do Currículo:
{texto_curriculo[:3000]}
"""
    try:
        resp = requests.post(
            url,
            json={"model": "qwen2.5:0.5b", "prompt": prompt, "stream": False},
            timeout=25
        )
        if resp.status_code == 200:
            raw = resp.json().get("response", "").strip()
            inicio = raw.find("{")
            fim = raw.rfind("}") + 1
            if inicio != -1 and fim > inicio:
                dados = json.loads(raw[inicio:fim])
                if "resumo" in dados and "pontos_positivos" in dados and "pontos_negativos" in dados:
                    return dados
    except Exception:
        pass

    texto_limpo = " ".join(texto_curriculo.split())
    trecho = texto_limpo[:260] + ("..." if len(texto_limpo) > 260 else "")
    resumo_auto = (
        f"Candidato interessado na oportunidade '{vaga}'. "
        f"Síntese do currículo transcrito: {trecho}" if len(texto_limpo) > 25
        else f"Candidato cadastrado para '{vaga}'. Pouco texto foi captado na fotografia; recomenda-se nova foto mais próxima do documento."
    )

    positivos = []
    if habilidades_lista:
        positivos.append(f"Apresenta aderência técnica em: {', '.join(habilidades_lista[:4])}.")
    if any(k in texto_curriculo.lower() for k in ["experiência", "empresa", "anos", "indústria", "fábrica", "operador", "produção"]):
        positivos.append("Demonstra vivência profissional / ambiente fabril no currículo.")
    if any(k in texto_curriculo.lower() for k in ["curso", "técnico", "superior", "engenharia", "senai", "formação", "médio"]):
        positivos.append("Possui formação acadêmica ou qualificação técnica citada.")
    if not positivos:
        positivos.append("Currículo transcrito para PDF em formato de texto pesquisável.")

    negativos = []
    if len(texto_limpo) < 80:
        negativos.append("Pouco texto reconhecido na foto (aproxime a câmera da folha para maior nitidez).")
    if not habilidades_lista:
        negativos.append(f"Não foram identificadas palavras-chave específicas diretamente ligadas à vaga '{vaga}'.")
    if not any(k in texto_curriculo.lower() for k in ["iso", "qualidade", "segurança", "epi", "nbr"]):
        negativos.append("Ausência de menção explícita a normas de qualidade/segurança industrial (validar na entrevista).")

    return {
        "resumo": resumo_auto,
        "pontos_positivos": positivos,
        "pontos_negativos": negativos
    }


def processar_arquivos_curriculo(lista_caminhos, vaga, nome_candidato=""):
    textos_paginas = []
    origem_fisica = False
    caminhos_imagens = []
    outros_arquivos = []

    for c in lista_caminhos:
        if c.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            caminhos_imagens.append(c)
        else:
            outros_arquivos.append(c)

    arquivos_finais_para_exibir = []

    if caminhos_imagens:
        origem_fisica = True
        textos_ocr_paginas = []

        for idx, img_path in enumerate(caminhos_imagens, start=1):
            texto_reconhecido = extrair_texto_ordenado_imagem(img_path)
            if texto_reconhecido:
                textos_ocr_paginas.append(f"--- PÁGINA {idx} ---\n{texto_reconhecido}")
            try:
                os.remove(img_path)
            except Exception:
                pass

        texto_bruto_unificado = "\n\n".join(textos_ocr_paginas)
        texto_final_curriculo = organizar_texto_com_ia(texto_bruto_unificado, nome_candidato, vaga)
        textos_paginas.append(texto_final_curriculo)

        pdf_gerado = gerar_pdf_em_texto(texto_final_curriculo, nome_candidato, vaga, app.config["UPLOAD_FOLDER"])
        if pdf_gerado:
            arquivos_finais_para_exibir.append(os.path.basename(pdf_gerado))

    for caminho_arquivo in outros_arquivos:
        ext = caminho_arquivo.lower()
        nome_base = os.path.basename(caminho_arquivo)
        arquivos_finais_para_exibir.append(nome_base)

        if ext.endswith(".pdf"):
            try:
                reader = PdfReader(caminho_arquivo)
                conteudo_pdf = "\n".join([(p.extract_text() or "") for p in reader.pages])
                textos_paginas.append(f"--- Documento PDF ({nome_base}) ---\n{conteudo_pdf}")
            except Exception as e:
                textos_paginas.append(f"Erro ao ler PDF ({nome_base}): {e}")
        elif ext.endswith(".txt"):
            with open(caminho_arquivo, "r", encoding="utf-8", errors="ignore") as f:
                textos_paginas.append(f"--- Arquivo TXT ({nome_base}) ---\n{f.read()}")

    texto = "\n\n".join(textos_paginas)

    palavras_chave = [
        "iso 9001", "nbr", "engenharia", "qualidade", "injeção", "produção",
        "operador", "logística", "python", "sql", "design", "solidworks", "autocad", "power bi", "senai"
    ]
    texto_lower = texto.lower()
    encontradas = [p.upper() for p in palavras_chave if p in texto_lower]

    score = min(98, 60 + (len(encontradas) * 8))
    prefixo = "[TEXTO OCR -> PDF] " if origem_fisica else ""
    skills_str = prefixo + (", ".join(encontradas) if encontradas else "Perfil Geral")

    analise_estruturada = gerar_resumo_e_pontos(texto, vaga, encontradas)
    texto_completo = (
        f"=== ANALISE_JSON ===\n{json.dumps(analise_estruturada, ensure_ascii=False)}\n=== FIM_ANALISE_JSON ===\n\n"
        f"{texto}"
    )

    return texto_completo, skills_str, score, arquivos_finais_para_exibir


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/uploads/<path:filename>")
def servir_upload(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


@app.route("/api/auth/candidato", methods=["POST"])
def auth_candidato():
    data = request.json
    acao = data.get("acao")
    email = data.get("email")
    senha = data.get("senha")

    if acao == "cadastro":
        nome = data.get("nome")
        user = db.registrar_candidato(nome, email, senha)
        if user:
            return jsonify({"status": "ok", "usuario": user}), 201
        return jsonify({"status": "erro", "mensagem": "E-mail já cadastrado."}), 400
    else:
        user = db.autenticar_candidato(email, senha)
        if user:
            return jsonify({"status": "ok", "usuario": user}), 200
        return jsonify({"status": "erro", "mensagem": "E-mail ou senha inválidos."}), 401


@app.route("/api/auth/rh", methods=["POST"])
def auth_rh():
    data = request.json or {}
    email = (data.get("email") or "").strip().lower()
    senha = data.get("senha") or ""

    if email == RH_EMAIL_OFICIAL and senha == RH_SENHA_OFICIAL:
        return jsonify({"status": "ok"}), 200
    return jsonify({"status": "erro", "mensagem": "Credenciais institucionais do RH inválidas."}), 401


@app.route("/api/candidaturas", methods=["POST"])
def enviar_candidatura():
    nome = request.form.get("nome")
    email = request.form.get("email")
    telefone = request.form.get("telefone")
    vaga = request.form.get("vaga")
    usuario_id = request.form.get("usuario_id")

    arquivos = request.files.getlist("arquivos")
    if not arquivos or all(a.filename == "" for a in arquivos):
        unico = request.files.get("arquivo")
        arquivos = [unico] if (unico and unico.filename != "") else []

    caminhos_salvos = []
    for idx, arq in enumerate(arquivos):
        if arq and arq.filename != "":
            nome_limpo = secure_filename(arq.filename)
            nome_final = f"{int(time.time())}_{idx+1}_{nome_limpo}"
            caminho_final = os.path.join(app.config["UPLOAD_FOLDER"], nome_final)
            arq.save(caminho_final)
            caminhos_salvos.append(caminho_final)

    texto_pdf = ""
    skills = "Não analisado"
    score = 70
    arquivos_finais = []

    if caminhos_salvos:
        texto_pdf, skills, score, arquivos_finais = processar_arquivos_curriculo(caminhos_salvos, vaga, nome)

    arquivos_json = json.dumps(arquivos_finais, ensure_ascii=False)
    primeiro_caminho = os.path.join(app.config["UPLOAD_FOLDER"], arquivos_finais[0]) if arquivos_finais else ""

    novo_id = db.salvar_candidatura({
        "usuario_id": usuario_id if usuario_id else None,
        "nome": nome,
        "email": email,
        "telefone": telefone,
        "vaga": vaga,
        "arquivo_nome": arquivos_json,
        "arquivo_path": primeiro_caminho,
        "texto_extraido_pdf": texto_pdf,
        "habilidades_detectadas": skills,
        "score_compatibilidade": score
    })

    return jsonify({
        "status": "ok",
        "id": novo_id,
        "score": score,
        "skills": skills,
        "total_arquivos": len(arquivos_finais),
        "mensagem": "Texto extraído da imagem e convertido para PDF digitado com sucesso!"
    }), 201


@app.route("/api/candidaturas/usuario/<email>", methods=["GET"])
def buscar_minhas_candidaturas(email):
    lista = db.listar_por_email_candidato(email)
    resp = jsonify(lista)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp, 200


@app.route("/api/rh/candidaturas", methods=["GET"])
def listar_rh():
    lista = db.listar_todas_candidaturas()
    resp = jsonify(lista)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp, 200


@app.route("/api/rh/candidaturas/<int:cand_id>/decisao", methods=["POST"])
def decisao_rh(cand_id):
    data = request.json or {}
    novo_status = (data.get("status") or "").strip()
    mensagem_rh = data.get("mensagem") or ""

    if not novo_status:
        return jsonify({"status": "erro", "mensagem": "Status inválido."}), 400

    db.atualizar_status_rh(cand_id, novo_status, mensagem_rh)
    return jsonify({
        "status": "ok",
        "novo_status": novo_status,
        "mensagem": f"Status atualizado para {novo_status}!"
    }), 200


@app.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.json or {}
    perfil = data.get("perfil", "candidato")
    mensagem = (data.get("mensagem") or "").strip()
    vagas = data.get("vagas", [])

    if not mensagem:
        return jsonify({"resposta": "Digite sua dúvida para que eu possa ajudar."}), 400

    if perfil == "rh":
        candidaturas = db.listar_todas_candidaturas()
        resumo_cands = "\n".join([
            f"- {c.get('nome')} | Vaga: {c.get('vaga')} | Score: {c.get('score_compatibilidade')}% | Status: {c.get('status')} | Skills: {c.get('habilidades_detectadas')}"
            for c in candidaturas[:20]
        ]) or "Nenhum currículo cadastrado ainda."

        prompt_sistema = (
            "Você é o Assistente Virtual interno do RH da fábrica de capacetes STARPLAST. "
            "Ajude o recrutador a filtrar candidatos, comparar scores e sugerir perguntas de entrevista "
            "com base exclusivamente nos dados abaixo:\n"
            f"{resumo_cands}\n\nPergunta do RH: {mensagem}"
        )
    else:
        lista_vagas_txt = "\n".join([
            f"- {v.get('titulo')} ({v.get('local')} - {v.get('area')})"
            for v in vagas
        ]) or "Banco de Talentos (Futuras Vagas) aberto."

        prompt_sistema = (
            "Você é o Assistente Virtual de Carreiras da STARPLAST (fabricante dos capacetes Bieffe, Peels, Fly e Polisport, "
            "plantas em Iracemápolis-SP e Salvador-BA, certificação ISO 9001:2015). "
            "Responda de forma simpática e objetiva em português sobre vagas e envio de currículo:\n"
            f"Vagas abertas:\n{lista_vagas_txt}\n\nDúvida do candidato: {mensagem}"
        )

    try:
        resp = requests.post(
            "http://localhost:11434/api/generate",
            json={"model": "qwen2.5:0.5b", "prompt": prompt_sistema, "stream": False},
            timeout=20
        )
        if resp.status_code == 200:
            texto_ia = resp.json().get("response", "").strip()
            if texto_ia:
                return jsonify({"resposta": texto_ia}), 200
    except Exception:
        pass

    msg_lower = mensagem.lower()
    if perfil == "rh":
        candidaturas = db.listar_todas_candidaturas()
        aprovados = sum(1 for c in candidaturas if c.get("status") == "Aprovado")
        banco = sum(1 for c in candidaturas if c.get("status") == "Banco de Talentos")
        melhor = max(candidaturas, key=lambda x: x.get("score_compatibilidade", 0), default=None)
        destaque = f" O maior score atual é de {melhor['nome']} ({melhor['score_compatibilidade']}% para {melhor['vaga']})." if melhor else ""
        return jsonify({
            "resposta": f"Temos {len(candidaturas)} currículo(s) no banco ({aprovados} aprovado(s) e {banco} guardado(s) para futuras vagas).{destaque}"
        }), 200
    else:
        if "vaga" in msg_lower or "aberta" in msg_lower:
            nomes = ", ".join([v.get("titulo") for v in vagas]) if vagas else "Banco de Talentos (Futuras Vagas)"
            return jsonify({"resposta": f"As oportunidades disponíveis no momento são: {nomes}. Você também pode deixar seu currículo no Banco de Talentos!"}), 200
        if "foto" in msg_lower or "pdf" in msg_lower or "envi" in msg_lower:
            return jsonify({"resposta": "Você pode anexar seu currículo ou tirar fotos das páginas. O sistema reconhece o texto escrito e gera automaticamente um PDF digitado!"}), 200
        return jsonify({
            "resposta": "Olá! A STARPLAST possui unidades em Iracemápolis (SP) e Salvador (BA). Você pode enviar seu currículo para uma vaga aberta ou deixá-lo no Banco de Talentos e acompanhar o retorno do RH aqui mesmo no painel."
        }), 200


if __name__ == "__main__":
    ip_local = obter_ip_rede_interna()
    print("\n" + "=" * 60)
    print("  BANCO DE TALENTOS STARPLAST - MODO INTRANET (REDE INTERNA)")
    print(f"  Acesso neste computador : http://127.0.0.1:5000")
    print(f"  Acesso na rede da empresa: http://{ip_local}:5000")
    print("=" * 60 + "\n")
    app.run(host="0.0.0.0", port=5000, debug=False)