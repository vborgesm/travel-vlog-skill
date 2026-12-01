# Linguagem visual

Referencias indicadas pelo usuario: Andre Pilli (https://www.youtube.com/@andrepilli),
Andre Sanches / Garage Training (https://www.youtube.com/@GarageTraining) e Nick Bare
(https://www.youtube.com/@nickbarefitness). Sao canais de vlog cinematografico de rotina,
viagem e esporte (corrida, HYROX, treino hibrido). As regras abaixo traduzem a linguagem desse
genero em parametros objetivos. Nao atribua a um canal especifico uma tecnica que nao foi
observada nele; se o usuario indicar um video de referencia, use-o para calibrar ritmo e look.

## Caracteristicas do genero que guiam a edicao

- Abertura direto na historia, sem vinheta, sem "fala, galera" e sem resumo de melhores momentos.
- Narrativa conduzida por falas para a camera (selfie andando, comentarios no caminho), cobertas
  por b-roll que mostra o que esta sendo dito.
- Muito b-roll de acao com cortes no movimento: passos, estrada, respiracao, equipamento, mao no
  relogio. Takes com folga (3 a 4.5 s em acao, 4.5 a 7 s em paisagem); cortes rapidos ficam para
  o Reels.
- Variedade de escala: plano geral do lugar -> medio das pessoas -> detalhe (textura, objeto).
- Slow motion pontual para enfatizar um momento, voltando a velocidade normal logo depois.
- Lettering minimalista: sans serif em caixa alta, espacada, pequena, branca, sobre a imagem
  (titulo, capitulo e legendas informativas como lugar, distancia ou horario).
- Cor consistente e quente em viagem/natureza; mais contraste e nitidez em treino.
- Som direto valorizado (passos, vento, respiracao, risadas) e falas sempre inteligiveis.

## Padrao cinematografico (sempre)

Pedido do usuario: todo video deve ficar o mais estetico e cinematografico possivel, buscando
referencias em filmes e obras renomadas e, principalmente, no conteudo do Andre Pilli
(https://www.youtube.com/@andrepilli), referencia brasileira de imagem cinematografica no dia a dia
cuja ideia central e "faca um filme, nao um video". Antes de montar,
pense cada dia como uma sequencia de filme: abertura, desenvolvimento e fechamento com imagem.

Referencias de cinema e o que tirar de cada uma (use a que combina com o dia):
- Lost in Translation (Sofia Coppola, fot. Lance Acord): cidade grande vista da janela do hotel,
  solidao de viagem, luz pratica suave a noite -> planos parados de janela/cidade com 5 a 7 s.
- Her (Spike Jonze, fot. Hoyte van Hoytema): escritorio e cidade em paleta quente e suave, pouca
  saturacao nos azuis -> dias de trabalho/escritorio com grade quente e limpo.
- Roma (Alfonso Cuaron) e Sicario (fot. Roger Deakins): Cidade do Mexico e paisagem mexicana com
  planos gerais longos, panoramicas lentas e silhuetas contra o ceu -> estabelecimento amplo e calmo,
  silhuetas no fim de tarde.
- In the Mood for Love (Wong Kar-wai, fot. Christopher Doyle): enquadrar atraves de portas, vidros e
  reflexos, luz quente pratica -> preferir takes com moldura natural e reflexo.
- A Vida Secreta de Walter Mitty (Ben Stiller, fot. Stuart Dryburgh): simetria, corredores e
  escritorio contrastando com o mundo la fora -> transicao rotina -> aventura.

Regras que traduzem essas referencias:
- Black bars: pergunte sempre ao usuario (passo 4 do SKILL.md). Padrao: 16:9 cheio (3840x2160),
  sem barras, com o visual de cinema vindo da cor, luz, grao, composicao e ritmo. Se ele escolher
  barras: `style_overrides.output.aspect = 2.39` (ajuste `crop_y` em material 4:3).
- Look `cinematic_film`: pretos levemente
  levantados, rolloff suave nos realces, halation discreta nas luzes, vinheta suave e grao fino.
  Pele sempre natural; ajuste `temperature` por plano para casar clipes.
- Planos de respiro longos (5 a 7 s) e parados; corte no movimento; J/L cuts (o som do proximo plano
  entra antes, a fala continua sobre o b-roll) para fluidez de filme.
- Composicao: simetria, linhas de fuga, moldura natural, silhuetas e luz pratica (janelas, lampadas,
  telas). Priorize esses takes na escolha.
- Detalhes como insertos de cinema: cafe, teclado, relogio, passos, comida; 3 a 4.5 s cada.
- Abertura direto na historia (sem resumo) e fechamento contemplativo com fade longo.

## Imagem

- Formato 16:9 cheio sem barras (padrao) ou 2.39:1 com barras, conforme a resposta do usuario.
- Look padrao `cinematic_film` (ver "Padrao cinematografico").
- Conversao automatica do HDR (HLG/Dolby Vision) do iPhone para SDR Rec.709 antes do grading,
  evitando imagem lavada ou estourada nas plataformas.
- Look `cinematic_warm` (viagem, natureza, familia): realces quentes, sombras levemente frias,
  pretos levantados, saturacao contida, vinheta suave e grao fino.
- Look `vlog_punchy` (treino, prova, corrida): mais contraste e nitidez, tons levemente frios.
- Videos verticais entram centralizados sobre o proprio plano desfocado, sem distorcer.

## Montagem

- Sem resumo no inicio: o video abre no take do titulo (nunca tela preta) e segue a historia. O
  final tambem fecha a historia, sem montagem de melhores momentos.
- Capitulos por dia/local, marcados com `chapter` para virar capitulos do YouTube.
- Cortes secos dentro do capitulo; entre capitulos, corte seco no movimento ou mergulho curto
  no preto (0.3 a 0.4 s). Fade longo apenas no final.
- Falas conduzem a narrativa; o b-roll ilustra e da respiro (L-cuts via cutaways).
- Slow motion do iPhone (120/240 fps) a 40% da velocidade, sem audio.

## Formatos de entrega

- YouTube: 3840x2160 no frame rate das midias, versao longa com capitulos. Imagem 16:9
  cheia, sem barras pretas (padrao). Material 4:3 (DJI, GoPro) e recortado ao centro; ajuste
  `crop_y` por plano so se um rosto ficar cortado.
- Reels do Instagram: 2160x3840 (9:16) no frame rate das midias, tela cheia, ritmo rapido. Planos
  horizontais sao recortados no centro (ajustavel por `crop_x`); verticais entram inteiros.

## Lettering

- Sempre com texto aprovado pelo usuario (ver `roteiro.md`) e sempre sobre um take do contexto.
- `center`: titulo do video e titulo de capitulo, 3 a 4 s com fade.
- `lower_third`: legenda informativa menor no terco inferior da imagem.
- Ate ~20 caracteres no texto principal; subtitulo curto (data, dia, lugar).

## Som

- Som direto valorizado: falas em volume cheio com reducao leve de ruido; ambiente do b-roll a
  -10 dB; fades curtos em todos os cortes para evitar estalos.
- Normalizacao final em -14 LUFS (padrao do YouTube).
- O genero costuma usar trilha musical; ela so entra se o usuario fornecer musica licenciada.

## Dicas de captacao com o iPhone que melhoram o resultado automatico

- Grave 2 a 3 s antes e depois de cada acao.
- Em cada lugar, capture um plano aberto parado (5 s+), planos medios e 3 a 4 detalhes.
- Grave falas curtas no caminho anunciando o que vem ("agora a gente vai subir..."): viram ganchos.
- Use o modo Cinematografico ou slow motion para momentos especiais, nao para tudo.
- Mantenha a Localizacao ativada na Camera: o GPS organiza os capitulos.
- Para falas, aproxime o iPhone (ou use microfone sem fio): audio limpo pesa mais que imagem.
