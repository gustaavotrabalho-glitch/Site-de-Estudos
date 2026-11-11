"""Site de estudos pessoal: cronograma por carga diária, player do YouTube,
simulados, revisão espaçada e histórico. Rode com:  python app.py
"""
import hmac
import json
import os
import random
import re
import sqlite3
import time
from datetime import date, timedelta

from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)

BASE = os.path.dirname(os.path.abspath(__file__))
# No Render, DATA_DIR aponta para o disco persistente (ex.: /var/data).
DB = os.path.join(os.environ.get("DATA_DIR") or BASE, "estudos.db")
EM_PRODUCAO = bool(os.environ.get("RENDER"))
SENHA = os.environ.get("SENHA", "")
if EM_PRODUCAO and not (SENHA and os.environ.get("SECRET_KEY")):
    raise RuntimeError("Defina as variáveis de ambiente SENHA e SECRET_KEY no servidor.")

# Curso de Python 3 do Curso em Vídeo (Gustavo Guanabara)
CURSO_PYTHON = [
    ("Python 3 - Mundo 1: Fundamentos",
     "https://www.youtube.com/playlist?list=PLHz_AreHm4dlKP6QQCekuIPky1CiwmdI6"),
    ("Python 3 - Mundo 2: Estruturas de Controle",
     "https://www.youtube.com/playlist?list=PLHz_AreHm4dk_nZHmxxf_J0WRAqy5Czye"),
    ("Python 3 - Mundo 3: Estruturas Compostas",
     "https://www.youtube.com/playlist?list=PLHz_AreHm4dksnH2jVTIVNviIMBVYyFnH"),
]
INTERVALOS_REVISAO = (1, 7, 30)  # dias após concluir a aula
DIAS_NOME = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or "uso-local"
app.config.update(
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=EM_PRODUCAO,
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024)

with open(os.path.join(BASE, "questoes.json"), encoding="utf-8") as f:
    QUESTOES = json.load(f)
Q_POR_ID = {q["id"]: q for q in QUESTOES}
AULAS_COM_QUESTOES = sorted({q["aula"] for q in QUESTOES})


# ---------------------------------------------------------------- banco
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def fechar(_exc):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def criar_banco():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS cursos(
        id INTEGER PRIMARY KEY, nome TEXT NOT NULL, playlist_url TEXT,
        ordem INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS itens(
        id INTEGER PRIMARY KEY,
        curso_id INTEGER NOT NULL REFERENCES cursos(id) ON DELETE CASCADE,
        pos INTEGER NOT NULL, video_id TEXT NOT NULL, titulo TEXT NOT NULL,
        duracao_seg INTEGER, tipo TEXT DEFAULT 'aula', numero INTEGER,
        concluido_em TEXT, assistido_seg INTEGER DEFAULT 0, notas TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS config(chave TEXT PRIMARY KEY, valor TEXT);
    CREATE TABLE IF NOT EXISTS estudo_dia(dia TEXT PRIMARY KEY, seg INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS tentativas(
        id INTEGER PRIMARY KEY, feita_em TEXT, escopo TEXT, total INTEGER, acertos INTEGER);
    CREATE TABLE IF NOT EXISTS respostas(
        id INTEGER PRIMARY KEY,
        tentativa_id INTEGER REFERENCES tentativas(id) ON DELETE CASCADE,
        questao_id TEXT, escolhida INTEGER, correta INTEGER);
    CREATE TABLE IF NOT EXISTS revisoes(
        id INTEGER PRIMARY KEY, aula INTEGER, devida_em TEXT, feita_em TEXT);
    """)
    for chave, valor in (("horas_dia", "8"), ("fator", "1.5"), ("dias", "0,1,2,3,4,5")):
        con.execute("INSERT OR IGNORE INTO config VALUES(?,?)", (chave, valor))
    con.commit()
    con.close()


def ler_config():
    c = {r["chave"]: r["valor"] for r in db().execute("SELECT * FROM config")}
    dias = {int(x) for x in c.get("dias", "").split(",") if x.strip().isdigit()}
    return {
        "horas_dia": max(0.25, float(c.get("horas_dia", 8))),
        "fator": max(1.0, float(c.get("fator", 1.5))),
        "dias": dias or set(range(7)),
    }


# ---------------------------------------------------------------- importação
def classificar(titulo):
    # aceita também os títulos traduzidos ("Python Exercise #001", "Python Course #01")
    m = re.search(r"(?:Exerc[ií]cio\s+Python|Python\s+Exerc[ií]cio|Python\s+Exercise)\s*#?\s*(\d+)", titulo, re.I)
    if m:
        return "exercicio", int(m.group(1))
    m = re.search(r"(?:Curso\s+Python|Python\s+Course)\s*#\s*(\d+)", titulo, re.I)
    if m:
        n = int(m.group(1))
        # no canal, a aula 18 está publicada como "#17 - Listas (Parte 2)"
        if n == 17 and re.search(r"Part[e]?\s*2", titulo, re.I):
            n = 18
        return "aula", n
    return "aula", None


def id_do_video(texto):
    m = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([\w-]{11})", texto)
    if m:
        return m.group(1)
    return texto if re.fullmatch(r"[\w-]{11}", texto) else None


def ler_playlist(url):
    """Lê título, id e duração de cada vídeo da playlist (sem baixar nada)."""
    import yt_dlp
    opcoes = {"extract_flat": "in_playlist", "quiet": True, "no_warnings": True,
              "skip_download": True,
              # sem isso o YouTube pode devolver os títulos traduzidos para inglês
              "extractor_args": {"youtube": {"lang": ["pt"]}}}
    with yt_dlp.YoutubeDL(opcoes) as ydl:
        info = ydl.extract_info(url, download=False)
    videos = []
    for e in info.get("entries") or []:
        if not e or not e.get("id"):
            continue
        titulo = e.get("title") or ""
        if titulo in ("[Private video]", "[Deleted video]"):
            continue
        dur = e.get("duration")
        videos.append({"id": e["id"], "titulo": titulo,
                       "duracao": int(dur) if dur else None})
    return info.get("title") or "Playlist", videos


def gravar_playlist(nome, url, videos):
    """Cria ou atualiza o curso preservando o progresso já registrado."""
    con = db()
    curso = con.execute("SELECT * FROM cursos WHERE playlist_url=?", (url,)).fetchone()
    if curso:
        cid = curso["id"]
    else:
        ordem = con.execute("SELECT COALESCE(MAX(ordem),0)+1 FROM cursos").fetchone()[0]
        cid = con.execute("INSERT INTO cursos(nome, playlist_url, ordem) VALUES(?,?,?)",
                          (nome, url, ordem)).lastrowid
    for pos, v in enumerate(videos, 1):
        tipo, numero = classificar(v["titulo"])
        existe = con.execute("SELECT id FROM itens WHERE curso_id=? AND video_id=?",
                             (cid, v["id"])).fetchone()
        if existe:
            con.execute("""UPDATE itens SET pos=?, titulo=?, tipo=?, numero=?,
                           duracao_seg=COALESCE(?, duracao_seg) WHERE id=?""",
                        (pos, v["titulo"], tipo, numero, v["duracao"], existe["id"]))
        else:
            con.execute("""INSERT INTO itens(curso_id,pos,video_id,titulo,duracao_seg,tipo,numero)
                           VALUES(?,?,?,?,?,?,?)""",
                        (cid, pos, v["id"], v["titulo"], v["duracao"], tipo, numero))
    con.commit()
    return cid


# ---------------------------------------------------------------- cronograma
def custo(item, fator):
    return int((item["duracao_seg"] or 900) * fator)


def montar_plano():
    """Distribui o que falta a partir de hoje, respeitando a carga diária.
    Como é recalculado a cada acesso, dia perdido é replanejado sozinho."""
    cfg = ler_config()
    orc = int(cfg["horas_dia"] * 3600)
    con = db()
    hoje = date.today()
    pend = con.execute("""SELECT i.*, c.nome AS curso FROM itens i
                          JOIN cursos c ON c.id=i.curso_id
                          WHERE i.concluido_em IS NULL
                          ORDER BY c.ordem, c.id, i.pos""").fetchall()
    feitos_hoje = con.execute("SELECT * FROM itens WHERE concluido_em=?",
                              (hoje.isoformat(),)).fetchall()
    gasto = sum(custo(i, cfg["fator"]) for i in feitos_hoje)

    def proximo(d):
        d += timedelta(days=1)
        while d.weekday() not in cfg["dias"]:
            d += timedelta(days=1)
        return d

    d = hoje
    livre = max(0, orc - gasto) if hoje.weekday() in cfg["dias"] else 0
    cheio = False  # True quando o dia começa com a carga inteira livre
    plano, atual, usado = [], [], 0
    for it in pend:
        c = custo(it, cfg["fator"])
        while True:
            if livre >= c or (cheio and not atual):
                atual.append(it)
                usado += c
                livre -= c
                break
            if atual:
                plano.append({"dia": d, "itens": atual, "seg": usado})
            d, atual, usado, livre, cheio = proximo(d), [], 0, orc, True
    if atual:
        plano.append({"dia": d, "itens": atual, "seg": usado})
    return plano, cfg


def sequencia_dias():
    dias = {r[0] for r in db().execute(
        "SELECT DISTINCT concluido_em FROM itens WHERE concluido_em IS NOT NULL")}
    d = date.today()
    if d.isoformat() not in dias:
        d -= timedelta(days=1)
    n = 0
    while d.isoformat() in dias:
        n += 1
        d -= timedelta(days=1)
    return n


def aulas_concluidas():
    return {r[0] for r in db().execute(
        """SELECT numero FROM itens WHERE tipo='aula' AND numero IS NOT NULL
           AND concluido_em IS NOT NULL""")}


def questoes_erradas():
    """Caderno de erros: questões cuja resposta mais recente foi errada."""
    linhas = db().execute("""SELECT questao_id, correta FROM respostas r
        WHERE id=(SELECT MAX(id) FROM respostas WHERE questao_id=r.questao_id)""")
    return [Q_POR_ID[r["questao_id"]] for r in linhas
            if not r["correta"] and r["questao_id"] in Q_POR_ID]


# ---------------------------------------------------------------- filtros
@app.template_filter("tempo")
def fmt_tempo(seg):
    seg = int(seg or 0)
    h, m = divmod(seg // 60, 60)
    return f"{h}h{m:02d}" if h else f"{m} min"


@app.template_filter("dia")
def fmt_dia(d):
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return f"{DIAS_NOME[d.weekday()]} {d.strftime('%d/%m')}"


@app.context_processor
def globais():
    return {"hoje": date.today(), "DIAS_NOME": DIAS_NOME,
            "logado": bool(SENHA) and session.get("ok")}


# ---------------------------------------------------------------- login
# Só existe quando a variável SENHA está definida (servidor). Local, fica aberto.
FALHAS_LOGIN = []  # horários das últimas senhas erradas


@app.before_request
def exigir_login():
    if not SENHA or request.endpoint in ("login", "static") or session.get("ok"):
        return None
    if request.path.startswith("/api/"):
        return jsonify(ok=False), 401
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if not SENHA or session.get("ok"):
        return redirect(url_for("inicio"))
    if request.method == "POST":
        agora = time.time()
        FALHAS_LOGIN[:] = [t for t in FALHAS_LOGIN if agora - t < 600]
        if len(FALHAS_LOGIN) >= 10:
            flash("Muitas tentativas. Aguarde alguns minutos.")
        elif hmac.compare_digest(request.form.get("senha", "").encode(), SENHA.encode()):
            session.clear()
            session["ok"] = True
            session.permanent = True
            return redirect(url_for("inicio"))
        else:
            FALHAS_LOGIN.append(agora)
            time.sleep(1)
            flash("Senha incorreta.")
    return render_template("login.html")


@app.post("/sair")
def sair():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- páginas
@app.route("/")
def inicio():
    con = db()
    cursos = con.execute("""SELECT c.*, COUNT(i.id) total,
        SUM(CASE WHEN i.concluido_em IS NOT NULL THEN 1 ELSE 0 END) feitos,
        COALESCE(SUM(i.duracao_seg),0) dur,
        COALESCE(SUM(CASE WHEN i.concluido_em IS NOT NULL THEN i.duracao_seg ELSE 0 END),0) dur_feita
        FROM cursos c LEFT JOIN itens i ON i.curso_id=c.id
        GROUP BY c.id ORDER BY c.ordem, c.id""").fetchall()
    if not cursos:
        return render_template("vazio.html")
    plano, cfg = montar_plano()
    hoje = date.today()
    do_dia = plano[0] if plano and plano[0]["dia"] == hoje else None
    feitos_hoje = con.execute("""SELECT * FROM itens WHERE concluido_em=?
                                 ORDER BY id""", (hoje.isoformat(),)).fetchall()
    revisoes = con.execute("""SELECT aula, MIN(devida_em) devida_em FROM revisoes
        WHERE feita_em IS NULL AND devida_em<=? GROUP BY aula ORDER BY devida_em""",
                           (hoje.isoformat(),)).fetchall()
    total = sum(c["total"] for c in cursos)
    feitos = sum(c["feitos"] or 0 for c in cursos)
    estudo = con.execute("SELECT seg FROM estudo_dia WHERE dia=?",
                         (hoje.isoformat(),)).fetchone()
    return render_template(
        "inicio.html", cursos=cursos, do_dia=do_dia, feitos_hoje=feitos_hoje,
        revisoes=revisoes, total=total, feitos=feitos, cfg=cfg,
        previsao=plano[-1]["dia"] if plano else None, dias_restantes=len(plano),
        sequencia=sequencia_dias(), assistido_hoje=estudo["seg"] if estudo else 0,
        erros=len(questoes_erradas()))


@app.route("/plano")
def plano():
    dias, cfg = montar_plano()
    return render_template("plano.html", dias=dias, cfg=cfg)


@app.route("/aula/<int:item_id>")
def aula(item_id):
    con = db()
    it = con.execute("""SELECT i.*, c.nome AS curso, c.ordem AS c_ordem
        FROM itens i JOIN cursos c ON c.id=i.curso_id WHERE i.id=?""",
                     (item_id,)).fetchone()
    if not it:
        abort(404)
    ordem = [r["id"] for r in con.execute(
        """SELECT i.id FROM itens i JOIN cursos c ON c.id=i.curso_id
           ORDER BY c.ordem, c.id, i.pos""")]
    k = ordem.index(item_id)
    tem_quiz = it["tipo"] == "aula" and it["numero"] in AULAS_COM_QUESTOES
    return render_template(
        "aula.html", it=it, tem_quiz=tem_quiz,
        anterior=ordem[k - 1] if k > 0 else None,
        proxima=ordem[k + 1] if k + 1 < len(ordem) else None)


@app.post("/aula/<int:item_id>/concluir")
def concluir(item_id):
    con = db()
    it = con.execute("SELECT * FROM itens WHERE id=?", (item_id,)).fetchone()
    if not it:
        abort(404)
    hoje = date.today()
    if it["concluido_em"]:
        con.execute("UPDATE itens SET concluido_em=NULL WHERE id=?", (item_id,))
        if it["tipo"] == "aula" and it["numero"]:
            con.execute("DELETE FROM revisoes WHERE aula=? AND feita_em IS NULL",
                        (it["numero"],))
    else:
        con.execute("UPDATE itens SET concluido_em=? WHERE id=?",
                    (hoje.isoformat(), item_id))
        if it["tipo"] == "aula" and it["numero"] in AULAS_COM_QUESTOES:
            con.execute("DELETE FROM revisoes WHERE aula=? AND feita_em IS NULL",
                        (it["numero"],))
            for n in INTERVALOS_REVISAO:
                con.execute("INSERT INTO revisoes(aula, devida_em) VALUES(?,?)",
                            (it["numero"], (hoje + timedelta(days=n)).isoformat()))
    con.commit()
    destino = request.form.get("voltar")
    if destino == "proxima" and request.form.get("proxima"):
        return redirect(url_for("aula", item_id=int(request.form["proxima"])))
    return redirect(url_for("aula", item_id=item_id))


@app.post("/aula/<int:item_id>/notas")
def salvar_notas(item_id):
    db().execute("UPDATE itens SET notas=? WHERE id=?",
                 (request.form.get("notas", ""), item_id))
    db().commit()
    flash("Anotações salvas.")
    return redirect(url_for("aula", item_id=item_id))


@app.post("/api/assistido")
def api_assistido():
    dados = request.get_json(silent=True) or {}
    try:
        item_id = int(dados.get("item_id"))
        seg = max(0, min(int(dados.get("seg", 0)), 120))
    except (TypeError, ValueError):
        return jsonify(ok=False), 400
    con = db()
    con.execute("UPDATE itens SET assistido_seg=assistido_seg+? WHERE id=?", (seg, item_id))
    con.execute("""INSERT INTO estudo_dia(dia, seg) VALUES(?,?)
                   ON CONFLICT(dia) DO UPDATE SET seg=seg+excluded.seg""",
                (date.today().isoformat(), seg))
    con.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- simulados
def escolher_questoes(modo, aula_n=None):
    if modo == "aula":
        return [q for q in QUESTOES if q["aula"] == aula_n], f"Aula {aula_n}"
    if modo == "erros":
        qs = questoes_erradas()
        random.shuffle(qs)
        return qs[:15], "Caderno de erros"
    feitas = aulas_concluidas()
    qs = [q for q in QUESTOES if q["aula"] in feitas]
    random.shuffle(qs)
    return qs[:10], "Simulado geral"


@app.route("/simulado")
def simulado():
    modo = request.args.get("modo")
    if not modo:
        con = db()
        feitas = aulas_concluidas()
        tentativas = con.execute(
            "SELECT * FROM tentativas ORDER BY id DESC LIMIT 10").fetchall()
        return render_template(
            "simulado_menu.html", tentativas=tentativas, erros=len(questoes_erradas()),
            aulas=[(n, n in feitas) for n in AULAS_COM_QUESTOES],
            disponiveis=sum(1 for q in QUESTOES if q["aula"] in feitas))
    aula_n = request.args.get("n", type=int)
    qs, titulo = escolher_questoes(modo, aula_n)
    if not qs:
        flash("Ainda não há questões para esse simulado. Conclua aulas teóricas primeiro.")
        return redirect(url_for("simulado"))
    prova = []
    for q in qs:
        opcoes = list(enumerate(q["opcoes"]))
        random.shuffle(opcoes)
        prova.append({"q": q, "opcoes": opcoes})
    return render_template("simulado.html", prova=prova, titulo=titulo,
                           modo=modo, aula_n=aula_n)


@app.post("/simulado")
def corrigir():
    con = db()
    ids = [i for i in request.form.getlist("qid") if i in Q_POR_ID]
    if not ids:
        return redirect(url_for("simulado"))
    titulo = request.form.get("titulo", "Simulado")
    hoje = date.today().isoformat()
    tid = con.execute("INSERT INTO tentativas(feita_em, escopo, total, acertos) VALUES(?,?,?,0)",
                      (hoje, titulo, len(ids))).lastrowid
    resultado, acertos = [], 0
    for qid in ids:
        q = Q_POR_ID[qid]
        esc = request.form.get(f"r_{qid}", type=int)
        ok = esc == q["correta"]
        acertos += ok
        con.execute("INSERT INTO respostas(tentativa_id, questao_id, escolhida, correta) VALUES(?,?,?,?)",
                    (tid, qid, esc, int(ok)))
        resultado.append({"q": q, "escolhida": esc, "ok": ok})
    con.execute("UPDATE tentativas SET acertos=? WHERE id=?", (acertos, tid))
    aula_n = request.form.get("aula_n", type=int)
    if aula_n:
        con.execute("""UPDATE revisoes SET feita_em=? WHERE aula=? AND feita_em IS NULL
                       AND devida_em<=?""", (hoje, aula_n, hoje))
    con.commit()
    return render_template("resultado.html", resultado=resultado, acertos=acertos,
                           total=len(ids), titulo=titulo)


# ---------------------------------------------------------------- histórico
@app.route("/historico")
def historico():
    con = db()
    hoje = date.today()
    feitos = {r["concluido_em"]: r for r in con.execute(
        """SELECT concluido_em, COUNT(*) n, COALESCE(SUM(duracao_seg),0) dur
           FROM itens WHERE concluido_em IS NOT NULL GROUP BY concluido_em""")}
    estudo = {r["dia"]: r["seg"] for r in con.execute("SELECT * FROM estudo_dia")}
    dias = []
    for k in range(29, -1, -1):
        d = hoje - timedelta(days=k)
        f = feitos.get(d.isoformat())
        dias.append({"dia": d, "n": f["n"] if f else 0, "dur": f["dur"] if f else 0,
                     "assistido": estudo.get(d.isoformat(), 0)})
    maior = max([x["n"] for x in dias] + [1])
    tentativas = con.execute("SELECT * FROM tentativas ORDER BY id DESC LIMIT 30").fetchall()
    por_aula = con.execute("""SELECT questao_id, SUM(correta) ok, COUNT(*) n
                              FROM respostas GROUP BY questao_id""").fetchall()
    desempenho = {}
    for r in por_aula:
        q = Q_POR_ID.get(r["questao_id"])
        if q:
            a = desempenho.setdefault(q["aula"], [0, 0])
            a[0] += r["ok"] or 0
            a[1] += r["n"]
    concluidos = con.execute("""SELECT i.*, c.nome AS curso FROM itens i
        JOIN cursos c ON c.id=i.curso_id WHERE i.concluido_em IS NOT NULL
        ORDER BY i.concluido_em DESC, i.id DESC LIMIT 40""").fetchall()
    return render_template(
        "historico.html", dias=dias, maior=maior, tentativas=tentativas,
        desempenho=sorted(desempenho.items()), concluidos=concluidos,
        total_assistido=sum(estudo.values()), sequencia=sequencia_dias())


# ---------------------------------------------------------------- cursos e config
@app.route("/cursos")
def cursos():
    con = db()
    lista = con.execute("""SELECT c.*, COUNT(i.id) total,
        SUM(CASE WHEN i.concluido_em IS NOT NULL THEN 1 ELSE 0 END) feitos
        FROM cursos c LEFT JOIN itens i ON i.curso_id=c.id
        GROUP BY c.id ORDER BY c.ordem, c.id""").fetchall()
    itens = {c["id"]: con.execute("SELECT * FROM itens WHERE curso_id=? ORDER BY pos",
                                  (c["id"],)).fetchall() for c in lista}
    return render_template("cursos.html", cursos=lista, itens=itens)


def importar(url, nome=None):
    try:
        titulo, videos = ler_playlist(url)
    except Exception as e:  # rede, link inválido, playlist privada
        flash(f"Não consegui ler a playlist ({url}): {str(e)[:200]}")
        return False
    if not videos:
        flash(f"A playlist não retornou vídeos: {url}")
        return False
    gravar_playlist(nome or titulo, url, videos)
    flash(f"{nome or titulo}: {len(videos)} vídeos importados.")
    return True


@app.post("/cursos/importar")
def cursos_importar():
    url = request.form.get("url", "").strip()
    if "list=" not in url:
        flash("Cole o link de uma playlist do YouTube (precisa conter 'list=').")
    else:
        importar(url)
    return redirect(url_for("cursos"))


@app.post("/cursos/importar-python")
def cursos_importar_python():
    ok = [importar(url, nome) for nome, url in CURSO_PYTHON]
    if not all(ok):
        # O YouTube costuma bloquear o yt-dlp em servidores de nuvem:
        # usa a lista de vídeos que acompanha o código.
        with open(os.path.join(BASE, "curso_python.json"), encoding="utf-8") as f:
            n = restaurar(json.load(f))
        flash(f"Usei a lista de vídeos que acompanha o site ({n} vídeos).")
    return redirect(url_for("inicio"))


def restaurar(dados):
    """Grava cursos vindos de um JSON exportado. Progresso que já existe no
    banco é mantido; o do arquivo só preenche o que estiver vazio."""
    con = db()
    total = 0
    for c in dados.get("cursos", []):
        videos = [{"id": str(v["id"]), "titulo": str(v["titulo"]),
                   "duracao": int(v["duracao"]) if v.get("duracao") else None}
                  for v in c.get("videos", [])
                  if re.fullmatch(r"[\w-]{11}", str(v.get("id", "")))]
        if not videos:
            continue
        url = c.get("playlist_url")
        if url:
            cid = gravar_playlist(str(c.get("nome") or "Curso"), url, videos)
        else:  # curso de vídeos avulsos: casa pelo nome
            nome = str(c.get("nome") or "Vídeos avulsos")
            linha = con.execute(
                "SELECT id FROM cursos WHERE nome=? AND playlist_url IS NULL", (nome,)).fetchone()
            if linha:
                cid = linha["id"]
            else:
                ordem = con.execute("SELECT COALESCE(MAX(ordem),0)+1 FROM cursos").fetchone()[0]
                cid = con.execute("INSERT INTO cursos(nome, ordem) VALUES(?,?)",
                                  (nome, ordem)).lastrowid
            for pos, v in enumerate(videos, 1):
                if not con.execute("SELECT 1 FROM itens WHERE curso_id=? AND video_id=?",
                                   (cid, v["id"])).fetchone():
                    tipo, numero = classificar(v["titulo"])
                    con.execute("""INSERT INTO itens(curso_id,pos,video_id,titulo,duracao_seg,tipo,numero)
                                   VALUES(?,?,?,?,?,?,?)""",
                                (cid, pos, v["id"], v["titulo"], v["duracao"], tipo, numero))
        for v in c.get("videos", []):
            con.execute("""UPDATE itens SET
                concluido_em=COALESCE(concluido_em, ?),
                assistido_seg=MAX(assistido_seg, ?),
                notas=CASE WHEN notas='' THEN ? ELSE notas END
                WHERE curso_id=? AND video_id=?""",
                        (v.get("concluido_em") or None, int(v.get("assistido_seg") or 0),
                         str(v.get("notas") or ""), cid, str(v.get("id"))))
        total += len(videos)
    con.commit()
    return total


@app.route("/cursos/exportar")
def cursos_exportar():
    con = db()
    cursos = []
    for c in con.execute("SELECT * FROM cursos ORDER BY ordem, id").fetchall():
        itens = con.execute("SELECT * FROM itens WHERE curso_id=? ORDER BY pos", (c["id"],))
        cursos.append({"nome": c["nome"], "playlist_url": c["playlist_url"], "videos": [
            {"id": i["video_id"], "titulo": i["titulo"], "duracao": i["duracao_seg"],
             "concluido_em": i["concluido_em"], "assistido_seg": i["assistido_seg"],
             "notas": i["notas"]} for i in itens]})
    corpo = json.dumps({"cursos": cursos}, ensure_ascii=False, indent=1)
    return Response(corpo, mimetype="application/json", headers={
        "Content-Disposition": f"attachment; filename=estudos-{date.today().isoformat()}.json"})


@app.post("/cursos/importar-json")
def cursos_importar_json():
    arq = request.files.get("arquivo")
    try:
        n = restaurar(json.load(arq.stream))
    except Exception:  # arquivo ausente, JSON inválido ou formato inesperado
        db().rollback()
        flash("Não consegui ler esse arquivo. Use um JSON exportado por este site.")
        return redirect(url_for("cursos"))
    flash(f"{n} vídeos lidos do arquivo." if n else "O arquivo não tinha vídeos.")
    return redirect(url_for("cursos"))


@app.post("/cursos/<int:cid>/atualizar")
def cursos_atualizar(cid):
    c = db().execute("SELECT * FROM cursos WHERE id=?", (cid,)).fetchone()
    if c and c["playlist_url"]:
        importar(c["playlist_url"], c["nome"])
    return redirect(url_for("cursos"))


@app.post("/cursos/<int:cid>/excluir")
def cursos_excluir(cid):
    db().execute("DELETE FROM cursos WHERE id=?", (cid,))
    db().commit()
    flash("Curso excluído.")
    return redirect(url_for("cursos"))


@app.post("/cursos/video")
def cursos_video():
    """Inclusão manual de um vídeo avulso (plano B se a importação falhar)."""
    con = db()
    vid = id_do_video(request.form.get("url", "").strip())
    titulo = request.form.get("titulo", "").strip()
    minutos = request.form.get("minutos", type=float) or 15
    if not vid or not titulo:
        flash("Informe o link do vídeo e um título.")
        return redirect(url_for("cursos"))
    cid = request.form.get("curso_id", type=int)
    if not cid:
        ordem = con.execute("SELECT COALESCE(MAX(ordem),0)+1 FROM cursos").fetchone()[0]
        cid = con.execute("INSERT INTO cursos(nome, ordem) VALUES(?,?)",
                          ("Vídeos avulsos", ordem)).lastrowid
    pos = con.execute("SELECT COALESCE(MAX(pos),0)+1 FROM itens WHERE curso_id=?",
                      (cid,)).fetchone()[0]
    tipo, numero = classificar(titulo)
    con.execute("""INSERT INTO itens(curso_id,pos,video_id,titulo,duracao_seg,tipo,numero)
                   VALUES(?,?,?,?,?,?,?)""",
                (cid, pos, vid, titulo, int(minutos * 60), tipo, numero))
    con.commit()
    flash("Vídeo adicionado.")
    return redirect(url_for("cursos"))


@app.route("/config", methods=["GET", "POST"])
def config():
    con = db()
    if request.method == "POST":
        try:
            horas = max(0.25, min(float(request.form["horas_dia"].replace(",", ".")), 16))
            fator = max(1.0, min(float(request.form["fator"].replace(",", ".")), 4))
        except (KeyError, ValueError):
            flash("Valores inválidos.")
            return redirect(url_for("config"))
        dias = ",".join(d for d in request.form.getlist("dias") if d in "0123456")
        for chave, valor in (("horas_dia", horas), ("fator", fator), ("dias", dias)):
            con.execute("INSERT OR REPLACE INTO config VALUES(?,?)", (chave, str(valor)))
        con.commit()
        flash("Configuração salva. O cronograma foi recalculado.")
        return redirect(url_for("plano"))
    return render_template("config.html", cfg=ler_config())


criar_banco()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
