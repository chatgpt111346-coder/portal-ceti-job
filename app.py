from flask import Flask, render_template_string, request, redirect, session, url_for, abort
import calendar
import os
import secrets
import sqlite3
from datetime import datetime

from markupsafe import escape
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
# Defina SECRET_KEY no ambiente em produção. Sem isso, uma chave aleatória é gerada
# a cada inicialização (as sessões expiram quando o servidor reinicia).
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,   # JavaScript não lê o cookie de sessão
    SESSION_COOKIE_SAMESITE="Lax",  # reforça a proteção contra CSRF
)

SENHA_ADMIN_INICIAL = os.environ.get("ADMIN_SENHA", "1234")


def esc(valor):
    """Escapa HTML e também chaves {}, para que texto digitado por usuários
    nunca seja interpretado pelo Jinja dentro de render_template_string."""
    return str(escape(valor if valor is not None else "")).replace("{", "&#123;").replace("}", "&#125;")


def conectar():
    return sqlite3.connect("banco.db")


def inicializar_banco():
    """Cria as tabelas (usuarios, avisos), garante colunas novas e o usuário admin."""
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT UNIQUE NOT NULL,
            senha TEXT NOT NULL,
            turma TEXT,
            tipo TEXT DEFAULT 'aluno'
        )
    """)

    cursor.execute("PRAGMA table_info(usuarios)")
    colunas_existentes = [linha[1] for linha in cursor.fetchall()]
    if "turma" not in colunas_existentes:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN turma TEXT")
    if "tipo" not in colunas_existentes:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN tipo TEXT DEFAULT 'aluno'")

    # turma NULL = aviso para todas as turmas
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS avisos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            turma TEXT,
            texto TEXT NOT NULL,
            autor TEXT NOT NULL,
            criado_em TEXT NOT NULL
        )
    """)

    cursor.execute("SELECT usuario FROM usuarios WHERE usuario = ?", ("admin",))
    if not cursor.fetchone():
        senha_hash = generate_password_hash(SENHA_ADMIN_INICIAL)
        cursor.execute(
            "INSERT INTO usuarios (usuario, senha, turma, tipo) VALUES (?, ?, ?, ?)",
            ("admin", senha_hash, None, "admin")
        )
    else:
        cursor.execute("UPDATE usuarios SET tipo = 'admin' WHERE usuario = 'admin'")

    conn.commit()
    conn.close()


# --- CSRF ---
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def csrf_input():
    return f'<input type="hidden" name="csrf" value="{csrf_token()}">'


@app.before_request
def verificar_csrf():
    if request.method == "POST":
        token = request.form.get("csrf")
        if not token or token != session.get("csrf"):
            abort(400, "Token de segurança inválido. Volte e tente novamente.")


# --- CONFIGURAÇÕES FIXAS 2026 ---
ANO_FIXO = 2026
MESES_NOME = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
DIAS_SEMANA_PY = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]

eventos_fixos = {
    1: {1: "Férias coletivas", 6: "Matrícula presencial", 26: "Semana formativa"},
    2: {2: "Formação tecnológica", 9: "Planejamento", 16: "Feriado", 17: "Feriado", 18: "Feriado", 19: "Início das aulas"},
    3: {2: "Avaliação diagnóstica", 14: "Reposição de aulas", 16: "1º Miniteste", 26: "NM1 (1º Tri)"},
    4: {2: "Feriado", 3: "Feriado", 13: "2º Miniteste", 18: "Reposição", 21: "Feriado", 23: "1º Simulado"},
    5: {1: "Feriado", 11: "3º Miniteste", 16: "Reposição", 18: "Simulado ENEM+", 22: "NM3 (1º Tri)", 25: "Início 2º Tri"},
    6: {1: "Conselho Classe", 4: "Feriado", 8: "4º Miniteste", 19: "NM1 (2º Tri)", 20: "Reposição"},
    7: {10: "2º Simulado", 11: "Fim 1º Semestre", 13: "Férias coletivas", 28: "Planejamento", 30: "Início 2º Semestre"},
    8: {10: "5º Miniteste", 15: "Sábado Letivo", 22: "Reposição", 31: "2º Simulado ENEM+"},
    9: {4: "NM3 (2º Tri)", 7: "Feriado", 8: "Início 3º Tri", 14: "6º Miniteste / Conselho", 19: "Reposição"},
    10: {2: "NM1 (3º Tri)", 5: "7º Miniteste", 12: "Feriado", 15: "Feriado", 19: "Feriado", 24: "Reposição", 26: "3º Simulado ENEM+", 30: "Feriado"},
    11: {1: "ENEM 2026", 2: "Feriado", 6: "NM2 (3º Tri)", 14: "Reposição", 16: "8º Miniteste", 20: "Feriado"},
    12: {4: "3º Simulado", 11: "NM3 (3º Tri)", 14: "Recuperação Paralela", 16: "Término Ano Letivo", 18: "Recuperação Final", 21: "Provas Finais", 23: "Férias"}
}
eventos_privados = {}

horarios_escolares = {
    "1A": {
        "Segunda": ["Física (Paulo)", "Física (Paulo)", "Zootecnia (Erika)", "Zootecnia (Erika)", "Espanhol (Gilmara)", "Artes (Gilmara)", "Olericultura (Erika)", "Olericultura (Erika)"],
        "Terça": ["Agroecologia (Erika)", "Agroecologia (Erika)", "Geoprocessamento (Erika)", "Geoprocessamento (Erika)", "Matemática (Joaquim)", "Matemática (Joaquim)", "Forragicultura (Erika)", "Forragicultura (Erika)"],
        "Quarta": ["Geografia (Vânia)", "Geografia (Vânia)", "Ed. Física (Thais)", "Esportes (Thais)", "Sociologia (Vânia)", "Int. Artes (Emerson)", "História (Denis)", "História (Denis)"],
        "Quinta": ["Português (Sorley)", "Português (Sorley)", "Biologia (Emerson)", "Biologia (Emerson)", "Filosofia (Denis)", "Projeto de Vida (M. Noelia)", "Matemática/Rec (Joaquim)", "Olimpíada (Paulo)"],
        "Sexta": ["Leitura/Produção (Sorley)", "Português/Recom (Sorley)", "Química (Marcos)", "Química (Marcos)", "Matemática (Joaquim)", "Ed. Financeira (Joaquim)", "Inglês (M. Noelia)", "Inglês (M. Noelia)"]
    },
    "1B": {
        "Segunda": ["Geografia (Vânia)", "Geografia (Vânia)", "Física (Paulo)", "Física (Paulo)", "Matemática/Rec (Euclides)", "Forragicultura (Wemerson)", "Espanhol (Gilmara)", "Artes (Gilmara)"],
        "Terça": ["Int. Artes (Julio)", "Clube de Leitura (Janylle)", "Biologia (Emerson)", "Biologia (Emerson)", "Ed. Física (Thais)", "Esportes (Thais)", "Matemática (Joaquim)", "Matemática (Joaquim)"],
        "Quarta": ["Geoprocessamento (Wemerson)", "Geoprocessamento (Wemerson)", "História (Denis)", "História (Denis)", "Filosofia (Denis)", "Sociologia (Vânia)", "Matemática (Joaquim)", "Ed. Financeira (Joaquim)"],
        "Quinta": ["Agroecologia (Wemerson)", "Agroecologia (Wemerson)", "Forragicultura (Wemerson)", "Projeto de Vida (M. Noelia)", "Leitura/Produção (Sorley)", "Português/Recom (Sorley)", "Zootecnia (Wemerson)", "Zootecnia (Wemerson)"],
        "Sexta": ["Inglês (M. Noelia)", "Inglês (M. Noelia)", "Olericultura (Wemerson)", "Olericultura (Wemerson)", "Português (Sorley)", "Português (Sorley)", "Química (Marcos)", "Química (Marcos)"]
    },
    "2B": {
        "Segunda": ["Desenvolvimento de Sistemas (Wemerson)", "Desenvolvimento de Sistemas (Wemerson)", "Desenvolvimento de Sistemas (Wemerson)", "Desenvolvimento de Sistemas (Wemerson)", "Desenvolvimento de Sistemas (Wemerson)", "Matemática/Rec (Euclides)", "Geografia (Vânia)", "Sociologia (Vânia)"],
        "Terça": ["Desenvolvimento de Sistemas (Wemerson)", "Espanhol (Gilmara)", "Ed. Física (Thais)", "Esportes (Thais)", "Biologia (Emerson)", "Biologia (Emerson)", "Clube de Leitura (Janylle)", "Artes (Janylle)"],
        "Quarta": ["Filosofia (Denis)", "Int. Artes (Emerson)", "Desenvolvimento de Sistemas (Wemerson)", "Desenvolvimento de Sistemas (Wemerson)", "Química (Marcos)", "Química (Marcos)", "Português (Vanessa)", "Português (Vanessa)"],
        "Quinta": ["Física (Paulo)", "Física (Paulo)", "Português/Recom (Sorley)", "Português/Recom (Sorley)", "Matemática (Joaquim)", "História (Denis)", "Inglês (M. Noelia)", "Inglês Aprof. (M. Noelia)"],
        "Sexta": ["Desenvolvimento de Sistemas (Wemerson)", "Desenvolvimento de Sistemas (Wemerson)", "Projeto de Vida (Sorley)", "Matemática (H. Estudo) (Joaquim)", "Matemática/Rec (Euclides)", "Leitura/Produção (Vanessa)", "Matemática (Joaquim)", "Ed. Financeira (Joaquim)"]
    },
    "3A": {
        "Segunda": ["Matemática (Euclides)", "Matemática (Euclides)", "Ed. Trânsito (Emerson)", "Ed. Trânsito (Emerson)", "Física (Paulo)", "Física (Paulo)", "Matemática (Euclides)", "Matemática/Rec (Euclides)"],
        "Terça": ["Ed. Trânsito (Emerson)", "Ed. Trânsito (Emerson)", "Inglês (Janylle)", "Inglês (Janylle)", "Biologia (Erika)", "Cultura/Artes (Janylle)", "Ed. Física (Thais)", "Esportes (Thais)"],
        "Quarta": ["Int. Artes (Emerson)", "Filosofia (Denis)", "Geografia (Vânia)", "Sociologia (Vânia)", "Português (Vanessa)", "Português (Vanessa)", "Química (Marcos)", "Química (Marcos)"],
        "Quinta": ["Desenvolvimento de Sistemas (Josean)", "Desenvolvimento de Sistemas (Josean)", "Desenvolvimento de Sistemas (Josean)", "Desenvolvimento de Sistemas (Josean)", "Português/Recom (Vanessa)", "Português/Recom (Vanessa)", "Projeto Aprof. C. Natureza (Paulo)", "História (Denis)"],
        "Sexta": ["Desenvolvimento de Sistemas (Josean)", "Desenvolvimento de Sistemas (Josean)", "Desenvolvimento de Sistemas (Josean)", "Matemática (H. Estudo) (Euclides)", "Português (Vanessa)", "Desenvolvimento de Sistemas (Josean)", "Desenvolvimento de Sistemas (Josean)", "Desenvolvimento de Sistemas (Josean)"]
    },
    "3B": {
        "Segunda": ["Espanhol (Gilmara)", "Artes (Gilmara)", "Matemática (Euclides)", "Matemática (Euclides)", "Ed. Física (Thais)", "Esportes (Thais)", "Física (Paulo)", "Física (Paulo)"],
        "Terça": ["Cultura/Artes (Janylle)", "Desenvolvimento de Sistemas (Julio)", "Desenvolvimento de Sistemas (Julio)", "Desenvolvimento de Sistemas (Julio)", "Desenvolvimento de Sistemas (Julio)", "Biologia (Erika)", "Ed. Trânsito (Emerson)", "Ed. Trânsito (Emerson)"],
        "Quarta": ["Desenvolvimento de Sistemas (Julio)", "Desenvolvimento de Sistemas (Julio)", "Desenvolvimento de Sistemas (Julio)", "Desenvolvimento de Sistemas (Julio)", "Int. Artes (Julio)", "História (Denis)", "Geografia (Vânia)", "Geografia (Vânia)"],
        "Quinta": ["Desenvolvimento de Sistemas (Julio)", "Desenvolvimento de Sistemas (Julio)", "Português (Vanessa)", "Português (Vanessa)", "Inglês (M. Noelia)", "Projeto Aprof. C. Natureza (Paulo)", "Filosofia (Denis)", "Português (Vanessa)"],
        "Sexta": ["Matemática (Euclides)", "Matemática Recomp. (Euclides)", "Matemática (H. Estudo) (Euclides)", "Inglês (M. Noelia)", "Química (Marcos)", "Química (Marcos)", "Português/Recom (Vanessa)", "Português/Recom (Vanessa)"]
    }
}

TURMAS_DISPONIVEIS = list(horarios_escolares.keys())


def obter_materiais_hoje(turma):
    """Retorna (dia_semana, lista_de_materias) da grade da turma para hoje."""
    hoje = datetime.now()
    dia_semana = DIAS_SEMANA_PY[hoje.weekday()]
    grade_turma = horarios_escolares.get(turma, {})
    aulas_hoje = grade_turma.get(dia_semana, [])

    materias = []
    for aula in aulas_hoje:
        materia = aula.split(" (")[0].strip()
        if materia and materia not in materias:
            materias.append(materia)
    return dia_semana, materias


def obter_provas_proximas(dias_limite=10):
    """Varre o calendário 2026 procurando avaliações nos próximos `dias_limite` dias."""
    palavras_chave = ["NM", "Simulado", "Miniteste", "Recuperação", "Prova", "ENEM"]
    hoje = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    resultados = []

    for mes, dias in eventos_fixos.items():
        for dia, texto in dias.items():
            if any(p.lower() in texto.lower() for p in palavras_chave):
                try:
                    data_evento = datetime(2026, mes, dia)
                except ValueError:
                    continue
                delta = (data_evento - hoje).days
                if 0 <= delta <= dias_limite:
                    resultados.append((delta, mes, dia, texto))

    resultados.sort(key=lambda x: x[0])
    return resultados


def obter_avisos(turma, eh_admin=False, limite=8):
    """Avisos que o usuário deve ver: os da sua turma + os gerais (turma NULL).
    Admin vê todos."""
    conn = conectar()
    cursor = conn.cursor()
    if eh_admin:
        cursor.execute(
            "SELECT id, turma, texto, autor, criado_em FROM avisos ORDER BY id DESC LIMIT ?",
            (limite,)
        )
    elif turma:
        cursor.execute(
            "SELECT id, turma, texto, autor, criado_em FROM avisos "
            "WHERE turma IS NULL OR turma = ? ORDER BY id DESC LIMIT ?",
            (turma, limite)
        )
    else:
        cursor.execute(
            "SELECT id, turma, texto, autor, criado_em FROM avisos "
            "WHERE turma IS NULL ORDER BY id DESC LIMIT ?",
            (limite,)
        )
    linhas = cursor.fetchall()
    conn.close()
    return linhas


def gerar_navbar(exibir_voltar=False):
    user = esc(session.get("usuario_logado", "Usuário"))
    turma = session.get("turma")
    tipo = session.get("tipo")
    seta = '<a href="/" class="text-white me-3" style="text-decoration:none;">&#8592; Início</a>' if exibir_voltar else ""
    admin_link = '<a href="/admin" class="btn btn-warning btn-sm me-2">⚙️ Admin</a>' if tipo == "admin" else ""
    professor_link = '<a href="/professor" class="btn btn-info btn-sm me-2">👩‍🏫 Professor</a>' if tipo == "professor" else ""
    label_usuario = f"{user} ({esc(turma)})" if turma else user
    return f"""
    <nav class="navbar navbar-dark shadow-sm" style="background:#155888; padding: 10px 12px;">
      <div class="container-fluid flex-wrap gap-2">
        <div class="d-flex align-items-center flex-wrap">{seta}<span class="navbar-brand mb-0" style="font-size: 1.1rem;">🎓 Sistema Escolar 2026</span></div>
        <div class="text-white small font-monospace d-flex align-items-center flex-wrap gap-2 ms-auto">{admin_link}{professor_link}<span>{label_usuario}</span> <a href="/logout" class="btn btn-danger btn-sm">Sair</a></div>
      </div>
    </nav>"""


@app.route("/")
def home():
    if "usuario_logado" not in session:
        return redirect(url_for('login'))

    hoje = datetime.now()
    mes_atual = hoje.month
    dia_atual = hoje.day

    # --- LÓGICA INTELIGENTE DE EVENTOS ---
    evento_exibir = eventos_fixos.get(mes_atual, {}).get(dia_atual)

    if not evento_exibir:
        eventos_mes = eventos_fixos.get(mes_atual, {})
        proximos_dias = sorted([d for d in eventos_mes.keys() if d > dia_atual])
        if proximos_dias:
            dia_prox = proximos_dias[0]
            evento_exibir = f"Próximo: Dia {dia_prox:02d} - {eventos_mes[dia_prox]}"
        else:
            evento_exibir = "Consulte o calendário para os eventos de 2026."

    # --- MURAL: LIVROS DO DIA E PROVAS PRÓXIMAS ---
    turma_usuario = session.get("turma")
    if turma_usuario:
        dia_semana_label, livros_hoje = obter_materiais_hoje(turma_usuario)
        if livros_hoje:
            livros_html = "<ul class='mb-0 small ps-3'>" + "".join([f"<li>{esc(m)}</li>" for m in livros_hoje]) + "</ul>"
        else:
            livros_html = "<p class='small text-muted mb-0'>Sem aulas registradas para hoje.</p>"
    else:
        dia_semana_label = DIAS_SEMANA_PY[hoje.weekday()]
        livros_html = "<p class='small text-muted mb-0'>Defina sua turma (fale com a secretaria ou peça pro admin) para ver os livros do dia.</p>"

    provas_proximas = obter_provas_proximas()
    if provas_proximas:
        itens = []
        for delta, mes, dia, texto in provas_proximas[:4]:
            if delta == 0:
                prazo = "Hoje!"
            elif delta == 1:
                prazo = "Amanhã"
            else:
                prazo = f"em {delta} dias"
            itens.append(f"<li><b>{esc(texto)}</b> — {dia:02d}/{mes:02d} ({prazo})</li>")
        provas_html = "<ul class='mb-0 small ps-3'>" + "".join(itens) + "</ul>"
    else:
        provas_html = "<p class='small text-muted mb-0'>Nenhuma prova ou avaliação nos próximos 10 dias.</p>"

    # --- AVISOS DA TURMA (cadastrados pelo admin) ---
    ver_todos = session.get("tipo") in ("admin", "professor")  # professor também vê todos os avisos
    avisos = obter_avisos(turma_usuario, ver_todos)
    if avisos:
        itens_avisos = []
        for _id, turma_aviso, texto, autor, criado_em in avisos:
            if turma_aviso:
                selo = f'<span class="badge bg-primary me-1">Turma {esc(turma_aviso)}</span>'
            else:
                selo = '<span class="badge bg-secondary me-1">Todas as turmas</span>'
            itens_avisos.append(
                f'<li class="mb-3">📣 {selo}<span style="white-space:pre-line">{esc(texto)}</span>'
                f'<div class="text-muted" style="font-size:0.75rem;">{esc(autor)} · {esc(criado_em)}</div></li>'
            )
        avisos_html = '<ul class="list-unstyled mb-0">' + "".join(itens_avisos) + "</ul>"
    else:
        avisos_html = '<p class="small text-muted mb-0">Nenhum aviso para a sua turma no momento.</p>'

    return render_template_string(f"""
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
        <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
        <style>
            .card-dash {{ border: none; border-radius: 15px; transition: 0.3s; background: white; text-decoration: none !important; color: inherit; }}
            .card-dash:hover {{ transform: translateY(-5px); box-shadow: 0 10px 20px rgba(0,0,0,0.1); }}
            .welcome-section {{ background: linear-gradient(45deg, #155888, #2a94d6); color: white; padding: 40px; border-radius: 15px; }}
            .event-card {{ background: #0a2e47; color: #ffca28; border-left: 5px solid #ffca28; min-height: 200px; }}
            .btn-action {{ border-radius: 12px; padding: 20px; }}
            @media (max-width: 767px) {{
                .welcome-section {{ padding: 24px 16px; }}
                .welcome-section h1 {{ font-size: 1.6rem; }}
                .welcome-section .lead {{ font-size: 0.95rem; }}
                .event-card {{ min-height: auto; padding: 20px !important; }}
                .btn-action {{ padding: 14px; }}
                .btn-action .display-4 {{ font-size: 2rem; }}
                .container {{ padding-left: 12px; padding-right: 12px; }}
            }}
        </style>
    </head>
    <body class="bg-light">{gerar_navbar()}
    <div class="container mt-4">
        <div class="welcome-section shadow mb-4 text-center">
            <h1 class="fw-bold">CETI Job de Macedo Brito 🏫</h1>
            <p class="lead">Portal Acadêmico Oficial - Ano Letivo {ANO_FIXO}</p>
        </div>
 
        <div class="row">
            <div class="col-md-8">
                <div class="card card-dash shadow-sm p-4 mb-4">
                    <h4 style="color:#155888">🏛️ Mural de Avisos</h4>
                    <hr>
                    <div class="mb-3">{avisos_html}</div>
                    <hr>
                    <ul class="list-unstyled mb-0">
                        <li class="mb-3">✅ <b>Tempo Integral:</b> Horário de 8 aulas (Manhã e Tarde).</li>
                        <li class="mb-3">📌 <b>Início das Aulas:</b> Confirmado para 19/02/2026.</li>
                        <li class="mb-0">⚠️ <b>Documentação:</b> Verifique sua matrícula na secretaria.</li>
                    </ul>
                </div>
 
                <div class="row mb-4">
                    <div class="col-md-6 mb-3 mb-md-0">
                        <div class="card card-dash shadow-sm p-3 h-100" style="border-left: 5px solid #155888;">
                            <h6 class="fw-bold" style="color:#155888">📚 Livros para hoje ({dia_semana_label})</h6>
                            <hr class="my-2">
                            {livros_html}
                        </div>
