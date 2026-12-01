# Formato do edit_plan.json

```json
{
  "title": "Italia 2026",
  "style_overrides": {"look": "cinematic_warm"},
  "timeline": [ ...itens em ordem de exibicao... ]
}
```

Tempos sempre em segundos do arquivo de origem (`in`/`out`). A duracao na tela e
`(out - in) / speed`. `draft_plan.json` traz ainda `lettering_slots` (sugestoes de pontos de
lettering para perguntar ao usuario); esse campo e ignorado pelo render.

## Item `shot` (b-roll, gancho, take do titulo, plano de estabelecimento)

```json
{"type": "shot", "role": "establishing", "source": "c012s2", "clip": "c012",
 "in": 14.2, "out": 18.0, "speed": 1.0, "audio": "ambient",
 "stabilize": false, "fade_in": 0.0, "fade_out": 0.0,
 "chapter": "Roma",
 "title": {"text": "Roma", "subtext": "Dia 1 - 01 OUT 2026", "position": "center", "approved": true}}
```

- `audio`: `ambient` (som direto reduzido), `full` (volume cheio), `mute`.
- `speed`: 1.0 normal; clipes `slowmo` (120/240 fps) ficam bonitos entre 0.3 e 0.5. Nao use `speed` > 1
  (timelapse) sem pedido do usuario.
- `chapter`: opcional; marca o inicio de um capitulo do YouTube (gera `output/youtube_chapters.txt`).
- `title`: lettering opcional sobre a propria imagem, com fade.
  - `position`: `center` (titulo/capitulo) ou `lower_third` (legenda informativa menor).
  - `start` / `end`: opcionais, em segundos dentro do plano (padrao 0.6 e 0.6 + 3.5). No gancho
    do Reels use `start` ~0.1 para o texto aparecer de imediato.
  - `approved`: precisa ser `true`, gravado so depois que o usuario escolheu o texto. Sem isso o
    render omite o lettering.
- `stabilize`: true aplica estabilizacao em 2 passos (use so quando o tremor for visivel).
- `tighten` / `keep` (itens `talk`): por padrao, falas de 8 s ou mais tem silencios longos e
  hesitacoes cortados automaticamente (`scripts/tighten.py`, parametros `edit.tighten_*` no
  style.json). `"tighten": false` mantem a fala intacta; `"keep": [[a, b], ...]` (segundos
  absolutos do clipe) define os trechos a mao. Com enxugamento, o `at` dos cutaways continua em
  tempo do clipe (relativo ao `in`) e o render converte para o tempo enxugado.
- `crop_y`: opcional (0 a 1, padrao 0.5); posicao vertical do recorte quando o plano e mais alto
  que o quadro de saida (ex.: 4:3 em 16:9). Use ~0.2 a 0.3 quando os rostos estao no alto do quadro.
  Tambem vale dentro de `cutaways`.
- `zoom`: opcional (padrao 1.0); aproxima o plano (punch-in), ex.: 1.3. Use alternado em jump cuts
  de um mesmo take fixo (react, falas longas) para variar o enquadramento; `crop_x`/`crop_y` apontam
  o recorte para o assunto. Acima de ~1.4 o material 4K comeca a perder nitidez.
- `rotate`: opcional (90, 180 ou 270, sentido horario); gira o plano depois da rotacao automatica,
  para clipes com orientacao errada (camera de cabeca para baixo ou de lado, ex.: POV dentro da mochila).
  Confira o resultado num quadro antes do render. Tambem vale dentro de `cutaways`.
- `crop_x`: opcional (0 a 1, padrao 0.5); no Reels, posicao horizontal do recorte 9:16 de um
  plano horizontal (0 = esquerda, 1 = direita). Tambem vale dentro de `cutaways`. Sem `crop_x` e
  com `analysis/subject_track.json`, o render usa a posicao mediana da pessoa-foco no trecho.
  Como lista `[inicio, fim]` (ex.: `[0.0, 1.0]`) faz um pan suave do recorte durante o plano:
  use para panoramas e planos abertos no Reels, que perderiam o espaco num recorte fixo.

- `temperature`: opcional, balanco de branco do plano em Kelvin (abaixo de 6500 aquece, acima
  esfria). Use para igualar clipes gravados sob luzes diferentes antes do look (ex.: luz do dia
  fria 4500-5500 para combinar com uma academia de luz amarela). Confira medindo R/B dos quadros
  da previa: blocos de um mesmo video devem ficar proximos.

## Item `still` (foto em movimento)

```json
{"type": "still", "role": "closing", "path": "photos/IMG_0699.jpeg", "duration": 3.5,
 "zoom": [1.0, 1.15], "focus": [0.5, 0.3], "temperature": null, "title": null}
```

- `path`: relativo ao projeto (exporte as fotos do album para `photos/`; HEIC sai como JPEG).
- `zoom`: aproximacao inicial e final (zoom lento com easing; `[1.15, 1.0]` afasta).
- `focus`: ponto (x, y de 0 a 1) para onde o zoom converge, ex.: o letreiro ou o rosto.
- Preenche o quadro (recorte), recebe o mesmo look, lettering e fades dos outros planos, sem audio.

## Item `black` (tela preta curta, sem texto)

```json
{"type": "black", "role": "closing", "duration": 0.8}
```

Finalizacao seca pedida pelo usuario. Nunca leva lettering (texto so vai sobre takes).

## Reels (`reel_plan.json`)

Mesmo formato, com `"format": "reel"` no topo. Renderize com `render.py <projeto> --format reel`
(9:16, 2160x3840, 60 fps; saida `output/<titulo>_reel.mp4`). Itens `chapter` sao ignorados.

## Item `talk` (fala para a camera)

```json
{"type": "talk", "source": "c020t1", "clip": "c020", "in": 3.1, "out": 21.4,
 "audio": "full", "fade_in": 0, "fade_out": 0, "title": null,
 "cutaways": [{"clip": "c021", "in": 5.0, "out": 8.0, "speed": 1.0, "at": 6.0}]}
```

- `cutaways`: b-roll exibido por cima da fala sem cortar o audio (L-cut). `at` e o instante,
  dentro da fala, em que a imagem entra; ela dura `(out - in) / speed`.
- Aceita `chapter` e `title` como o `shot`.

## Item `card` (lettering sobre um take)

Atalho para um lettering com take proprio. `background` e obrigatorio: cartela em tela preta e
recusada pelo render.

```json
{"type": "card", "text": "Italia 2026", "subtext": "01 OUT - 08 OUT 2026", "approved": true,
 "background": {"clip": "c004", "in": 2.0, "out": 6.5, "audio": "ambient"},
 "fade_in": 0.0, "fade_out": 0.0}
```

## Transicoes

Cortes secos sao o padrao. Entre capitulos, corte no movimento ou mergulho curto no preto: use
`fade_out` no ultimo item de um capitulo e `fade_in` no primeiro do seguinte (0.3 a 0.4 s). O
ultimo item do video deve ter `fade_out` de 1.5 a 2.5 s.
