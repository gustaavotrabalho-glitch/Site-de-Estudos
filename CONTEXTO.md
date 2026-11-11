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
Pronto para publicar; ainda não existe repositório no GitHub nem serviço no Render.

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
- `curso_python.json`: lista de vídeos dos três Mundos, usada se o YouTube bloquear o servidor.
- `render.yaml`: configuração do serviço no Render.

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

## Publicação no Render

O código está pronto para o Render (plano Starter + disco persistente). O
arquivo `render.yaml` descreve tudo: no painel, New > Blueprint, escolher o
repositório e informar a `SENHA` quando pedir.

- **Login:** só existe quando a variável `SENHA` está definida. Local, sem a
  variável, o site abre direto. No Render (`RENDER` definida) o app se recusa
  a subir sem `SENHA` e `SECRET_KEY`. Dez senhas erradas em 10 min bloqueiam novas tentativas.
- **Banco:** continua SQLite. `DATA_DIR=/var/data` aponta para o disco
  persistente; sem o disco, o histórico some a cada deploy.
- **Servidor:** `gunicorn app:app --workers 1 --threads 4 --timeout 180`.
  Manter 1 worker (SQLite e contador de login vivem no processo).
- **Fuso:** `TZ=America/Sao_Paulo`, senão o "hoje" vira à 21h (servidor em UTC).
- **Importação no servidor:** se o YouTube bloquear o yt-dlp, o botão
  "Importar Curso de Python 3" usa `curso_python.json` (lista dos 141 vídeos
  gerada em 11/11/2026). Para outras playlists: importar local e levar pelo
  backup em Cursos > Backup.
- **Backup:** Cursos > Backup exporta/importa um JSON com vídeos, conclusões,
  tempo assistido e anotações (não leva simulados nem revisões).

## Git e GitHub

Repositório local criado na branch `main`. Falta criar o repositório vazio e
privado `site-de-estudos` no GitHub e enviar:

    git remote add origin https://github.com/gustaavotrabalho-glitch/site-de-estudos.git
    git push -u origin main
## Ideias de evolução

- Banco de questões para outros cursos e geração de questões por IA.
- Flashcards e campo "explique com suas palavras" com correção.
- Incluir simulados e revisões no backup em JSON.
