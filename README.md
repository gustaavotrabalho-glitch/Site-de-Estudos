# Site de estudos

App pessoal em Flask: importa playlists do YouTube, divide os vídeos pela carga
diária, toca as aulas dentro da página e guarda todo o histórico.

## Como rodar

Requisito: Python 3.10 ou mais novo instalado (python.org; no Windows, marque
"Add Python to PATH" na instalação).

- **Windows:** dois cliques em `iniciar.bat`.
- **Mac/Linux:** `sh iniciar.sh`.

Na primeira vez ele instala o Flask e o yt-dlp. Depois abra
http://127.0.0.1:5000 e clique em "Importar Curso de Python 3".

Manualmente:

    pip install -r requirements.txt
    python app.py

## O que tem

- **Hoje:** vídeos do dia, revisões pendentes, progresso e previsão de término.
- **Cronograma:** distribuição do que falta pelos dias de estudo. É recalculado
  a cada acesso, então dia perdido é replanejado sozinho.
- **Aula:** player do YouTube, botão de concluir, anotações e tempo assistido.
- **Simulados:** geral (aulas concluídas), por aula e caderno de erros.
- **Revisão espaçada:** ao concluir uma aula teórica, o site agenda o simulado
  dela para 1, 7 e 30 dias depois.
- **Histórico:** vídeos por dia, horas assistidas, acertos por aula.
- **Configuração:** horas por dia, fator de prática e dias da semana.

## Arquivos

- `app.py`: todo o código do servidor.
- `questoes.json`: banco de questões (aulas 4 a 23 do Curso de Python 3). Pode
  editar e acrescentar; o campo `correta` é a posição da opção certa, começando em 0.
- `estudos.db`: criado na primeira execução; guarda seu progresso. Faça cópia
  dele para ter backup.

## Problemas comuns

- **Importação falhou:** confira a internet e atualize o yt-dlp
  (`pip install -U yt-dlp`). Se o link de um Mundo estiver errado, copie o link
  da playlist no YouTube e cole em Cursos > Importar playlist.
- **Vídeo não toca:** abra pelo endereço http://127.0.0.1:5000 e não pelo
  arquivo HTML direto.
