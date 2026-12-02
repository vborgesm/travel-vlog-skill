---
name: travel-vlog
description: Edita travel vlogs cinematograficos para o YouTube no macOS, Windows ou Linux, a partir de videos de celular ou camera lidos de uma pasta (ou do app Fotos, no Mac) - decupagem, roteiro com estrutura de retencao (gancho, capitulos, pico, tela final), montagem no estilo de vlogs de viagem e esporte, color grading cinematografico em 16:9 cheio, lettering escolhido pelo usuario e entrega em dois formatos (YouTube 16:9 e Reels do Instagram 9:16, ambos 4K 60 fps), tudo local. Use quando o usuario pedir para editar, montar, decupar ou gerar o video de uma viagem.
---

# Travel Vlog Cinematografico

Pipeline local (ffmpeg + Python) que transforma a pasta de videos de uma viagem em um vlog
final pronto para publicar. Analise, transcricao e render rodam no computador do usuario (macOS, Windows
ou Linux); o Claude recebe as transcricoes e os quadros que abre para montar o roteiro.

Etapas: `photos_import` (opcional, le direto do app Fotos) -> `ingest` (metadados, HDR, GPS, capitulos) -> `analyze` (decupagem tecnica e folhas de
contato) -> `transcribe` (falas, Whisper local) -> roteiro (`edit_plan.json`) -> `render`.

## Preparacao (uma vez)

1. Identifique o sistema e use sempre o interpretador da skill como `$PY`. Se ele nao existir,
   execute o instalador correspondente (ele pode baixar programas e pedir senha: avise o usuario antes):

   | Sistema | Interpretador (`$PY`) | Instalador |
   |---|---|---|
   | macOS | `~/.travel-vlog-venv/bin/python` | `bash <skill>/scripts/setup_mac.sh` (requer Homebrew) |
   | Linux | `~/.travel-vlog-venv/bin/python` | `bash <skill>/scripts/setup_linux.sh` |
   | Windows | `$HOME/.travel-vlog-venv/Scripts/python.exe` | `powershell -ExecutionPolicy Bypass -File <skill>/scripts/setup_windows.ps1` |

   No Windows os comandos deste guia valem no Git Bash; no PowerShell chame `& $PY ...`. Use sempre
   caminhos entre aspas. No WSL, siga a coluna do Linux. Depois de instalar o ffmpeg no Windows pode
   ser preciso reiniciar o app do Claude.
2. `<skill>` e a pasta desta skill; os scripts ficam em `<skill>/scripts/`.
3. So no macOS: para ler o app Fotos, o app que executa o Claude (Terminal, iTerm ou Claude) precisa de
   "Acesso Total ao Disco" em Ajustes do Sistema > Privacidade e Seguranca. Na primeira vez em que
   houver videos so no iCloud, o macOS pedira permissao para controlar o app Fotos: aceite.

## Origem das midias

- App Fotos (so no macOS; padrao quando o usuario citar album, datas ou "minhas fotos"):
  `$PY <skill>/scripts/photos_import.py --list-albums` para listar albuns com videos. Depois use
  `--album "<nome>"` e/ou `--from AAAA-MM-DD --to AAAA-MM-DD` no `pipeline.py`. A biblioteca e lida
  somente para leitura: videos locais sao vinculados sem copia, a versao editada no Fotos tem
  prioridade sobre o original, videos que estao so no iCloud sao baixados, Live Photos ficam de fora
  e os nomes de cidade do Fotos viram os titulos dos capitulos. Favoritos ganham prioridade na edicao.
- Pasta comum (qualquer sistema): informe a pasta como primeiro argumento do `pipeline.py`. No Windows
  e no Linux este e o unico modo; se os videos estiverem no celular ou no iCloud, peca ao usuario para
  copia-los antes para uma pasta.
- Fotos do album nao entram na decupagem (so videos). Quando o usuario pedir uma foto no video,
  exporte-a para `<projeto>/photos/` e use um item `still` (foto em movimento, ver
  `references/plan_schema.md`).
- Se o acesso direto a biblioteca falhar mesmo com Acesso Total ao Disco, exporte pelo proprio
  app Fotos via AppleScript (`tell application "Photos" ... export {item} to POSIX file ...`,
  um item por vez com `with timeout of 1800 seconds`) para `<projeto>/source/` e siga com a pasta.

## Foco em uma pessoa (pela cor da roupa)

Quando o usuario pedir que o video seja focado em alguem e descrever a roupa ("estou de camiseta
verde-limao"), passe `--subject-color <cor>` no `pipeline.py` (ou rode depois
`$PY <skill>/scripts/subject_track.py "<projeto>" --color <cor>`). Cores: lime/verde-limao,
yellow, orange, red, green, dark green, cyan, blue, purple, pink, white, ou `--hsv` com faixa
propria. Use a peca mais chamativa (camiseta, tenis, jaqueta), nao cores comuns no cenario.

- Gera `analysis/subject_track.json` (trechos em que a pessoa aparece e posicao horizontal) e
  `analysis/subject_<clip>.jpg` (quadros a cada 1-2 s, verde = presente, linha = posicao).
- Confira sempre as folhas `subject_*.jpg`: a deteccao por cor erra com objetos da mesma cor em
  movimento ou quando a pessoa aparece muito pequena. Ajuste os trechos no roteiro pelo que viu.
- `auto_plan` passa a priorizar os trechos com a pessoa (e cria candidatos onde a decupagem
  generica nao cobriu); no Reels, o render centraliza o recorte 9:16 nela automaticamente em
  todo plano sem `crop_x` manual.
- Planos de outras pessoas so entram como contexto (abertura, take do titulo).

## Fluxo padrao (assistido pelo Claude, melhor qualidade)

1. Obtenha a origem (album/datas do Fotos ou pasta) e o titulo da viagem. Projeto padrao:
   `~/Movies/Travel Vlogs/<Titulo>` (no Windows e no Linux, `~/Videos/Travel Vlogs/<Titulo>`).
2. Decupagem (exemplos; acrescente `--subject-color <cor>` quando houver pessoa-foco):
   `$PY <skill>/scripts/pipeline.py "<projeto>" --album "<Album>" --title "<Titulo>"`
   `$PY <skill>/scripts/pipeline.py "<pasta_videos>" "<projeto>" --title "<Titulo>"`
   Falas: clipes de ate 30 s (selfies) sempre sao transcritos; trechos repetitivos ou com cara de
   letra de musica sao descartados. Se a academia/festa tiver musica alta, confira se nao sobrou
   letra de musica em `talks.json` antes de usar como fala.
   Gera `manifest.json`, `candidates.json`, `talks.json`, `sheets/*.jpg` e `draft_plan.json`.
3. Revisao e roteiro (o papel do Claude, ver `references/roteiro.md`):
   - Leia `manifest.json` (capitulos, datas, GPS) e `talks.json` (o que foi dito).
   - Abra cada folha de contato em `sheets/` com a ferramenta Read. Cada miniatura tem o id do
     segmento (`c012s2`), nota de qualidade, `VOZ` e `SLO` (slow motion).
   - Parta de `draft_plan.json` e escreva `edit_plan.json` seguindo `references/plan_schema.md` e a
     estrutura de retencao de `references/roteiro.md`: abertura direto no take do titulo (sem
     resumo nem montagem de melhores momentos no inicio), capitulos
     marcados com `chapter` e nomeados pelo lugar reconhecido nas imagens (GPS como apoio), pico em
     ~2/3 do video, encerramento calmo. Elimine planos repetidos ou fracos, garanta variedade de
     enquadramento e posicione cutaways coerentes com o que esta sendo falado. Use
     takes com folga (3 a 7 s) e nunca feche o video com montagem-resumo.
   - Parta de `draft_reel_plan.json` e escreva `reel_plan.json`: o Reels de 20 a 45 s, ritmo
     rapido, gancho nos 2 primeiros segundos (ver `references/roteiro.md` > Reels).
4. Lettering (obrigatorio perguntar): liste os pontos de lettering (titulo do video, aberturas de
   capitulo, legendas informativas e o texto do Reels, se houver), informe o contexto e o take de
   cada um e pergunte ao usuario, com AskUserQuestion, qual texto quer em cada contexto. Nunca
   invente o texto e nunca use tela preta: o lettering vai sobre um take do proprio contexto.
   Grave os textos escolhidos com `"approved": true` (ver `references/roteiro.md` > Lettering).
   Na mesma rodada de AskUserQuestion, pergunte SEMPRE se o video longo do YouTube deve ter
   black bars (faixas pretas): "16:9 cheio, sem barras" (padrao, primeira opcao) ou "2.39:1 com
   barras (cinema)". Com barras, grave `"output": {"aspect": 2.39}` em `style_overrides` do
   `edit_plan.json`; sem barras, deixe o padrao (1.7778). Nao vale para o Reels (sempre 9:16 cheio).
5. Previas dos dois formatos: `$PY <skill>/scripts/render.py "<projeto>" --draft` e
   `$PY <skill>/scripts/render.py "<projeto>" --format reel --draft`. Abra
   `output/qa_contact_sheet.jpg` e `output/qa_reel_sheet.jpg` e verifique enquadramento (recorte
   9:16 no assunto), lettering, cor e ritmo. Corrija os planos se necessario (so os itens
   alterados sao re-renderizados).
6. Observacoes do usuario (obrigatorio): antes de gerar os formatos finais, pergunte sempre se ele
   tem alguma observacao ou instrucao (ritmo, trechos, cor, duracao do Reels...). Aplique o que
   ele pedir e so entao renderize.
7. Finais, sempre os dois formatos em 4K e no frame rate das midias (fps `auto`, sem forcar 60):
   `$PY <skill>/scripts/render.py "<projeto>"` (YouTube, 3840x2160, versao longa) e
   `$PY <skill>/scripts/render.py "<projeto>" --format reel` (Reels, 2160x3840, versao curta).
   So use `--fps` se o usuario pedir um frame rate especifico.
   Entregue os caminhos de `output/<titulo>.mp4` e `output/<titulo>_reel.mp4`, o conteudo de
   `output/youtube_chapters.txt` (pronto para colar na descricao do YouTube) e um resumo curto
   (duracao de cada formato, capitulos, look aplicado).

## Fluxo 100% automatico (sem revisao)

`$PY <skill>/scripts/pipeline.py "<projeto>" --album "<Album>" --title "<Titulo>" --auto --resolution 4k --fps 60`
Usa a heuristica de `auto_plan.py`. Indicado quando o usuario pedir explicitamente execucao sem
intervencao; ainda assim abra as folhas de QA no final e reporte problemas visiveis. Gera os dois
formatos (YouTube e Reels). Nesse modo os videos saem sem lettering (nao ha como perguntar os
textos); ofereca adiciona-lo depois.

## Ajustes de estilo

Tudo em `config/style.json` (ou por projeto em `edit_plan.json` > `style_overrides`):
- `look`: `cinematic_warm` (padrao, filmico), `vlog_punchy` (esportivo, mais contraste),
  `warm_punchy` (treino com tom quente, como academia de luz amarela), `natural`. Quando os
  clipes tiverem luzes diferentes, iguale com `temperature` por plano (ver `plan_schema.md`).
- LUTs (opcional): a skill traz um pacote proprio e livre (CC0) em `<skill>/luts/`, todos
  Rec709: `Creme` (interiores com luz de janela), `Dourado` (fim de tarde), `Petroleo` (externas
  com sombras azul-petroleo), `Maresia` (nublado e litoral), `Estrada` (dia, cara de pelicula) e
  `Noturno` (noite e luz pratica). Quando o usuario quiser cor de cinema, rode
  `$PY <skill>/scripts/lut_compare.py "<projeto>"`, abra `analysis/lut_compare.jpg`, sugira o LUT
  que combina com o material e deixe o usuario escolher. Grave em `style_overrides`:
  `"lut": "<nome>"`, `"lut_strength": 0.8`, `"look": "natural"`. LUTs do proprio usuario ficam
  em `lut_dir` e tem prioridade sobre o pacote com o mesmo nome; siga o `README.md`.
- `output.aspect` (1.7778 = 16:9 cheio, sem barras; 2.39 so a pedido), `output.resolution` (`auto`, `3840x2160`, `1920x1080`), `output.fps`
  (`auto`, 24, 25, 30, 50, 60, 29.97, 59.94). Suporta ate 4K 60 fps; clipes de 30 fps entram em
  timeline de 60 sem alteracao de velocidade, e slow motion de 120/240 fps e ajustado para nunca
  duplicar quadros.
- `edit.target_ratio` (fracao do material bruto no corte final), `edit.max_minutes`,
  `edit.cold_open_shots`, `edit.title_shot_s`.
- `youtube.chapters` (gera `youtube_chapters.txt`), `youtube.end_screen_s` (final sem lettering).
- `reel`: formato do Reels (`resolution` 2160x3840, `fps` 60, `target_s`/`max_s`, duracao dos
  planos `shot_min_s`/`shot_max_s`).
- `audio.broll_ambient_db`, `transcription.model` (`small` padrao; `large` mais preciso e lento).

Detalhes de cada regra de edicao estao em `references/estilo.md`: linguagem de vlog
cinematografico de viagem e esporte, na linha dos canais de referencia do usuario (Andre Pilli,
Andre Sanches / Garage Training e Nick Bare), e estrutura voltada a retencao no YouTube.

## Regras importantes

- Nunca apague nem altere os videos originais; tudo e gravado na pasta do projeto.
- Lettering: so com texto escolhido pelo usuario e sempre sobre um take do contexto, nunca em
  tela preta. O render recusa cartelas sem `background` e omite titulos sem `"approved": true`.
- Antes dos formatos finais, sempre perguntar se o usuario tem observacoes ou instrucoes.
- Sempre perguntar se o video longo deve ter black bars (2.39:1) ou ser 16:9 cheio; nunca decidir
  sozinho. Padrao sugerido: 16:9 cheio, sem barras.
- Entrega padrao: versao longa para o YouTube (16:9, 3840x2160) e versao curta para Reels (9:16,
  2160x3840), as duas em 4K e no frame rate disponivel nas midias.
- Cor: use os looks de `config/style.json` para um visual estetico e agradavel nas redes: pele
  natural, brancos limpos, sem pretos esmagados nem brancos estourados.
- Falas enxutas sempre: em falas longas (8 s ou mais) o render corta silencios prolongados e
  hesitacoes ("eeeh", "hmm", "ahn") pelos tempos por palavra do Whisper (`scripts/tighten.py`),
  deixando respiros naturais (~0.3 s na frase, ~0.45 s entre frases) para a fala seguir organica.
  Cubra sequencias de jump cuts com cutaways quando ficarem visiveis; `"tighten": false` desliga no
  item e `"keep": [[a, b], ...]` define os trechos a mao. Relatorio: `tighten.py <projeto>`.
- Padrao cinematografico sempre: look `cinematic_film` (halation, grao, vinheta, rolloff),
  imagem 16:9 cheia ou 2.39:1 com barras conforme a resposta do usuario (perguntar sempre) e linguagem de filme com referencias de cinema e do Andre Pilli (ver
  `references/estilo.md` > Padrao cinematografico).
- Trechos "react" (um take longo e fixo assistindo jogo, show etc.): corte so os comentarios e os
  momentos decisivos guiando-se pela transcricao e pelo resultado real do evento (pesquise),
  `"tighten": false` nesses itens (o silencio de tensao antes do lance faz parte), punch-in
  alternado com `zoom` ~1.3 nos jump cuts e, se o usuario aprovar, placar/lance em `lower_third`
  no instante do resultado.
- Sem takes acelerados (timelapse/hyperlapse com `speed` > 1): o usuario nao gosta. Em dias
  calmos, valorize o take em tempo real com mais folga. So acelere se ele pedir. Slow motion continua valendo.
- Takes com folga (nada de cortes "sufocantes" sem motivo de energia) e nenhum resumo de
  melhores momentos: nem no inicio (o video abre direto na historia, pelo take do titulo) nem no
  final. O Reels continua com o plano mais forte nos 2 primeiros segundos.
- O video final nao leva trilha sonora: o audio e o som direto (falas em primeiro plano, ambiente
  reduzido no b-roll, slow motion mudo). Se o usuario quiser musica, ela deve vir de uma biblioteca
  licenciada fornecida por ele.
- Processos longos: 4K 60 fps exige bastante do computador. O encoder final usa a placa quando ela
  funciona (VideoToolbox, NVENC, Quick Sync, AMF) e software nos demais casos; se a placa der problema,
  defina a variavel de ambiente `TRAVEL_VLOG_ENCODER=software`. Rode em segundo plano e informe o progresso. Para iterar, use `--draft` (720p) e so depois o render final.
- Se uma etapa falhar, leia a mensagem, corrija o plano ou a configuracao e rode novamente; o cache
  evita reprocessar o que ja foi feito.
