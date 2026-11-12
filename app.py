"""Site de estudos pessoal: cronograma por carga diária, player do YouTube,
simulados, revisão espaçada, caderno e histórico. Rode com:  python app.py
"""
import base64
import hmac
import json
import math
import os
import random
import re
import sqlite3
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta

from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, send_from_directory, session, url_for)
from markupsafe import Markup, escape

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
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
MIN_AMOSTRAS_FATOR = 8  # aulas medidas antes de o fator automático valer
VERSAO_BACKUP = 2

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or "uso-local"
app.config.update(
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=EM_PRODUCAO,
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    # os arquivos de static/ saem com ?v=<data do arquivo>, então podem ficar em cache
    SEND_FILE_MAX_AGE_DEFAULT=30 * 24 * 3600)

with open(os.path.join(BASE, "questoes.json"), encoding="utf-8") as f:
    QUESTOES = json.load(f)
Q_POR_ID = {q["id"]: q for q in QUESTOES}
AULAS_COM_QUESTOES = sorted({q["aula"] for q in QUESTOES})


# ---------------------------------------------------------------- banco
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB, timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def fechar(_exc):
    con = g.pop("db", None)
    if con is not None:
        con.close()


# Colunas acrescentadas depois da primeira versão. Bancos antigos ganham as que faltam.
COLUNAS_NOVAS_ITENS = (
    ("posicao_seg", "INTEGER DEFAULT 0"),  # onde o vídeo parou
    ("codigo", "TEXT DEFAULT ''"),         # solução do exercício
    ("pulado", "INTEGER DEFAULT 0"),       # vídeo que não é aula
    ("duvida", "INTEGER DEFAULT 0"),       # marcado para rever
    ("aberto_em", "TEXT"),                 # quando a aula foi aberta (mede o tempo real)
    ("gasto_seg", "INTEGER"),              # tempo entre abrir e concluir
)
CONFIG_PADRAO = (
    ("horas_dia", "8"), ("fator", "1.5"), ("dias", "0,1,2,3,4,5"),
    ("fator_auto", "0"), ("quiz_na_hora", "1"), ("meta_data", ""),
    ("lembrete_hora", ""), ("lembrete_ultimo", ""),
    # trilha de recompensas: tamanho do nível e o que cada nível libera
    ("trilha_pontos", "60"), ("trilha_partidas", "1"), ("trilha_saida_cada", "10"),
    ("premio1_nome", "Partida de CS"), ("premio2_nome", "Saída no fim de semana"),
    ("nivel_visto", "0"),
)
# Pontos da trilha. Um ponto equivale a um minuto de aula concluída.
PTS_MINUTO = 1    # por minuto de vídeo concluído
PTS_ACERTO = 2    # por questão certa; vale o primeiro simulado de cada tipo no dia
PTS_REVISAO = 10  # por revisão espaçada feita


def criar_banco():
    con = sqlite3.connect(DB, timeout=15)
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
    CREATE TABLE IF NOT EXISTS conquistas(chave TEXT PRIMARY KEY, obtida_em TEXT);
    CREATE TABLE IF NOT EXISTS push_inscricoes(
        endpoint TEXT PRIMARY KEY, dados TEXT NOT NULL, criada_em TEXT);
    CREATE TABLE IF NOT EXISTS lazer(
        id INTEGER PRIMARY KEY, quando TEXT, tipo TEXT, qtd INTEGER DEFAULT 1);
    """)
    existentes = {r[1] for r in con.execute("PRAGMA table_info(itens)")}
    for nome, tipo in COLUNAS_NOVAS_ITENS:
        if nome not in existentes:
            con.execute(f"ALTER TABLE itens ADD COLUMN {nome} {tipo}")
    for chave, valor in CONFIG_PADRAO:
        con.execute("INSERT OR IGNORE INTO config VALUES(?,?)", (chave, valor))
    con.commit()
    con.close()


def valor_config(chave, padrao=""):
    r = db().execute("SELECT valor FROM config WHERE chave=?", (chave,)).fetchone()
    return r["valor"] if r and r["valor"] is not None else padrao


def gravar_config(chave, valor):
    db().execute("INSERT OR REPLACE INTO config VALUES(?,?)", (chave, str(valor)))


def _numero(texto, padrao):
    try:
        return float(str(texto).replace(",", "."))
    except (TypeError, ValueError):
        return padrao


def _data(texto):
    try:
        return date.fromisoformat(texto) if texto else None
    except (TypeError, ValueError):
        return None


def fator_medido():
    """Ritmo real: tempo entre abrir e concluir, dividido pela duração do vídeo,
    nas últimas 30 aulas medidas. Devolve (fator, amostras) ou None."""
    linhas = db().execute(
        """SELECT duracao_seg, gasto_seg FROM itens
           WHERE gasto_seg IS NOT NULL AND duracao_seg >= 60 AND concluido_em IS NOT NULL
           ORDER BY concluido_em DESC, id DESC LIMIT 30""").fetchall()
    validas = [(r["duracao_seg"], r["gasto_seg"]) for r in linhas
               if r["gasto_seg"] >= 0.5 * r["duracao_seg"]]  # menos que isso: só marcou como feito
    if not validas:
        return None
    duracao = sum(d for d, _ in validas)
    # pausa longa com a página aberta não deve inflar a conta: limita cada aula
    gasto = sum(min(gs, max(3 * d, d + 45 * 60)) for d, gs in validas)
    return round(max(1.0, min(gasto / duracao, 4.0)), 1), len(validas)


def ler_config():
    c = {r["chave"]: r["valor"] for r in db().execute("SELECT * FROM config")}
    dias = {int(x) for x in (c.get("dias") or "").split(",") if x.strip() in list("0123456")}
    cfg = {
        "horas_dia": max(0.25, min(_numero(c.get("horas_dia"), 8.0), 16.0)),
        "fator_manual": max(1.0, min(_numero(c.get("fator"), 1.5), 4.0)),
        "fator_auto": c.get("fator_auto") == "1",
        "dias": dias or set(range(7)),
        "quiz_na_hora": c.get("quiz_na_hora", "1") != "0",
        "meta_data": _data(c.get("meta_data")),
        "lembrete_hora": c.get("lembrete_hora") or "",
    }
    cfg["fator_medido"] = fator_medido()
    usa_medido = (cfg["fator_auto"] and cfg["fator_medido"]
                  and cfg["fator_medido"][1] >= MIN_AMOSTRAS_FATOR)
    cfg["fator"] = cfg["fator_medido"][0] if usa_medido else cfg["fator_manual"]
    return cfg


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


def montar_plano(cfg=None):
    """Distribui o que falta a partir de hoje, respeitando a carga diária.
    Como é recalculado a cada acesso, dia perdido é replanejado sozinho.
    Vídeos pulados ficam de fora."""
    cfg = cfg or ler_config()
    orc = int(cfg["horas_dia"] * 3600)
    con = db()
    hoje = date.today()
    pend = con.execute("""SELECT i.*, c.nome AS curso FROM itens i
                          JOIN cursos c ON c.id=i.curso_id
                          WHERE i.concluido_em IS NULL AND i.pulado=0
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


def horas_para_meta(cfg, meta):
    """Menor carga diária (em passos de 15 min) que termina até a data da meta."""
    hoje = date.today()
    if not meta or meta < hoje:
        return None
    dias_uteis = sum(1 for k in range((meta - hoje).days + 1)
                     if (hoje + timedelta(days=k)).weekday() in cfg["dias"])
    if not dias_uteis:
        return None
    con = db()
    pend = con.execute("SELECT duracao_seg FROM itens WHERE concluido_em IS NULL AND pulado=0").fetchall()
    if not pend:
        return 0.0
    feitos = con.execute("SELECT duracao_seg FROM itens WHERE concluido_em=?",
                         (hoje.isoformat(),)).fetchall()
    total = sum(custo(i, cfg["fator"]) for i in pend) + sum(custo(i, cfg["fator"]) for i in feitos)
    horas = max(0.25, math.ceil(total / dias_uteis / 900) / 4)
    # os vídeos não se dividem entre dias: sobe de 15 em 15 min até caber de verdade
    while horas <= 16:
        plano, _ = montar_plano(dict(cfg, horas_dia=horas))
        if not plano or plano[-1]["dia"] <= meta:
            return horas
        horas += 0.25
    return None


def situacao_meta(cfg, plano):
    """Compara a previsão de término com a data que a pessoa escolheu."""
    meta = cfg["meta_data"]
    if not meta:
        return None
    fim = plano[-1]["dia"] if plano else date.today()
    diferenca = (fim - meta).days
    return {"data": meta, "fim": fim, "dias": abs(diferenca),
            "estado": "atrasado" if diferenca > 0 else "adiantado" if diferenca < 0 else "no-prazo",
            "horas": horas_para_meta(cfg, meta) if diferenca > 0 else None}


def sequencias(dias_estudo):
    """(sequência atual, maior sequência). Dia de folga não quebra a sequência;
    hoje também não, enquanto o dia não acabou."""
    feitos = {date.fromisoformat(r[0]) for r in db().execute(
        "SELECT DISTINCT concluido_em FROM itens WHERE concluido_em IS NOT NULL")}
    if not feitos:
        return 0, 0
    hoje, primeiro = date.today(), min(feitos)
    atual, d = 0, hoje
    while d >= primeiro:
        if d in feitos:
            atual += 1
        elif d != hoje and d.weekday() in dias_estudo:
            break
        d -= timedelta(days=1)
    maior = corrente = 0
    d = primeiro
    while d <= hoje:
        if d in feitos:
            corrente += 1
            maior = max(maior, corrente)
        elif d != hoje and d.weekday() in dias_estudo:
            corrente = 0
        d += timedelta(days=1)
    return atual, max(maior, atual)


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


def ordem_dos_itens():
    """Ids na ordem do curso, sem os pulados."""
    return [r["id"] for r in db().execute(
        """SELECT i.id FROM itens i JOIN cursos c ON c.id=i.curso_id
           WHERE i.pulado=0 ORDER BY c.ordem, c.id, i.pos""")]


def proxima_pendente(item_id):
    """Próximo vídeo por fazer depois deste; se não houver, o primeiro pendente."""
    linhas = db().execute(
        """SELECT i.id, i.concluido_em FROM itens i JOIN cursos c ON c.id=i.curso_id
           WHERE i.pulado=0 OR i.id=? ORDER BY c.ordem, c.id, i.pos""", (item_id,)).fetchall()
    ids = [r["id"] for r in linhas]
    pend = [r["id"] for r in linhas if not r["concluido_em"] and r["id"] != item_id]
    if not pend:
        return None
    k = ids.index(item_id) if item_id in ids else -1
    depois = [i for i in pend if ids.index(i) > k]
    return depois[0] if depois else pend[0]


# ---------------------------------------------------------------- conquistas
def estatisticas():
    con = db()
    r = con.execute("""SELECT COUNT(*) total,
        COALESCE(SUM(concluido_em IS NOT NULL), 0) feitos,
        COALESCE(SUM(tipo='exercicio' AND concluido_em IS NOT NULL), 0) exercicios,
        COALESCE(SUM(TRIM(notas) <> ''), 0) com_notas
        FROM itens WHERE pulado=0""").fetchone()
    t = con.execute("""SELECT COUNT(*) n,
        COALESCE(SUM(acertos = total AND total >= 5), 0) gabaritos,
        COALESCE(SUM(acertos), 0) acertos, COALESCE(SUM(total), 0) questoes
        FROM tentativas""").fetchone()
    atual, maior = sequencias(ler_config()["dias"])
    cursos = con.execute("""SELECT c.id, c.nome,
        COALESCE(SUM(i.pulado=0), 0) total,
        COALESCE(SUM(i.pulado=0 AND i.concluido_em IS NOT NULL), 0) feitos
        FROM cursos c LEFT JOIN itens i ON i.curso_id=c.id
        GROUP BY c.id ORDER BY c.ordem, c.id""").fetchall()
    return {
        "total": r["total"], "feitos": r["feitos"], "exercicios": r["exercicios"],
        "com_notas": r["com_notas"], "tentativas": t["n"], "gabaritos": t["gabaritos"],
        "acertos": t["acertos"], "questoes": t["questoes"],
        "seq_atual": atual, "seq_maior": maior,
        "assistido": con.execute("SELECT COALESCE(SUM(seg),0) FROM estudo_dia").fetchone()[0],
        "revisoes_feitas": con.execute(
            "SELECT COUNT(*) FROM revisoes WHERE feita_em IS NOT NULL").fetchone()[0],
        "cursos": cursos,
    }


def lista_conquistas(s=None):
    """Todas as conquistas, com o progresso de cada uma e a data, quando obtida."""
    s = s or estatisticas()
    horas = s["assistido"] // 3600
    base = [
        ("primeira", "Primeiro passo", "Concluir o primeiro vídeo", "play", s["feitos"], 1),
        ("videos10", "Pegando o ritmo", "Concluir 10 vídeos", "check", s["feitos"], 10),
        ("videos50", "Cinquenta vídeos", "Concluir 50 vídeos", "check", s["feitos"], 50),
        ("videos100", "Cem vídeos", "Concluir 100 vídeos", "estrela", s["feitos"], 100),
        ("ex25", "Mão na massa", "Concluir 25 exercícios", "codigo", s["exercicios"], 25),
        ("ex50", "Cinquenta exercícios", "Concluir 50 exercícios", "codigo", s["exercicios"], 50),
        ("ex100", "Cem exercícios", "Concluir 100 exercícios", "codigo", s["exercicios"], 100),
        ("seq3", "Três dias seguidos", "Estudar em 3 dias de estudo seguidos", "chama", s["seq_maior"], 3),
        ("seq7", "Semana firme", "Estudar em 7 dias de estudo seguidos", "chama", s["seq_maior"], 7),
        ("seq30", "Mês de constância", "Estudar em 30 dias de estudo seguidos", "chama", s["seq_maior"], 30),
        ("horas10", "Dez horas de aula", "Assistir a 10 horas de vídeo", "relogio", horas, 10),
        ("horas30", "Trinta horas de aula", "Assistir a 30 horas de vídeo", "relogio", horas, 30),
        ("gabarito", "Gabaritou", "Acertar tudo em um simulado de 5 questões ou mais", "alvo", s["gabaritos"], 1),
        ("sim10", "Dez simulados", "Fazer 10 simulados", "simulado", s["tentativas"], 10),
        ("revisoes5", "Revisão em dia", "Fazer 5 revisões espaçadas", "atualizar", s["revisoes_feitas"], 5),
        ("notas10", "Caderno cheio", "Ter anotações em 10 aulas", "lapis", s["com_notas"], 10),
    ]
    for c in s["cursos"]:
        if c["total"]:
            base.append((f"curso{c['id']}", "Curso concluído", c["nome"], "trofeu",
                         c["feitos"], c["total"]))
    obtidas = {r["chave"]: r["obtida_em"] for r in db().execute("SELECT * FROM conquistas")}
    return [{"chave": ch, "nome": nome, "descricao": desc, "icone": icone,
             "valor": min(valor, alvo), "alvo": alvo, "feita": valor >= alvo,
             "obtida_em": obtidas.get(ch)}
            for ch, nome, desc, icone, valor, alvo in base]


def conferir_conquistas(avisar=True):
    """Registra as conquistas recém-alcançadas e, se pedido, avisa na tela."""
    novas = [c for c in lista_conquistas() if c["feita"] and not c["obtida_em"]]
    if not novas:
        return []
    con = db()
    for c in novas:
        con.execute("INSERT OR IGNORE INTO conquistas VALUES(?,?)",
                    (c["chave"], date.today().isoformat()))
    con.commit()
    if avisar:
        if len(novas) > 2:
            flash(f"{len(novas)} conquistas novas. Veja no Histórico.", "conquista")
        else:
            for c in novas:
                detalhe = c["descricao"] if c["chave"].startswith("curso") else c["nome"]
                flash(f"Conquista: {detalhe}", "conquista")
    return novas


# ---------------------------------------------------------------- trilha de recompensas
# Estudar dá pontos; a cada tantos pontos um nível é concluído e libera lazer
# (por padrão, partidas de CS e saídas no fim de semana). Tudo é calculado a
# partir do progresso; só o lazer já usado fica gravado (tabela lazer).
ZONAS_DA_TRILHA = ["Vale da Largada", "Colina do Ritmo", "Ponte da Constância", "Bosque do Foco",
                   "Serra da Prática", "Pico da Maestria", "Céu Aberto"]
ENFEITES_DA_TRILHA = ["livros", "mira", "planta", "caneca", "fone", "nuvem", "notebook", "lapis", "baloes", "estrela"]


def regras_trilha():
    def inteiro(chave, padrao, minimo, maximo):
        return int(max(minimo, min(_numero(valor_config(chave), padrao), maximo)))
    return {
        "pontos": inteiro("trilha_pontos", 60, 10, 600),        # pontos para concluir um nível
        "partidas": inteiro("trilha_partidas", 1, 0, 10),       # prêmio 1 ganho a cada nível
        "saida_cada": inteiro("trilha_saida_cada", 10, 0, 100),  # prêmio 2 a cada N níveis (0 desliga)
        "premio1": valor_config("premio1_nome") or "Partida de CS",
        "premio2": valor_config("premio2_nome") or "Saída no fim de semana",
    }


def _pontos_do_video(segundos):
    return max(1, round((segundos or 900) / 60)) * PTS_MINUTO


def eventos_de_pontos():
    """Tudo o que vale ponto, em ordem de data: [(dia, pontos, origem)]."""
    con = db()
    eventos = []
    for r in con.execute("""SELECT concluido_em, duracao_seg FROM itens
                            WHERE concluido_em IS NOT NULL AND pulado=0"""):
        eventos.append((r["concluido_em"], _pontos_do_video(r["duracao_seg"]), "video"))
    # só o primeiro simulado de cada tipo no dia conta, para repetir não virar atalho
    for r in con.execute("""SELECT feita_em, acertos FROM tentativas t
            WHERE id=(SELECT MIN(id) FROM tentativas WHERE feita_em=t.feita_em AND escopo=t.escopo)"""):
        if r["acertos"]:
            eventos.append((r["feita_em"], r["acertos"] * PTS_ACERTO, "simulado"))
    for r in con.execute("SELECT feita_em FROM revisoes WHERE feita_em IS NOT NULL"):
        eventos.append((r["feita_em"], PTS_REVISAO, "revisao"))
    eventos.sort(key=lambda e: e[0] or "")
    return eventos


def situacao_trilha():
    """Pontos, nível, prêmios ganhos e saldo de lazer."""
    regras = regras_trilha()
    tamanho = regras["pontos"]
    eventos = eventos_de_pontos()
    por_origem = {"video": 0, "simulado": 0, "revisao": 0}
    datas, soma, alvo = [], 0, tamanho  # datas[k-1] = dia em que o nível k foi concluído
    for dia, pontos, origem in eventos:
        por_origem[origem] += pontos
        soma += pontos
        while soma >= alvo:
            datas.append(dia)
            alvo += tamanho
    feitos = soma // tamanho
    cada = regras["saida_cada"]
    ganhos = {"partida": feitos * regras["partidas"], "saida": feitos // cada if cada else 0}
    con = db()
    usados = {r["tipo"]: r["n"] for r in con.execute(
        "SELECT tipo, COALESCE(SUM(qtd), 0) n FROM lazer GROUP BY tipo")}
    pendentes = sum(_pontos_do_video(r[0]) for r in con.execute(
        "SELECT duracao_seg FROM itens WHERE concluido_em IS NULL AND pulado=0"))
    proxima_saida = (feitos // cada + 1) * cada if cada else None
    return {
        "regras": regras, "pontos": soma, "feitos": feitos, "nivel": feitos + 1,
        "no_nivel": soma % tamanho, "falta": tamanho - soma % tamanho,
        "pct": round(100 * (soma % tamanho) / tamanho),
        "datas": datas, "por_origem": por_origem,
        "ganhos": ganhos, "usados": {t: usados.get(t, 0) for t in ganhos},
        "saldo": {t: max(0, ganhos[t] - usados.get(t, 0)) for t in ganhos},
        "proxima_saida": proxima_saida,
        "niveis_ate_saida": proxima_saida - feitos if proxima_saida else None,
        # até onde dá para chegar só com os vídeos que faltam
        "potencial": (soma + pendentes) // tamanho,
    }


def _curva(pontos, ate=None):
    """Caminho SVG suave passando por todos os pontos (Catmull-Rom em Bézier).
    'ate' corta o desenho depois desse número de trechos."""
    partes = [f"M{pontos[0][0]:.1f} {pontos[0][1]:.1f}"]
    for i in range(len(pontos) - 1):
        p0, p1 = pontos[max(i - 1, 0)], pontos[i]
        p2, p3 = pontos[i + 1], pontos[min(i + 2, len(pontos) - 1)]
        partes.append("C{:.1f} {:.1f} {:.1f} {:.1f} {:.1f} {:.1f}".format(
            p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6,
            p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6, p2[0], p2[1]))
    return " ".join(partes if ate is None else partes[:ate + 1])


def mapa_da_trilha(sit):
    """Posições do desenho da trilha: um caminho sinuoso que sobe, com um nó por nível."""
    regras = sit["regras"]
    largura, passo, base, topo = 400, 86, 150, 130
    total = max(sit["feitos"] + 12, sit["potencial"] + 1, 15)
    total = min(total + (-total) % 5, sit["feitos"] + 60)  # termina em múltiplo de 5
    altura = base + topo + (total - 1) * passo
    cada = regras["saida_cada"]
    nos = []
    for k in range(1, total + 1):
        x = largura / 2 + 118 * math.sin((k - 1) * 0.8 + 0.6) + 12 * math.sin(k * 2.3)
        y = altura - base - (k - 1) * passo
        saida = bool(cada) and k % cada == 0
        estado = "feito" if k <= sit["feitos"] else "atual" if k == sit["nivel"] else "futuro"
        premios = []
        if regras["partidas"]:
            premios.append(f"{regras['partidas']}× {regras['premio1']}")
        if saida:
            premios.append(f"1× {regras['premio2']}")
        nos.append({"k": k, "x": round(x, 1), "y": round(y, 1), "estado": estado, "saida": saida,
                    "raio": 28 if saida else 23, "premio": " e ".join(premios),
                    "data": sit["datas"][k - 1] if k <= len(sit["datas"]) else None,
                    "faltam": max(0, k * regras["pontos"] - sit["pontos"])})
    pontos = [(largura / 2, altura - 58)] + [(n["x"], n["y"]) for n in nos] + [(largura / 2, 62)]

    def folga(px, py):
        """Distância do ponto até a estrada (trechos retos entre níveis vizinhos)."""
        menor = 1e9
        for (ax, ay), (bx, by) in zip(pontos, pontos[1:]):
            if min(ay, by) - 150 > py or max(ay, by) + 150 < py:
                continue
            dx, dy = bx - ax, by - ay
            u = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1)))
            menor = min(menor, math.hypot(px - ax - u * dx, py - ay - u * dy))
        return menor

    zonas = []
    for i, inicio in enumerate(range(1, total + 1, 10)):
        fim = min(inicio + 9, total)
        y_topo = 0 if fim == total else nos[fim - 1]["y"] - passo / 2
        y_base = altura if inicio == 1 else nos[inicio - 1]["y"] + passo / 2
        # o nome da zona fica do lado oposto ao ponto em que a estrada cruza a divisa
        cruza = (nos[inicio - 1]["x"] + (nos[inicio - 2]["x"] if inicio > 1 else largura / 2)) / 2
        zonas.append({"nome": ZONAS_DA_TRILHA[i % len(ZONAS_DA_TRILHA)], "indice": i % 3,
                      "y": round(y_topo, 1), "h": round(y_base - y_topo, 1),
                      "rotulo_y": round(y_base - 14, 1), "a_direita": cruza < largura / 2,
                      "de": inicio, "ate": fim})
    def sobre_rotulo(px, py):
        """O nome de cada zona ocupa um canto da divisa; nada deve ser desenhado em cima."""
        return any(abs(py - z["rotulo_y"]) < 52 and (px > largura / 2) == z["a_direita"] for z in zonas)

    # Enfeites: um desenho por nível, do lado em que sobra espaço, e marcas pequenas pelo chão.
    # O sorteio tem semente fixa: o mapa fica sempre igual, não muda a cada visita.
    sorteio = random.Random(2026)
    enfeites, marcas = [], []
    for n in nos:
        perto_do_mascote = abs(n["k"] - sit["nivel"]) <= 1
        lados = sorted((-1, 1), key=lambda s: -folga(largura / 2 + s * 135, n["y"] - 4))
        cx = largura / 2 + lados[0] * sorteio.uniform(118, 152)
        cy = n["y"] - 4 + sorteio.uniform(-10, 10)
        tipo = ENFEITES_DA_TRILHA[n["k"] % len(ENFEITES_DA_TRILHA)]
        if not perto_do_mascote and folga(cx, cy) >= 74 and not sobre_rotulo(cx, cy):
            tam = sorteio.choice((46, 52, 58))
            enfeites.append({"x": round(cx - tam / 2, 1), "y": round(cy - tam / 2, 1), "tam": tam, "tipo": tipo, "cx": cx, "cy": cy})
        for _ in range(2):
            mx, my = sorteio.uniform(16, largura - 16), n["y"] + sorteio.uniform(-passo / 2, passo / 2)
            livre = all(math.hypot(mx - e["cx"], my - e["cy"]) > 48 for e in enfeites[-3:])
            if folga(mx, my) >= 40 and livre and not perto_do_mascote and not sobre_rotulo(mx, my):
                marcas.append({"x": round(mx, 1), "y": round(my, 1), "tipo": sorteio.choice(("tufo", "tufo", "ponto", "mais"))})
    atual = nos[min(sit["nivel"], total) - 1]
    return {"largura": largura, "altura": altura, "nos": nos, "zonas": zonas, "enfeites": enfeites,
            "marcas": marcas, "caminho": _curva(pontos), "caminho_feito": _curva(pontos, min(sit["nivel"], total)),
            "atual": atual, "lado": 1 if atual["x"] <= largura / 2 else -1}


def conferir_nivel():
    """Avisa quando um nível da trilha acabou de ser concluído."""
    sit = situacao_trilha()
    regras, feitos = sit["regras"], sit["feitos"]
    visto = int(_numero(valor_config("nivel_visto"), 0))
    if feitos == visto:
        return
    gravar_config("nivel_visto", feitos)
    db().commit()
    if feitos < visto:  # uma conclusão foi desfeita
        return
    premios = []
    if regras["partidas"]:
        premios.append(f"{(feitos - visto) * regras['partidas']}× {regras['premio1']}")
    cada = regras["saida_cada"]
    if cada and feitos // cada > visto // cada:
        premios.append(f"{feitos // cada - visto // cada}× {regras['premio2']}")
    flash(f"Nível {feitos} concluído na trilha!" + (f" Liberado: {' e '.join(premios)}." if premios else ""),
          "nivel")


# ---------------------------------------------------------------- filtros
@app.template_filter("tempo")
def fmt_tempo(seg):
    seg = int(seg or 0)
    h, m = divmod(seg // 60, 60)
    return f"{h}h{m:02d}" if h else f"{m} min"


@app.template_filter("relogio")
def fmt_relogio(seg):
    seg = int(seg or 0)
    h, resto = divmod(seg, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@app.template_filter("dia")
def fmt_dia(d):
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return f"{DIAS_NOME[d.weekday()]} {d.strftime('%d/%m')}"


@app.template_filter("num")
def fmt_num(v):
    """8.0 vira 8; 1.5 vira 1,5."""
    v = float(v)
    return str(int(v)) if v == int(v) else f"{v:.2f}".rstrip("0").replace(".", ",")


_MOMENTO = re.compile(r"\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]")


def _segundos(m):
    a, b, c = m.group(1), m.group(2), m.group(3)
    return int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)


@app.template_filter("momentos")
def fmt_momentos(texto, item_id):
    """Transforma [12:34] em link que abre a aula naquele ponto do vídeo."""
    def troca(m):
        url = url_for("aula", item_id=item_id, t=_segundos(m))
        return f'<a class="momento" href="{url}">{m.group(0)[1:-1]}</a>'
    return Markup(_MOMENTO.sub(troca, str(escape(texto or ""))))


def sem_acento(texto):
    return "".join(ch for ch in unicodedata.normalize("NFD", texto or "")
                   if unicodedata.category(ch) != "Mn").lower()


app.jinja_env.filters["busca"] = sem_acento


def estatico(nome):
    """Endereço de um arquivo de static/ com a data dele, para o navegador
    buscar de novo sempre que o arquivo mudar."""
    try:
        v = int(os.path.getmtime(os.path.join(app.static_folder, nome)))
    except OSError:
        v = 0
    return url_for("static", filename=nome, v=v)


def capa(video_id, tamanho="mq"):
    """Miniatura do YouTube: mq = 320x180; sd = 640x480 (com faixas, cortadas no CSS)."""
    return f"https://i.ytimg.com/vi/{video_id}/{tamanho}default.jpg"


# globais do Jinja (e não variáveis de contexto) para valerem também dentro das macros
app.jinja_env.globals.update(est=estatico, capa=capa)


@app.context_processor
def globais():
    dentro = not SENHA or session.get("ok")
    pendentes = 0
    if dentro and request.endpoint not in ("static", "login", None):
        pendentes = db().execute(
            """SELECT COUNT(DISTINCT aula) FROM revisoes
               WHERE feita_em IS NULL AND devida_em<=?""",
            (date.today().isoformat(),)).fetchone()[0]
    return {"hoje": date.today(), "DIAS_NOME": DIAS_NOME, "MESES": MESES,
            "logado": bool(SENHA) and session.get("ok"), "dentro": dentro,
            "revisoes_pendentes": pendentes}


# ---------------------------------------------------------------- login
# Só existe quando a variável SENHA está definida (servidor). Local, fica aberto.
FALHAS_LOGIN = []  # horários das últimas senhas erradas
LIVRES = ("login", "static", "manifesto", "servico")  # abrem sem senha


@app.before_request
def exigir_login():
    iniciar_lembretes()
    if not SENHA or request.endpoint in LIVRES or session.get("ok"):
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
            flash("Muitas tentativas. Aguarde alguns minutos.", "erro")
        elif hmac.compare_digest(request.form.get("senha", "").encode(), SENHA.encode()):
            session.clear()
            session["ok"] = True
            session.permanent = True
            return redirect(url_for("inicio"))
        else:
            FALHAS_LOGIN.append(agora)
            time.sleep(1)
            flash("Senha incorreta.", "erro")
    return render_template("login.html")


@app.post("/sair")
def sair():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- páginas
def cursos_com_totais():
    return db().execute("""SELECT c.*,
        COALESCE(SUM(i.pulado=0), 0) total,
        COALESCE(SUM(i.pulado=0 AND i.concluido_em IS NOT NULL), 0) feitos,
        COALESCE(SUM(CASE WHEN i.pulado=0 THEN i.duracao_seg ELSE 0 END), 0) dur,
        COALESCE(SUM(CASE WHEN i.pulado=0 AND i.concluido_em IS NOT NULL
                          THEN i.duracao_seg ELSE 0 END), 0) dur_feita
        FROM cursos c LEFT JOIN itens i ON i.curso_id=c.id
        GROUP BY c.id ORDER BY c.ordem, c.id""").fetchall()


def itens_feitos_hoje():
    return db().execute("""SELECT i.*, c.nome AS curso FROM itens i
        JOIN cursos c ON c.id=i.curso_id WHERE i.concluido_em=?
        ORDER BY c.ordem, c.id, i.pos""", (date.today().isoformat(),)).fetchall()


def revisoes_de_hoje():
    return db().execute("""SELECT aula, MIN(devida_em) devida_em FROM revisoes
        WHERE feita_em IS NULL AND devida_em<=? GROUP BY aula ORDER BY devida_em""",
                        (date.today().isoformat(),)).fetchall()


@app.route("/")
def inicio():
    con = db()
    cursos = cursos_com_totais()
    if not cursos:
        return render_template("vazio.html")
    plano, cfg = montar_plano()
    hoje = date.today()
    do_dia = plano[0] if plano and plano[0]["dia"] == hoje else None
    feitos_hoje = itens_feitos_hoje()
    gasto_hoje = sum(custo(i, cfg["fator"]) for i in feitos_hoje)
    falta_hoje = do_dia["seg"] if do_dia else 0
    total = sum(c["total"] for c in cursos)
    feitos = sum(c["feitos"] for c in cursos)
    estudo = con.execute("SELECT seg FROM estudo_dia WHERE dia=?",
                         (hoje.isoformat(),)).fetchone()
    duvidas = con.execute("""SELECT i.*, c.nome AS curso FROM itens i
        JOIN cursos c ON c.id=i.curso_id WHERE i.duvida=1
        ORDER BY c.ordem, c.id, i.pos""").fetchall()
    return render_template(
        "inicio.html", cursos=cursos, do_dia=do_dia, feitos_hoje=feitos_hoje,
        revisoes=revisoes_de_hoje(), total=total, feitos=feitos, cfg=cfg,
        proximo=plano[0]["itens"][0] if plano else None,
        gasto_hoje=gasto_hoje, falta_hoje=falta_hoje,
        hoje_e_dia_de_estudo=hoje.weekday() in cfg["dias"],
        previsao=plano[-1]["dia"] if plano else None, dias_restantes=len(plano),
        sequencia=sequencias(cfg["dias"])[0],
        assistido_hoje=estudo["seg"] if estudo else 0,
        erros=len(questoes_erradas()), duvidas=duvidas,
        meta=situacao_meta(cfg, plano), trilha=situacao_trilha())


@app.route("/plano")
def plano():
    dias, cfg = montar_plano()
    return render_template("plano.html", dias=dias, cfg=cfg, orcamento=int(cfg["horas_dia"] * 3600),
                           meta=situacao_meta(cfg, dias))


@app.route("/aula/<int:item_id>")
def aula(item_id):
    con = db()
    it = con.execute("""SELECT i.*, c.nome AS curso, c.id AS cid
        FROM itens i JOIN cursos c ON c.id=i.curso_id WHERE i.id=?""",
                     (item_id,)).fetchone()
    if not it:
        abort(404)
    hoje = date.today()
    # marca a hora em que a aula foi aberta hoje, para medir o tempo real de estudo
    if not it["concluido_em"] and not (it["aberto_em"] or "").startswith(hoje.isoformat()):
        con.execute("UPDATE itens SET aberto_em=? WHERE id=?",
                    (datetime.now().isoformat(timespec="seconds"), item_id))
        con.commit()
    ordem = ordem_dos_itens()
    if item_id not in ordem:  # vídeo pulado: entra na ordem só para ter anterior e próxima
        todos = [r["id"] for r in con.execute(
            """SELECT i.id FROM itens i JOIN cursos c ON c.id=i.curso_id
               ORDER BY c.ordem, c.id, i.pos""")]
        k = todos.index(item_id)
        ordem = [i for i in todos[:k] if i in ordem] + [item_id] + [i for i in todos[k + 1:] if i in ordem]
    k = ordem.index(item_id)
    plano_, cfg = montar_plano()
    do_dia = plano_[0]["itens"] if plano_ and plano_[0]["dia"] == hoje else []
    fila = [{"it": i, "feito": True} for i in itens_feitos_hoje()]
    fila += [{"it": i, "feito": False} for i in do_dia]
    ids_fila = [f["it"]["id"] for f in fila]
    no_curso = con.execute(
        """SELECT COUNT(*) n, COALESCE(SUM(pos <= ?), 0) k FROM itens
           WHERE curso_id=? AND pulado=0""", (it["pos"], it["cid"])).fetchone()
    inicio_seg = request.args.get("t", type=int)
    if inicio_seg is None:
        inicio_seg = it["posicao_seg"] or 0
        # perto do fim não vale a pena retomar: começa do início
        if it["duracao_seg"] and inicio_seg > it["duracao_seg"] - 15:
            inicio_seg = 0
    return render_template(
        "aula.html", it=it, cfg=cfg,
        tem_quiz=it["tipo"] == "aula" and it["numero"] in AULAS_COM_QUESTOES,
        anterior=ordem[k - 1] if k > 0 else None,
        proxima=ordem[k + 1] if k + 1 < len(ordem) else None,
        proxima_pend=proxima_pendente(item_id),
        fila=fila, pos_fila=ids_fila.index(item_id) + 1 if item_id in ids_fila else None,
        pos_curso=no_curso["k"], total_curso=no_curso["n"],
        inicio_seg=max(0, inicio_seg))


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
        con.commit()
        conferir_nivel()  # se o nível caiu, a trilha volta sem alarde
        flash("Conclusão desfeita.", "info")
        return redirect(url_for("aula", item_id=item_id))

    plano_antes, _ = montar_plano()
    tinha_fila_hoje = bool(plano_antes) and plano_antes[0]["dia"] == hoje
    gasto = None
    try:
        aberto = datetime.fromisoformat(it["aberto_em"]) if it["aberto_em"] else None
    except ValueError:
        aberto = None
    if aberto and aberto.date() == hoje:
        gasto = max(0, min(int((datetime.now() - aberto).total_seconds()), 6 * 3600))
    con.execute("""UPDATE itens SET concluido_em=?, pulado=0,
                   gasto_seg=COALESCE(?, gasto_seg) WHERE id=?""",
                (hoje.isoformat(), gasto, item_id))
    if it["tipo"] == "aula" and it["numero"] in AULAS_COM_QUESTOES:
        con.execute("DELETE FROM revisoes WHERE aula=? AND feita_em IS NULL",
                    (it["numero"],))
        for n in INTERVALOS_REVISAO:
            con.execute("INSERT INTO revisoes(aula, devida_em) VALUES(?,?)",
                        (it["numero"], (hoje + timedelta(days=n)).isoformat()))
    con.commit()

    plano_depois, _ = montar_plano()
    feitos = con.execute("SELECT COUNT(*) FROM itens WHERE concluido_em=?",
                         (hoje.isoformat(),)).fetchone()[0]
    if not plano_depois:
        flash("Você concluiu todos os vídeos. Parabéns!", "festa-total")
    elif tinha_fila_hoje and plano_depois[0]["dia"] != hoje:
        flash("Carga de hoje cumprida!", "festa-dia")
    else:
        flash(f"Concluído. {feitos} hoje.", "festa")
    conferir_conquistas()
    conferir_nivel()
    if request.form.get("voltar") == "proxima":
        destino = proxima_pendente(item_id)
        if destino:
            return redirect(url_for("aula", item_id=destino))
    return redirect(url_for("aula", item_id=item_id))


@app.post("/aula/<int:item_id>/pular")
def pular(item_id):
    """Tira do cronograma um vídeo que não é aula, sem contar como concluído."""
    con = db()
    it = con.execute("SELECT * FROM itens WHERE id=?", (item_id,)).fetchone()
    if not it:
        abort(404)
    if it["pulado"]:
        con.execute("UPDATE itens SET pulado=0 WHERE id=?", (item_id,))
        con.commit()
        flash("O vídeo voltou para o cronograma.", "info")
        return redirect(url_for("aula", item_id=item_id))
    if it["concluido_em"]:
        flash("Esse vídeo já está concluído; não precisa pular.", "info")
        return redirect(url_for("aula", item_id=item_id))
    con.execute("UPDATE itens SET pulado=1 WHERE id=?", (item_id,))
    con.commit()
    flash("Vídeo pulado: saiu do cronograma e não conta no progresso.", "info")
    destino = proxima_pendente(item_id)
    return redirect(url_for("aula", item_id=destino or item_id))


@app.post("/aula/<int:item_id>/notas")
def salvar_notas(item_id):
    """Salvamento pelo formulário (funciona mesmo sem JavaScript)."""
    con = db()
    con.execute("UPDATE itens SET notas=? WHERE id=?",
                (request.form.get("notas", ""), item_id))
    if "codigo" in request.form:
        con.execute("UPDATE itens SET codigo=? WHERE id=?", (request.form["codigo"], item_id))
    con.commit()
    flash("Anotações salvas.", "ok")
    return redirect(url_for("aula", item_id=item_id))


@app.post("/api/aula/<int:item_id>")
def api_aula(item_id):
    """Salvamento automático de anotações, código e marca de dúvida."""
    dados = request.get_json(silent=True) or {}
    con = db()
    if not con.execute("SELECT 1 FROM itens WHERE id=?", (item_id,)).fetchone():
        return jsonify(ok=False), 404
    if isinstance(dados.get("notas"), str):
        con.execute("UPDATE itens SET notas=? WHERE id=?", (dados["notas"][:100000], item_id))
    if isinstance(dados.get("codigo"), str):
        con.execute("UPDATE itens SET codigo=? WHERE id=?", (dados["codigo"][:100000], item_id))
    if "duvida" in dados:
        con.execute("UPDATE itens SET duvida=? WHERE id=?", (1 if dados["duvida"] else 0, item_id))
    con.commit()
    return jsonify(ok=True)


@app.post("/api/assistido")
def api_assistido():
    dados = request.get_json(silent=True) or {}
    try:
        item_id = int(dados.get("item_id"))
        seg = max(0, min(int(dados.get("seg", 0)), 120))
        pos = dados.get("pos")
        pos = max(0, int(pos)) if pos is not None else None
    except (TypeError, ValueError):
        return jsonify(ok=False), 400
    con = db()
    con.execute("""UPDATE itens SET assistido_seg=assistido_seg+?,
                   posicao_seg=COALESCE(?, posicao_seg) WHERE id=?""", (seg, pos, item_id))
    if seg:
        con.execute("""INSERT INTO estudo_dia(dia, seg) VALUES(?,?)
                       ON CONFLICT(dia) DO UPDATE SET seg=seg+excluded.seg""",
                    (date.today().isoformat(), seg))
    con.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- simulados
def escolher_questoes(modo, aula_n=None, tentativa_id=None):
    if modo == "aula":
        return [q for q in QUESTOES if q["aula"] == aula_n], f"Aula {aula_n}"
    if modo == "erros":
        qs = questoes_erradas()
        random.shuffle(qs)
        return qs[:15], "Caderno de erros"
    if modo == "refazer":
        linhas = db().execute(
            "SELECT questao_id FROM respostas WHERE tentativa_id=? AND correta=0 ORDER BY id",
            (tentativa_id,)).fetchall()
        return [Q_POR_ID[r["questao_id"]] for r in linhas if r["questao_id"] in Q_POR_ID], "Refazendo as erradas"
    feitas = aulas_concluidas()
    qs = [q for q in QUESTOES if q["aula"] in feitas]
    random.shuffle(qs)
    return qs[:10], "Simulado geral"


def desempenho_por_aula():
    """{aula: [acertos, respostas]} somando todas as tentativas."""
    desempenho = {}
    for r in db().execute("""SELECT questao_id, SUM(correta) ok, COUNT(*) n
                             FROM respostas GROUP BY questao_id"""):
        q = Q_POR_ID.get(r["questao_id"])
        if q:
            a = desempenho.setdefault(q["aula"], [0, 0])
            a[0] += r["ok"] or 0
            a[1] += r["n"]
    return desempenho


def item_da_aula(numero):
    """Id do vídeo da aula teórica com esse número (para o link 'rever a aula')."""
    r = db().execute("""SELECT i.id FROM itens i JOIN cursos c ON c.id=i.curso_id
        WHERE i.tipo='aula' AND i.numero=? ORDER BY c.ordem, c.id, i.pos LIMIT 1""",
                     (numero,)).fetchone()
    return r["id"] if r else None


@app.route("/simulado")
def simulado():
    modo = request.args.get("modo")
    con = db()
    if not modo:
        feitas = aulas_concluidas()
        desempenho = desempenho_por_aula()
        por_aula = {}
        for q in QUESTOES:
            por_aula[q["aula"]] = por_aula.get(q["aula"], 0) + 1
        aulas = []
        for n in AULAS_COM_QUESTOES:
            ok, resp = desempenho.get(n, (0, 0))
            aulas.append({"n": n, "feita": n in feitas, "questoes": por_aula[n],
                          "pct": round(100 * ok / resp) if resp else None})
        tentativas = con.execute(
            "SELECT * FROM tentativas ORDER BY id DESC LIMIT 10").fetchall()
        return render_template(
            "simulado_menu.html", tentativas=tentativas, erros=len(questoes_erradas()),
            aulas=aulas, revisoes=revisoes_de_hoje(),
            disponiveis=sum(1 for q in QUESTOES if q["aula"] in feitas),
            total_questoes=len(QUESTOES))
    aula_n = request.args.get("n", type=int)
    qs, titulo = escolher_questoes(modo, aula_n, request.args.get("t", type=int))
    if not qs:
        flash("Ainda não há questões para esse simulado. Conclua aulas teóricas primeiro."
              if modo == "geral" else "Não há questões para refazer aqui.", "info")
        return redirect(url_for("simulado"))
    prova = []
    for q in qs:
        opcoes = list(enumerate(q["opcoes"]))
        random.shuffle(opcoes)
        prova.append({"q": q, "opcoes": opcoes})
    return render_template("simulado.html", prova=prova, titulo=titulo, modo=modo,
                           aula_n=aula_n, na_hora=ler_config()["quiz_na_hora"])


@app.post("/simulado")
def corrigir():
    con = db()
    ids = [i for i in request.form.getlist("qid") if i in Q_POR_ID]
    if not ids:
        return redirect(url_for("simulado"))
    titulo = request.form.get("titulo", "Simulado")[:80]
    hoje = date.today().isoformat()
    tid = con.execute("INSERT INTO tentativas(feita_em, escopo, total, acertos) VALUES(?,?,?,0)",
                      (hoje, titulo, len(ids))).lastrowid
    acertos = 0
    for qid in ids:
        q = Q_POR_ID[qid]
        esc = request.form.get(f"r_{qid}", type=int)
        ok = esc == q["correta"]
        acertos += ok
        con.execute("INSERT INTO respostas(tentativa_id, questao_id, escolhida, correta) VALUES(?,?,?,?)",
                    (tid, qid, esc, int(ok)))
    con.execute("UPDATE tentativas SET acertos=? WHERE id=?", (acertos, tid))
    aula_n = request.form.get("aula_n", type=int)
    if aula_n:
        con.execute("""UPDATE revisoes SET feita_em=? WHERE aula=? AND feita_em IS NULL
                       AND devida_em<=?""", (hoje, aula_n, hoje))
    con.commit()
    conferir_conquistas()
    conferir_nivel()
    # redireciona para uma página própria: atualizar a tela não reenvia a prova
    return redirect(url_for("resultado", tid=tid, novo=1))


@app.route("/simulado/resultado/<int:tid>")
def resultado(tid):
    con = db()
    t = con.execute("SELECT * FROM tentativas WHERE id=?", (tid,)).fetchone()
    if not t:
        abort(404)
    itens = []
    for r in con.execute("SELECT * FROM respostas WHERE tentativa_id=? ORDER BY id", (tid,)):
        q = Q_POR_ID.get(r["questao_id"])
        if q:
            esc = r["escolhida"]
            itens.append({"q": q, "ok": bool(r["correta"]),
                          "escolhida": esc if esc is not None and 0 <= esc < len(q["opcoes"]) else None,
                          "item_aula": item_da_aula(q["aula"])})
    return render_template("resultado.html", t=t, itens=itens,
                           pct=round(100 * t["acertos"] / t["total"]) if t["total"] else 0,
                           erradas=sum(1 for i in itens if not i["ok"]),
                           novo=request.args.get("novo") == "1")


# ---------------------------------------------------------------- histórico
def mapa_de_constancia(semanas=26):
    """Quadrados do calendário: uma coluna por semana, de segunda a domingo."""
    con = db()
    hoje = date.today()
    feitos = {r["concluido_em"]: r["n"] for r in con.execute(
        """SELECT concluido_em, COUNT(*) n FROM itens
           WHERE concluido_em IS NOT NULL GROUP BY concluido_em""")}
    estudo = {r["dia"]: r["seg"] for r in con.execute("SELECT * FROM estudo_dia")}
    inicio = hoje - timedelta(days=hoje.weekday() + 7 * (semanas - 1))
    maior = max([feitos.get((inicio + timedelta(days=k)).isoformat(), 0)
                 for k in range((hoje - inicio).days + 1)] + [1])
    colunas, mes_anterior = [], None
    d = inicio
    while d <= hoje:
        dias = []
        for _ in range(7):
            n = feitos.get(d.isoformat(), 0)
            nivel = 0 if not n else min(4, 1 + (3 * n) // maior) if maior > 1 else 4
            dias.append({"dia": d, "n": n, "seg": estudo.get(d.isoformat(), 0),
                         "nivel": nivel, "futuro": d > hoje})
            d += timedelta(days=1)
        mes = dias[0]["dia"].month
        colunas.append({"dias": dias, "mes": MESES[mes - 1] if mes != mes_anterior else ""})
        mes_anterior = mes
    return colunas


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
    tentativas = con.execute("SELECT * FROM tentativas ORDER BY id DESC LIMIT 30").fetchall()
    concluidos = con.execute("""SELECT i.*, c.nome AS curso FROM itens i
        JOIN cursos c ON c.id=i.curso_id WHERE i.concluido_em IS NOT NULL
        ORDER BY i.concluido_em DESC, i.id DESC LIMIT 40""").fetchall()
    conferir_conquistas(avisar=False)
    s = estatisticas()
    return render_template(
        "historico.html", dias=dias,
        maior_n=max([x["n"] for x in dias] + [1]),
        maior_seg=max([x["assistido"] for x in dias] + [1]),
        tentativas=tentativas, desempenho=sorted(desempenho_por_aula().items()),
        concluidos=concluidos, s=s, mapa=mapa_de_constancia(),
        conquistas=lista_conquistas(s))


# ---------------------------------------------------------------- trilha (páginas)
@app.route("/trilha")
def trilha():
    sit = situacao_trilha()
    usos = db().execute("SELECT * FROM lazer ORDER BY id DESC LIMIT 30").fetchall()
    return render_template("trilha.html", t=sit, mapa=mapa_da_trilha(sit), usos=usos,
                           pts={"minuto": PTS_MINUTO, "acerto": PTS_ACERTO, "revisao": PTS_REVISAO})


@app.post("/trilha/usar")
def trilha_usar():
    """Registra que um prêmio foi aproveitado (uma partida jogada, uma saída feita)."""
    tipo = request.form.get("tipo")
    if tipo not in ("partida", "saida"):
        abort(400)
    sit = situacao_trilha()
    nome = sit["regras"]["premio1" if tipo == "partida" else "premio2"]
    if sit["saldo"][tipo] < 1:
        flash(f"Ainda não há {nome} liberada. Faltam {sit['falta']} pontos para o próximo nível.", "erro")
    else:
        db().execute("INSERT INTO lazer(quando, tipo, qtd) VALUES(?,?,1)", (date.today().isoformat(), tipo))
        db().commit()
        flash(f"Registrado: {nome}. Aproveite!", "ok")
    return redirect(url_for("trilha"))


@app.post("/trilha/desfazer/<int:uso_id>")
def trilha_desfazer(uso_id):
    db().execute("DELETE FROM lazer WHERE id=?", (uso_id,))
    db().commit()
    flash("Registro removido; o prêmio voltou para o saldo.", "info")
    return redirect(url_for("trilha"))


@app.post("/trilha/regras")
def trilha_regras():
    atuais = regras_trilha()
    f = request.form
    for chave, campo, minimo, maximo in (("trilha_pontos", "pontos", 10, 600),
                                         ("trilha_partidas", "partidas", 0, 10),
                                         ("trilha_saida_cada", "saida_cada", 0, 100)):
        gravar_config(chave, int(max(minimo, min(_numero(f.get(campo), atuais[campo]), maximo))))
    for chave, campo in (("premio1_nome", "premio1"), ("premio2_nome", "premio2")):
        gravar_config(chave, (f.get(campo) or "").strip()[:40] or atuais[campo])
    # o nível muda com as regras: acerta o marcador sem comemorar
    db().commit()
    gravar_config("nivel_visto", situacao_trilha()["feitos"])
    db().commit()
    flash("Regras da trilha salvas. Níveis e prêmios foram recalculados.", "ok")
    return redirect(url_for("trilha"))


# ---------------------------------------------------------------- caderno
def itens_do_caderno():
    return db().execute("""SELECT i.*, c.nome AS curso FROM itens i
        JOIN cursos c ON c.id=i.curso_id
        WHERE TRIM(i.notas) <> '' OR TRIM(i.codigo) <> '' OR i.duvida=1
        ORDER BY c.ordem, c.id, i.pos""").fetchall()


@app.route("/caderno")
def caderno():
    return render_template("caderno.html", itens=itens_do_caderno())


@app.route("/caderno/exportar")
def caderno_exportar():
    linhas = ["# Caderno de estudos", "",
              f"Exportado em {date.today().strftime('%d/%m/%Y')}.", ""]
    for it in itens_do_caderno():
        linhas += [f"## {it['titulo']}", ""]
        detalhes = [it["curso"]]
        if it["concluido_em"]:
            detalhes.append("concluída em " + date.fromisoformat(it["concluido_em"]).strftime("%d/%m/%Y"))
        if it["duvida"]:
            detalhes.append("marcada com dúvida")
        linhas += ["*" + " · ".join(detalhes) + "*", ""]
        if (it["notas"] or "").strip():
            linhas += [it["notas"].strip(), ""]
        if (it["codigo"] or "").strip():
            linhas += ["```python", it["codigo"].rstrip(), "```", ""]
    return Response("\n".join(linhas), mimetype="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f"attachment; filename=caderno-{date.today().isoformat()}.md"})


# ---------------------------------------------------------------- cursos e config
@app.route("/cursos")
def cursos():
    con = db()
    lista = cursos_com_totais()
    itens = {c["id"]: con.execute("SELECT * FROM itens WHERE curso_id=? ORDER BY pos",
                                  (c["id"],)).fetchall() for c in lista}
    return render_template("cursos.html", cursos=lista, itens=itens)


def importar(url, nome=None):
    try:
        titulo, videos = ler_playlist(url)
    except Exception as e:  # rede, link inválido, playlist privada
        flash(f"Não consegui ler a playlist ({url}): {str(e)[:200]}", "erro")
        return False
    if not videos:
        flash(f"A playlist não retornou vídeos: {url}", "erro")
        return False
    gravar_playlist(nome or titulo, url, videos)
    flash(f"{nome or titulo}: {len(videos)} vídeos importados.", "ok")
    return True


@app.post("/cursos/importar")
def cursos_importar():
    url = request.form.get("url", "").strip()
    if "list=" not in url:
        flash("Cole o link de uma playlist do YouTube (precisa conter 'list=').", "erro")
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
        flash(f"Usei a lista de vídeos que acompanha o site ({n} vídeos).", "info")
    return redirect(url_for("inicio"))


def restaurar(dados):
    """Grava cursos vindos de um JSON exportado. Progresso que já existe no
    banco é mantido; o do arquivo só preenche o que estiver vazio. A versão 2
    do arquivo traz também configuração, simulados, revisões e conquistas."""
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
            gasto = v.get("gasto_seg")
            con.execute("""UPDATE itens SET
                concluido_em=COALESCE(concluido_em, ?),
                assistido_seg=MAX(assistido_seg, ?),
                notas=CASE WHEN notas='' THEN ? ELSE notas END,
                codigo=CASE WHEN codigo='' THEN ? ELSE codigo END,
                posicao_seg=MAX(posicao_seg, ?),
                pulado=MAX(pulado, ?), duvida=MAX(duvida, ?),
                gasto_seg=COALESCE(gasto_seg, ?)
                WHERE curso_id=? AND video_id=?""",
                        (v.get("concluido_em") or None, int(v.get("assistido_seg") or 0),
                         str(v.get("notas") or ""), str(v.get("codigo") or ""),
                         int(v.get("posicao_seg") or 0),
                         1 if v.get("pulado") else 0, 1 if v.get("duvida") else 0,
                         int(gasto) if gasto is not None else None, cid, str(v.get("id"))))
        total += len(videos)

    # --- o restante só existe no backup completo
    permitidas = {ch for ch, _ in CONFIG_PADRAO} - {"lembrete_ultimo"}
    for chave, valor in (dados.get("config") or {}).items():
        if chave in permitidas:
            gravar_config(chave, valor)
    for dia, seg in (dados.get("estudo_dia") or {}).items():
        if _data(dia):
            con.execute("""INSERT INTO estudo_dia(dia, seg) VALUES(?,?)
                           ON CONFLICT(dia) DO UPDATE SET seg=MAX(seg, excluded.seg)""",
                        (dia, int(seg or 0)))

    def assinatura(feita_em, escopo, respostas):
        return (feita_em, escopo, tuple((r["questao_id"], r["escolhida"]) for r in respostas))

    existentes = set()
    for t in con.execute("SELECT * FROM tentativas").fetchall():
        resp = con.execute("SELECT questao_id, escolhida FROM respostas WHERE tentativa_id=? ORDER BY id",
                           (t["id"],)).fetchall()
        existentes.add(assinatura(t["feita_em"], t["escopo"], resp))
    for t in dados.get("tentativas") or []:
        resp = [{"questao_id": str(r.get("questao_id")), "escolhida": r.get("escolhida"),
                 "correta": 1 if r.get("correta") else 0} for r in t.get("respostas") or []]
        chave = assinatura(t.get("feita_em"), t.get("escopo"), resp)
        if not resp or chave in existentes:
            continue
        existentes.add(chave)
        tid = con.execute("INSERT INTO tentativas(feita_em, escopo, total, acertos) VALUES(?,?,?,?)",
                          (t.get("feita_em"), t.get("escopo"), len(resp),
                           sum(r["correta"] for r in resp))).lastrowid
        for r in resp:
            con.execute("INSERT INTO respostas(tentativa_id, questao_id, escolhida, correta) VALUES(?,?,?,?)",
                        (tid, r["questao_id"], r["escolhida"], r["correta"]))
    for r in dados.get("revisoes") or []:
        if not con.execute("SELECT 1 FROM revisoes WHERE aula=? AND devida_em=?",
                           (r.get("aula"), r.get("devida_em"))).fetchone():
            con.execute("INSERT INTO revisoes(aula, devida_em, feita_em) VALUES(?,?,?)",
                        (r.get("aula"), r.get("devida_em"), r.get("feita_em") or None))
    for chave, quando in (dados.get("conquistas") or {}).items():
        con.execute("INSERT OR IGNORE INTO conquistas VALUES(?,?)", (str(chave), quando))
    # lazer já usado: só entra se aqui ainda não houver nenhum registro (os registros não têm
    # identidade própria, então somar dois históricos duplicaria tudo)
    if not con.execute("SELECT 1 FROM lazer LIMIT 1").fetchone():
        for u in dados.get("lazer") or []:
            if u.get("tipo") in ("partida", "saida"):
                con.execute("INSERT INTO lazer(quando, tipo, qtd) VALUES(?,?,?)",
                            (u.get("quando"), u["tipo"], int(u.get("qtd") or 1)))
    con.commit()
    conferir_conquistas(avisar=False)
    return total


def backup_completo():
    con = db()
    cursos = []
    for c in con.execute("SELECT * FROM cursos ORDER BY ordem, id").fetchall():
        itens = con.execute("SELECT * FROM itens WHERE curso_id=? ORDER BY pos", (c["id"],))
        cursos.append({"nome": c["nome"], "playlist_url": c["playlist_url"], "videos": [
            {"id": i["video_id"], "titulo": i["titulo"], "duracao": i["duracao_seg"],
             "concluido_em": i["concluido_em"], "assistido_seg": i["assistido_seg"],
             "notas": i["notas"], "codigo": i["codigo"], "posicao_seg": i["posicao_seg"],
             "pulado": i["pulado"], "duvida": i["duvida"], "gasto_seg": i["gasto_seg"]}
            for i in itens]})
    tentativas = []
    for t in con.execute("SELECT * FROM tentativas ORDER BY id").fetchall():
        resp = con.execute("""SELECT questao_id, escolhida, correta FROM respostas
                              WHERE tentativa_id=? ORDER BY id""", (t["id"],)).fetchall()
        tentativas.append({"feita_em": t["feita_em"], "escopo": t["escopo"],
                           "respostas": [dict(r) for r in resp]})
    exportaveis = {ch for ch, _ in CONFIG_PADRAO} - {"lembrete_ultimo"}
    return {
        "versao": VERSAO_BACKUP, "exportado_em": datetime.now().isoformat(timespec="seconds"),
        "config": {r["chave"]: r["valor"] for r in con.execute("SELECT * FROM config")
                   if r["chave"] in exportaveis},
        "cursos": cursos,
        "estudo_dia": {r["dia"]: r["seg"] for r in con.execute("SELECT * FROM estudo_dia")},
        "tentativas": tentativas,
        "revisoes": [dict(r) for r in con.execute("SELECT aula, devida_em, feita_em FROM revisoes")],
        "conquistas": {r["chave"]: r["obtida_em"] for r in con.execute("SELECT * FROM conquistas")},
        "lazer": [dict(r) for r in con.execute("SELECT quando, tipo, qtd FROM lazer ORDER BY id")],
    }


@app.route("/cursos/exportar")
def cursos_exportar():
    corpo = json.dumps(backup_completo(), ensure_ascii=False, indent=1)
    return Response(corpo, mimetype="application/json", headers={
        "Content-Disposition": f"attachment; filename=estudos-{date.today().isoformat()}.json"})


@app.post("/cursos/importar-json")
def cursos_importar_json():
    arq = request.files.get("arquivo")
    try:
        n = restaurar(json.load(arq.stream))
    except Exception:  # arquivo ausente, JSON inválido ou formato inesperado
        db().rollback()
        flash("Não consegui ler esse arquivo. Use um arquivo exportado por este site.", "erro")
        return redirect(url_for("cursos"))
    flash(f"Backup lido: {n} vídeos conferidos." if n else "O arquivo não tinha vídeos.",
          "ok" if n else "info")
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
    flash("Curso excluído.", "ok")
    return redirect(url_for("cursos"))


@app.post("/cursos/video")
def cursos_video():
    """Inclusão manual de um vídeo avulso (plano B se a importação falhar)."""
    con = db()
    vid = id_do_video(request.form.get("url", "").strip())
    titulo = request.form.get("titulo", "").strip()
    minutos = request.form.get("minutos", type=float) or 15
    if not vid or not titulo:
        flash("Informe o link do vídeo e um título.", "erro")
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
    flash("Vídeo adicionado.", "ok")
    return redirect(url_for("cursos"))


def _config_do_formulario(origem, cfg):
    """Lê horas, fator e dias de um formulário ou da URL, com os limites aplicados."""
    horas = max(0.25, min(_numero(origem.get("horas_dia"), cfg["horas_dia"]), 16))
    fator = max(1.0, min(_numero(origem.get("fator"), cfg["fator_manual"]), 4))
    dias = {int(d) for d in origem.getlist("dias") if d in list("0123456")}
    return horas, fator, dias


@app.route("/config", methods=["GET", "POST"])
def config():
    con = db()
    cfg = ler_config()
    if request.method == "POST":
        horas, fator, dias = _config_do_formulario(request.form, cfg)
        if not dias:
            flash("Escolha pelo menos um dia de estudo.", "erro")
            return redirect(url_for("config"))
        meta = _data(request.form.get("meta_data"))
        hora = request.form.get("lembrete_hora", "")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hora):
            hora = ""
        for chave, valor in (
                ("horas_dia", horas), ("fator", fator),
                ("dias", ",".join(str(d) for d in sorted(dias))),
                ("fator_auto", "1" if request.form.get("fator_auto") else "0"),
                ("quiz_na_hora", "1" if request.form.get("quiz_na_hora") else "0"),
                ("meta_data", meta.isoformat() if meta else ""),
                ("lembrete_hora", hora)):
            gravar_config(chave, valor)
        con.commit()
        flash("Configuração salva. O cronograma foi recalculado.", "ok")
        return redirect(url_for("config"))
    plano_, _ = montar_plano(cfg)
    inscritos = con.execute("SELECT COUNT(*) FROM push_inscricoes").fetchone()[0]
    return render_template("config.html", cfg=cfg, plano=plano_, meta=situacao_meta(cfg, plano_),
                           min_amostras=MIN_AMOSTRAS_FATOR, inscritos=inscritos,
                           push_disponivel=webpush is not None)


@app.route("/api/previsao")
def api_previsao():
    """Prévia da tela de configuração: quando o curso termina com esses valores."""
    cfg = ler_config()
    horas, fator, dias = _config_do_formulario(request.args, cfg)
    usa_medido = (request.args.get("fator_auto") == "1" and cfg["fator_medido"]
                  and cfg["fator_medido"][1] >= MIN_AMOSTRAS_FATOR)
    teste = dict(cfg, horas_dia=horas, dias=dias or set(range(7)),
                 fator=cfg["fator_medido"][0] if usa_medido else fator)
    plano_, _ = montar_plano(teste)
    meta = _data(request.args.get("meta_data"))
    resposta = {"pendentes": sum(len(d["itens"]) for d in plano_),
                "dias_estudo": len(plano_), "fim": None, "fim_texto": None, "meta": None}
    if plano_:
        fim = plano_[-1]["dia"]
        resposta.update(fim=fim.isoformat(), fim_texto=f"{fmt_dia(fim)}/{fim.year}")
    if meta:
        fim = plano_[-1]["dia"] if plano_ else date.today()
        horas_meta = horas_para_meta(teste, meta)
        resposta["meta"] = {"dias": (fim - meta).days,
                            "horas": horas_meta, "horas_texto": fmt_num(horas_meta) if horas_meta else None}
    return jsonify(resposta)


# ---------------------------------------------------------------- aplicativo e lembretes
@app.route("/manifest.webmanifest")
def manifesto():
    icone = lambda nome, tam, uso="any": {  # noqa: E731
        "src": estatico(f"icones/{nome}"), "sizes": f"{tam}x{tam}", "type": "image/png", "purpose": uso}
    corpo = {
        "name": "Estudos", "short_name": "Estudos", "lang": "pt-BR",
        "description": "Cronograma, aulas, simulados e caderno de estudos.",
        "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#f3ead9", "theme_color": "#f3ead9",
        "icons": [icone("icone-192.png", 192), icone("icone-512.png", 512),
                  icone("icone-mascara-512.png", 512, "maskable")],
    }
    return Response(json.dumps(corpo, ensure_ascii=False), mimetype="application/manifest+json")


@app.route("/sw.js")
def servico():
    """O service worker precisa ser servido da raiz para valer no site todo."""
    resposta = send_from_directory(app.static_folder, "sw.js", mimetype="text/javascript", max_age=0)
    resposta.headers["Cache-Control"] = "no-cache"
    return resposta


try:  # lembretes por notificação são opcionais: sem a biblioteca, o resto funciona
    from pywebpush import WebPushException, webpush
except ImportError:  # pragma: no cover
    webpush = None
    WebPushException = Exception


def _b64(dados):
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def chaves_push():
    """Par de chaves que identifica este site para o serviço de notificações.
    É criado na primeira vez e fica guardado no banco (fora do backup)."""
    privada, publica = valor_config("vapid_privada"), valor_config("vapid_publica")
    if not (privada and publica):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        chave = ec.generate_private_key(ec.SECP256R1())
        privada = _b64(chave.private_numbers().private_value.to_bytes(32, "big"))
        publica = _b64(chave.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
        gravar_config("vapid_privada", privada)
        gravar_config("vapid_publica", publica)
        db().commit()
    return privada, publica


def enviar_push(titulo, corpo, url="/"):
    """Envia a notificação a todos os aparelhos inscritos. Devolve (enviadas, falhas)."""
    if webpush is None:
        return 0, 0
    con = db()
    privada, _ = chaves_push()
    contato = valor_config("push_contato") or "https://estudos.invalid"
    enviadas = falhas = 0
    for linha in con.execute("SELECT * FROM push_inscricoes").fetchall():
        try:
            webpush(subscription_info=json.loads(linha["dados"]),
                    data=json.dumps({"titulo": titulo, "corpo": corpo, "url": url}),
                    vapid_private_key=privada, vapid_claims={"sub": contato}, ttl=6 * 3600)
            enviadas += 1
        except WebPushException as e:
            falhas += 1
            codigo = getattr(getattr(e, "response", None), "status_code", None)
            if codigo in (404, 410):  # o aparelho cancelou a inscrição
                con.execute("DELETE FROM push_inscricoes WHERE endpoint=?", (linha["endpoint"],))
        except Exception:
            falhas += 1
    con.commit()
    return enviadas, falhas


def texto_do_lembrete():
    """Resumo do dia para a notificação; None quando não há nada a fazer."""
    plano_, _ = montar_plano()
    hoje = date.today()
    videos = len(plano_[0]["itens"]) if plano_ and plano_[0]["dia"] == hoje else 0
    revisoes = len(revisoes_de_hoje())
    partes = []
    if videos:
        partes.append(f"{videos} vídeo{'s' if videos != 1 else ''} na fila")
    if revisoes:
        partes.append(f"{revisoes} revis{'ões' if revisoes != 1 else 'ão'} para fazer")
    return " e ".join(partes) + " hoje." if partes else None


def lembrete_do_dia():
    """Chamado de minuto em minuto: envia o lembrete uma vez por dia, na hora marcada."""
    hora = valor_config("lembrete_hora")
    hoje = date.today().isoformat()
    if not hora or valor_config("lembrete_ultimo") == hoje:
        return False
    agora = datetime.now()
    marcada = datetime.combine(agora.date(), datetime.strptime(hora, "%H:%M").time())
    # passou muito da hora (servidor ficou parado): hoje não manda mais
    if not (marcada <= agora <= marcada + timedelta(hours=3)):
        return False
    gravar_config("lembrete_ultimo", hoje)
    db().commit()
    texto = texto_do_lembrete()
    if texto:
        enviar_push("Hora de estudar", texto)
    return bool(texto)


_lembretes_ligados = False
_trava_lembretes = threading.Lock()


def iniciar_lembretes():
    """Liga, no primeiro acesso, a rotina que confere a hora do lembrete."""
    global _lembretes_ligados
    if _lembretes_ligados or webpush is None or os.environ.get("LEMBRETES") == "0":
        return
    with _trava_lembretes:
        if _lembretes_ligados:
            return
        _lembretes_ligados = True

    def laco():
        while True:
            time.sleep(60)
            try:
                with app.app_context():
                    lembrete_do_dia()
            except Exception:
                app.logger.exception("Falha ao conferir o lembrete")

    threading.Thread(target=laco, daemon=True, name="lembretes").start()


@app.route("/api/push/chave")
def api_push_chave():
    if webpush is None:
        return jsonify(ok=False), 503
    return jsonify(ok=True, chave=chaves_push()[1])


@app.post("/api/push/inscrever")
def api_push_inscrever():
    dados = request.get_json(silent=True) or {}
    endpoint = dados.get("endpoint")
    if webpush is None or not isinstance(endpoint, str) or not endpoint.startswith("https://") \
            or not isinstance(dados.get("keys"), dict):
        return jsonify(ok=False), 400
    con = db()
    con.execute("INSERT OR REPLACE INTO push_inscricoes VALUES(?,?,?)",
                (endpoint, json.dumps({"endpoint": endpoint, "keys": dados["keys"]}),
                 datetime.now().isoformat(timespec="seconds")))
    # o serviço de notificações exige um endereço de contato do site
    gravar_config("push_contato", request.url_root.rstrip("/").replace("http://", "https://"))
    con.commit()
    return jsonify(ok=True)


@app.post("/api/push/cancelar")
def api_push_cancelar():
    dados = request.get_json(silent=True) or {}
    db().execute("DELETE FROM push_inscricoes WHERE endpoint=?", (dados.get("endpoint"),))
    db().commit()
    return jsonify(ok=True)


@app.post("/api/push/teste")
def api_push_teste():
    enviadas, falhas = enviar_push("Lembrete de teste", texto_do_lembrete() or "Os lembretes estão funcionando.")
    return jsonify(ok=enviadas > 0, enviadas=enviadas, falhas=falhas)


@app.errorhandler(404)
def nao_encontrada(_erro):
    if request.path.startswith("/api/"):
        return jsonify(ok=False), 404
    return render_template("erro.html", titulo="Página não encontrada",
                           texto="Esse endereço não existe por aqui."), 404


criar_banco()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
