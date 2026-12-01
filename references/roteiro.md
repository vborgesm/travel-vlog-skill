# Como o Claude monta o roteiro

Objetivo: transformar a decupagem tecnica em uma historia que prenda o espectador do YouTube do
primeiro ao ultimo segundo. O rascunho (`draft_plan.json`) ja respeita qualidade tecnica e
cronologia; o trabalho aqui e editorial. A linguagem de referencia esta em `estilo.md`.

## Estrutura para retencao no YouTube

| Bloco | Tempo na tela | Funcao |
|---|---|---|
| Abertura | 0 a ~10 s | Take do titulo: plano aberto e bonito do lugar (com o lettering, se houver). Sem saudacao, sem vinheta e sem montagem-resumo. |
| Primeira fala | logo depois | A historia comeca direto: a primeira fala/acao do dia ja prende pela curiosidade. |
| Capitulos | corpo | Um capitulo por dia ou lugar, cada um com mini arco: chegada -> acao -> respiro. |
| Pico | ~2/3 do video | O melhor momento da viagem (conquista, vista, emocao), nao no final. |
| Encerramento | ultimos 15 a 20 s | Momento contemplativo, sem lettering, deixando espaco para a tela final. |

Preferencia do usuario: o video NAO abre com resumo/montagem de melhores momentos (nem fala-teaser
tirada do fim do video). Ele comeca direto pela historia, a partir do take do titulo. O final
tambem nunca repete uma montagem de "melhores momentos": ele fecha a historia com o ultimo acontecimento real da viagem (despedida,
estrada, chegada) e planos de respiro longos.

Referencias de mercado (vidIQ, Subscribr e similares) tratam 60% ou mais de retencao aos 30 s como
bom resultado. Queda forte nos primeiros 30 s indica gancho fraco; queda gradual no meio indica
ritmo lento ou falta de recompensa.

## Ordem de trabalho

1. Entenda a viagem: capitulos em `manifest.json` (data, GPS, clipes) e falas em `talks.json`.
2. Percorra as folhas de contato capitulo a capitulo. Para cada capitulo anote:
   - o lugar (reconhecido pelas imagens; o GPS ajuda a confirmar cidade/regiao);
   - o melhor plano aberto (estabelecimento), os melhores detalhes, os planos de acao (caminhada,
     treino, estrada) e os momentos do casal;
   - planos repetidos ou quase iguais (fique so com o melhor).
3. Abertura sem resumo: nada de montagem de melhores momentos nem fala-teaser do fim do video
   (preferencia do usuario). O video comeca no take do titulo e segue em ordem para a historia;
   o interesse dos primeiros segundos vem de um plano bonito e da primeira fala ja com conteudo.
4. Take do titulo: plano aberto, estavel, de 4 a 5 s, abrindo o video. E aqui, e nunca em tela
   preta, que entra o lettering do titulo (ver "Lettering" abaixo).
5. Monte cada capitulo:
   - abra com plano de estabelecimento de 4.5 a 6 s; marque `"chapter": "<nome>"` nesse item para
     gerar os capitulos do YouTube;
   - progressao aberto -> medio -> detalhe; nunca dois planos seguidos do mesmo clipe ou com o
     mesmo enquadramento;
   - takes com folga, sem cortes "sufocantes": b-roll de acao (caminhada, estrada, treino) com
     3 a 4.5 s, contemplacao e paisagem com 4.5 a 7 s, momentos com pessoas pelo tempo que o gesto
     pede. Cortes de 1 a 2.5 s so no Reels ou numa sequencia curta em que a energia justifique
     (largada, chegada, subida final), nunca como ritmo padrao do capitulo;
   - a variedade vem da troca de enquadramento, angulo e assunto entre um plano e o seguinte, nao
     de encurtar os planos;
   - intercale falas com 2 a 4 planos de b-roll; o "ar" das falas (silencios longos, "eeeh", "hmm")
     sai automaticamente no render (tighten.py), mantendo respiros naturais. Ritmo organico vem antes
     de economia de segundos: nao corte respiracoes curtas nem pausas de efeito;
   - em falas acima de ~8 s, coloque cutaways que ilustrem o que esta sendo dito;
   - corte no movimento (pe que pisa, braco que passa) para a transicao ficar fluida;
   - slow motion so em momentos-chave, nunca em sequencia longa;
   - feche o capitulo com respiro (paisagem, caminhada de costas) e, quando houver fala, um gancho
     para o proximo ("amanha a gente sobe o morro...").
6. Gancho intermediario: a cada 2 a 3 min, uma fala ou plano que prometa o que vem a seguir.
7. Pico: posicione o momento mais forte por volta de 2/3 do video.
8. Encerramento: o ultimo momento real da viagem (sem montagem-resumo), terminando em planos de
   respiro longos com fade. Os ultimos 15 a 20 s ficam sem lettering e sem informacao importante
   (espaco dos elementos da tela final do YouTube).
9. Ritmo e duracao: sem limite, mas corte tudo o que nao acrescenta. Alvo inicial entre 25% e 40%
   do material bruto aproveitavel; para material curto, 2 a 4 min rendem mais que 8 min arrastados.

## Lettering: sempre perguntar ao usuario

O Claude nunca decide sozinho o texto de um lettering. Antes do render final:

1. Liste os pontos de lettering do plano: titulo do video, aberturas de capitulo e, se fizer
   sentido, legendas informativas (`lower_third`: lugar, distancia, altitude, horario).
   `draft_plan.json` traz sugestoes em `lettering_slots`.
2. Para cada ponto informe o contexto (ex.: "Abertura do dia 2, estrada de terra, take c022s1")
   e uma sugestao, e pergunte com AskUserQuestion qual texto o usuario quer (a sugestao vira uma
   opcao; o usuario pode digitar outro texto em "Other" ou pedir para nao ter lettering ali).
3. So depois grave o texto no item com `"approved": true` no `title`. Titulos sem aprovacao sao
   omitidos pelo render.
4. O lettering vai sempre por cima de um take do proprio contexto (o plano de abertura daquele
   capitulo, ou um plano aberto do lugar para o titulo). Tela preta com texto nao e permitida.

A previa `--draft` pode ser renderizada antes das respostas; ela sai sem lettering.

## Video focado em uma pessoa

Com `subject_track.json` (ver SKILL.md > Foco em uma pessoa):
- Todo plano de b-roll mostra a pessoa-foco; planos so com outras pessoas ficam para contexto
  (abertura, take do titulo) e nunca dominam um bloco.
- Organize os blocos pelo que ela faz (estacoes de treino, atividades, lugares).
- Prefira os trechos em que ela aparece maior no quadro (`peak`/`frac` alto) e descarte planos em
  que ela e so um ponto ao fundo, salvo como plano de estabelecimento.
- Selfies dela (rosto proximo) funcionam como abertura de bloco ou fechamento, mesmo sem fala.

## Reels do Instagram (reel_plan.json)

Toda edicao gera tambem um Reels vertical 9:16, 4K 60 fps, mais curto e dinamico. Parta de
`draft_reel_plan.json` e escreva `reel_plan.json` (mesmo formato do `edit_plan.json`, com
`"format": "reel"`).

- Duracao: 20 a 45 s (alvo ~30 s). Sem capitulos, sem tela final.
- Gancho nos 2 primeiros segundos: o plano mais forte ou uma fala curta e marcante. Nada de
  abertura lenta.
- Aqui o ritmo rapido e desejado: planos de 1 a 2.5 s, cortes no movimento, poucas pausas.
- Prefira planos verticais (preenchem o quadro sem recorte) e planos horizontais cujo assunto
  caiba numa faixa vertical; use `crop_x` (0 a 1) para centralizar o recorte no assunto.
- Mostre a viagem inteira em ordem, com os destaques de cada dia.
- Final seco, sem fade longo, que emende bem no primeiro plano (loop).
- Lettering tambem so com texto escolhido pelo usuario, curto, centralizado ou a ~62% da altura;
  nunca nos 14% superiores nem nos 35% inferiores (interface do Instagram).
- Falas so se forem curtas e entendiveis sem contexto.

## Antes de gerar os formatos finais

Depois da previa e dos textos de lettering, e antes de renderizar as versoes finais, pergunte
sempre ao usuario se ele tem alguma observacao ou instrucao (ritmo, trechos a incluir ou tirar,
musica, cor, duracao do Reels). So renderize depois da resposta e aplique o que ele pedir.

## Checagens antes de renderizar

- Todo `clip` existe em `manifest.json`; `in < out`; `out` nao passa da duracao do clipe.
- Sem montagem-resumo nem fala-teaser no inicio; nenhuma cartela preta.
- Cutaways nao cobrem os 2 primeiros segundos da fala (o publico precisa ver quem fala).
- Lettering aprovado pelo usuario, curto (ate ~20 caracteres no principal) e sobre um take.
- Pelo menos 3 itens com `chapter`, cada capitulo com 10 s ou mais (regra do YouTube).
- Nenhuma fala cortada no meio da frase: use os limites de `talks.json` ou o texto de
  `transcripts.json` para achar a pausa.
- Ultimos 15 s sem lettering e sem montagem-resumo.
- Nenhuma sequencia longa de planos abaixo de 3 s sem motivo de energia.
- `reel_plan.json` com 20 a 45 s e gancho nos 2 primeiros segundos.
