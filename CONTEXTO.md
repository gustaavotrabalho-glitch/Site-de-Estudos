# Contexto do projeto: site de estudos

Documento de passagem para continuar o projeto no VS Code (com ou sem assistente de IA).

## O que é

App pessoal em Flask para estudar por playlists do YouTube. Primeiro conteúdo:
Curso de Python 3 do Curso em Vídeo (Gustavo Guanabara), Mundos 1, 2 e 3.
Uso individual, um único usuário.

## Estado atual

Funciona localmente: rotas, cronograma, simulados, revisão espaçada e histórico.
A importação real pelo yt-dlp foi testada em 11/11/2026 a partir de um PC
doméstico: os três Mundos importam 141 vídeos (aulas 1 a 23 e 113 exercícios;
os exercícios 110 e 115 não estão nas playlists do canal).
Nada foi publicado ainda: não existe repositório no GitHub nem serviço no Render.

## Como rodar

    python -m venv .venv
    .venv\Scripts\activate          (Windows)   |   source .venv/bin/activate (Mac/Linux)
    pip install -r requirements.txt
    python app.py                   -> http://127.0.0.1:5000

Na primeira tela, clicar em "Importar Curso de Python 3".

## Estrutura

- `app.py`: tudo do servidor (rotas, banco, cronograma, importação).
- `questoes.json`: 69 questões de múltipla escolha, aulas 4 a 23. Campo `correta`
  é o índice da opção certa (as opções são embaralhadas na tela).
- `templates/`: páginas Jinja. `_boneco.html` é o mascote em SVG (poses: oi,
  pensa, festa, dorme, le).
- `static/estilo.css`: identidade visual (tons quentes, abas e botões em relevo).
- `estudos.db`: SQLite criado na primeira execução. Não versionar.

## Como funciona

- **Banco (SQLite):** tabelas `cursos`, `itens` (vídeos), `config`, `estudo_dia`
  (segundos assistidos por dia), `tentativas`, `respostas`, `revisoes`.
- **Importação:** `ler_playlist()` usa yt-dlp em modo `extract_flat` para ler
  id, título e duração, sem baixar vídeo. `gravar_playlist()` atualiza sem perder
  progresso. Títulos "Curso Python #N" viram aula N; "Exercício Python #N" viram exercício.
  O YouTube pode devolver títulos traduzidos para inglês; por isso `ler_playlist()`
  pede `lang=pt` e `classificar()` também aceita "Python Course/Exercise #N".
  A aula 18 está no canal como "#17 - Listas (Parte 2)" e é renumerada no código.
- **Cronograma:** `montar_plano()` distribui os itens pendentes a partir de hoje.
  Custo do item = duração x fator de prática (padrão 1,5). Padrões: 8 h/dia,
  segunda a sábado. É recalculado a cada acesso.
- **Revisão espaçada:** concluir uma aula teórica agenda o simulado dela para
  +1, +7 e +30 dias.
- **Caderno de erros:** questões cuja última resposta foi errada.
- **Tempo assistido:** a página da aula usa a IFrame API do YouTube e envia
  os segundos para `/api/assistido`.

## Links das playlists

- Mundo 1 (confirmado): https://www.youtube.com/playlist?list=PLHz_AreHm4dlKP6QQCekuIPky1CiwmdI6
- Mundo 2 (confirmado): https://www.youtube.com/playlist?list=PLHz_AreHm4dk_nZHmxxf_J0WRAqy5Czye
- Mundo 3 (confirmado): https://www.youtube.com/playlist?list=PLHz_AreHm4dksnH2jVTIVNviIMBVYyFnH

## Pendências para publicar no Render

O app foi feito para rodar local. Antes de publicar:

1. **Login.** Não há senha; na internet, qualquer pessoa com o link veria e
   alteraria o progresso. Adicionar uma tela de senha (variável de ambiente
   `SENHA`) e tirar o `app.secret_key` fixo do código (usar `SECRET_KEY`).
2. **Banco.** O disco do plano gratuito do Render é apagado a cada deploy ou
   reinício, então o SQLite perde o histórico. Opções: Postgres (o gratuito do
   Render expira 30 dias após criado), disco persistente (plano pago) ou um
   Postgres gratuito permanente de outro provedor (ex.: Neon). Migrar para
   Postgres exige trocar `?` por `%s`, `INSERT OR IGNORE/REPLACE` por
   `ON CONFLICT`, e `lastrowid` por `RETURNING id`.
3. **Servidor de produção.** Adicionar `gunicorn` ao `requirements.txt`.
   Build: `pip install -r requirements.txt`. Start: `gunicorn app:app`.
4. **Importação no servidor.** O YouTube pode bloquear o yt-dlp em IPs de nuvem.
   Plano B: importar localmente e levar a lista de vídeos para o servidor
   (exportar/importar JSON) ou embutir a lista no código.
5. **Plano gratuito do Render:** o serviço dorme após 15 min sem acesso e leva
   cerca de 1 min para acordar.

## Passos de Git e GitHub

    git init
    git add .
    git commit -m "Site de estudos: versão inicial"
    git branch -M main
    git remote add origin https://github.com/gustaavotrabalho-glitch/site-de-estudos.git
    git push -u origin main

Criar antes o repositório vazio `site-de-estudos` no GitHub (privado). O
`.gitignore` já exclui o banco e o ambiente virtual.

## Ideias de evolução

- Banco de questões para outros cursos e geração de questões por IA.
- Flashcards e campo "explique com suas palavras" com correção.
- Exportar/importar o progresso em JSON.
