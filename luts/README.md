# Pacote de LUTs da skill travel-vlog

Seis LUTs 3D (`.cube`, 33×33×33), Rec.709 → Rec.709, criados do zero para esta skill. Licença: [CC0 1.0](LICENSE), domínio público. Pode usar, alterar e redistribuir, inclusive em trabalhos comerciais, sem pedir permissão nem dar crédito.

| Arquivo | Visual | Indicado para |
|---|---|---|
| `Creme.cube` | Contraste baixo, pretos levantados, brancos cremosos, saturação contida | Interiores com luz de janela, entrevistas, casa |
| `Dourado.cube` | Meios-tons dourados, sombras levemente azuladas | Viagem no fim da tarde, natureza, comida |
| `Petroleo.cube` | Sombras azul-petróleo, pele quente, contraste moderado | Externas com cara de cinema, cidade |
| `Maresia.cube` | Imagem clara e arejada, realces menta, céu ciano | Dias nublados, litoral, viagem calma |
| `Estrada.cube` | Curva em S suave, sombra levemente verde, pele viva | Viagem de dia com cara de película |
| `Noturno.cube` | Pretos firmes, luzes quentes, sombras frias | Noite, restaurantes, luz prática |

## Uso

Na skill, informe só o nome, sem `.cube`: `{"lut": "Maresia", "lut_strength": 0.8, "look": "natural"}`. Em 80% a cor costuma ficar mais natural que em 100%. Instruções completas no [README principal](../README.md#pacote-de-luts-incluso-livre-cc0).

Fora da skill, os arquivos funcionam em qualquer editor que aceite `.cube`, como DaVinci Resolve, Premiere Pro, Final Cut Pro e o filtro `lut3d` do ffmpeg. Aplique depois da correção de exposição e balanço de branco, sobre material em Rec.709. Material em log precisa ser convertido para Rec.709 antes.

## Como são feitos

`build_luts.py` calcula cada LUT a partir de parâmetros escritos à mão:

- curva de tom (pretos, contraste e compressão dos realces);
- balanço de branco;
- tonalização de sombras, meios-tons e realces;
- saturação e ajustes por matiz, com a pele protegida.

Nenhum LUT de terceiros é lido ou usado como base.

Para criar uma variação, copie um item do dicionário `LUTS`, mude os parâmetros e rode o script. Ele grava os `.cube` na própria pasta e precisa de numpy, que o instalador da skill já traz.

```bash
~/.travel-vlog-venv/bin/python luts/build_luts.py
```

Se mudar um LUT que já foi usado, troque também o nome do arquivo, porque o render guarda resultados em cache pelo nome.
