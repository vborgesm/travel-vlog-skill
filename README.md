# travel-vlog

Skill do Claude Code que edita travel vlogs cinematográficos no Mac: decupagem, transcrição, roteiro com capítulos, cor, lettering e render em 4K para YouTube (16:9) e Reels (9:16). A análise, a transcrição e o render rodam localmente com ffmpeg, Python e Whisper. O Claude recebe as transcrições e os quadros que abre para montar o roteiro.

## Requisitos

- macOS (Apple Silicon recomendado) e [Homebrew](https://brew.sh)
- Claude Code, no app para desktop (aba Code) ou no terminal

## Instalação

Se já existir uma pasta `~/.claude/skills/travel-vlog`, mova-a para outro lugar antes.

```bash
git clone https://github.com/vborgesm/travel-vlog-skill.git ~/.claude/skills/travel-vlog
```

```bash
bash ~/.claude/skills/travel-vlog/scripts/setup_mac.sh
```

Reinicie o Claude. Para ler vídeos do app Fotos, dê Acesso Total ao Disco ao app que executa o Claude.

## Usar os seus próprios LUTs (opcional)

A skill funciona sem LUT: a cor vem dos looks de `config/style.json`. Nenhum LUT acompanha o repositório. Se você tiver os seus, use assim:

1. **Escolha arquivos `.cube` 3D**, com `LUT_3D_SIZE` no cabeçalho. O vídeo chega ao LUT em Rec.709 (HDR do iPhone é convertido antes), então use LUTs feitos para Rec.709. Material gravado em log não é convertido: nesse caso, use um LUT feito para aquele log.
2. **Guarde-os fora da pasta da skill**, em `~/Movies/travel-vlog-luts`. Para usar outra pasta, mude `lut_dir` em `config/style.json`.
   ```bash
   mkdir -p ~/Movies/travel-vlog-luts
   ```
3. **Compare (opcional).** Depois da análise do projeto, gere `analysis/lut_compare.jpg`, com cada LUT aplicado a quadros do seu vídeo. `--variant texto` filtra pelo nome do arquivo.
   ```bash
   ~/.travel-vlog-venv/bin/python ~/.claude/skills/travel-vlog/scripts/lut_compare.py "<pasta do projeto>"
   ```
4. **Ative o LUT.** Peça ao Claude ("use o meu LUT `meu-lut` neste vídeo") ou edite você mesmo:

   | Onde | Vale para |
   |---|---|
   | `style_overrides` em `edit_plan.json` e em `reel_plan.json` | só aquele projeto |
   | `config/style.json` | todos os projetos |

   ```json
   {"lut": "meu-lut", "lut_strength": 0.8, "look": "natural"}
   ```

   - `lut`: nome do arquivo em `lut_dir`, com ou sem `.cube`.
   - `lut_file`: caminho completo do arquivo. Se preenchido, tem prioridade sobre `lut`.
   - `lut_strength`: intensidade, de 0 a 1.
   - `look`: é somado por cima do LUT. `natural` interfere pouco; `cinematic_film` acrescenta contraste, halation, vinheta e grão.
5. **Confira numa prévia** (`--draft`). O log mostra `LUT: <arquivo>`, com a intensidade no fim do nome quando ela é menor que 1 (ex.: `meu-lut_80.cube`). Se o arquivo não for encontrado, ele avisa e o render segue sem LUT.

Para desativar, use `"lut": null` e `"lut_file": null`. Se trocar o conteúdo de um `.cube`, mude também o nome do arquivo, porque os resultados ficam em cache.

Verifique a licença dos LUTs que usar. O `.gitignore` bloqueia arquivos `.cube` para que não sejam publicados por engano.

## Uso

> Edite um vlog para o YouTube com os vídeos da pasta ~/Movies/Travel Vlogs/Lisboa-Dia-1

A skill pergunta o lettering e as black bars, mostra uma prévia e pede observações antes do render final.

## Estrutura

- `SKILL.md`: fluxo e regras que o Claude segue
- `config/style.json`: parâmetros de cor, áudio, edição e saída
- `references/`: linguagem visual, roteiro e formato do plano de edição
- `scripts/`: pipeline de análise, transcrição e render
