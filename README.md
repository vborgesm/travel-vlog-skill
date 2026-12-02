# travel-vlog

Skill do Claude Code que edita travel vlogs cinematográficos no macOS, no Windows e no Linux: decupagem, transcrição, roteiro com capítulos, cor, lettering e render em 4K para YouTube (16:9) e Reels (9:16). A análise, a transcrição e o render rodam localmente com ffmpeg, Python e Whisper. O Claude recebe as transcrições e os quadros que abre para montar o roteiro.

## Requisitos

Claude Code, no app para desktop (aba Code) ou no terminal, git e:

| Sistema | O que é preciso |
|---|---|
| macOS | [Homebrew](https://brew.sh). Apple Silicon recomendado |
| Windows 10/11 (64 bits) | winget (já vem no Windows 11 e no "Instalador de Aplicativo" da Microsoft Store). Sem winget, o instalador usa o Scoop ou o Chocolatey, se um deles estiver instalado |
| Linux | apt, dnf, pacman ou zypper; ffmpeg com libx264 (no Fedora, pelo RPM Fusion: o instalador mostra como). Se o Python do sistema não estiver entre 3.10 e 3.13, o instalador baixa um 3.12 isolado |

## Instalação

Se já existir uma pasta `travel-vlog` em `.claude/skills`, mova-a para outro lugar antes. Os instaladores baixam o que faltar: ffmpeg, Python, bibliotecas e o Whisper. O modelo do Whisper é baixado na primeira transcrição.

**macOS**

```bash
git clone https://github.com/vborgesm/travel-vlog-skill.git ~/.claude/skills/travel-vlog
```

```bash
bash ~/.claude/skills/travel-vlog/scripts/setup_mac.sh
```

**Linux**

```bash
git clone https://github.com/vborgesm/travel-vlog-skill.git ~/.claude/skills/travel-vlog
```

```bash
bash ~/.claude/skills/travel-vlog/scripts/setup_linux.sh
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/vborgesm/travel-vlog-skill.git "$HOME\.claude\skills\travel-vlog"
```

```powershell
powershell -ExecutionPolicy Bypass -File "$HOME\.claude\skills\travel-vlog\scripts\setup_windows.ps1"
```

Reinicie o Claude depois de instalar.

## Diferenças entre os sistemas

| Recurso | macOS | Windows | Linux |
|---|---|---|---|
| Editar a partir de uma pasta | sim | sim | sim |
| Ler direto do app Fotos | sim, com Acesso Total ao Disco | não | não |
| Transcrição local | mlx-whisper (Apple Silicon) ou faster-whisper | faster-whisper | faster-whisper |
| Encoder final | VideoToolbox | NVENC, Quick Sync, AMF ou software | NVENC, Quick Sync, AMF ou software |
| Interpretador | `~/.travel-vlog-venv/bin/python` | `~\.travel-vlog-venv\Scripts\python.exe` | `~/.travel-vlog-venv/bin/python` |

A placa de vídeo só é usada se passar em um teste rápido; se não passar, o render final é feito por software, o que é mais lento. Para forçar software, defina a variável de ambiente `TRAVEL_VLOG_ENCODER=software`. A fonte do lettering depende do sistema; para usar sempre a mesma, informe o arquivo em `titles.font`, no `config/style.json`.

## Pacote de LUTs incluso (livre, CC0)

A skill traz seis LUTs próprios em [`luts/`](luts/), criados do zero para este projeto e liberados em domínio público ([CC0 1.0](luts/LICENSE)): pode usar, alterar e redistribuir, inclusive em trabalhos comerciais, sem pedir permissão nem dar crédito. São todos Rec.709 → Rec.709, cubo 33×33×33.

| LUT | Indicado para |
|---|---|
| `Creme` | Interiores com luz de janela: contraste baixo, pretos levantados, brancos cremosos |
| `Dourado` | Viagem no fim da tarde: meios-tons dourados, sombras levemente azuladas |
| `Petroleo` | Externas com cara de cinema: sombras azul-petróleo, pele quente |
| `Maresia` | Dia nublado e litoral: imagem clara e arejada, céu ciano |
| `Estrada` | Viagem de dia com cara de película: natural, pele viva |
| `Noturno` | Noite e luz prática: pretos firmes, luzes quentes, sombras frias |

Para usar, basta o nome (veja o passo 4 abaixo):

```json
{"lut": "Dourado", "lut_strength": 0.8, "look": "natural"}
```

Os arquivos são gerados por [`luts/build_luts.py`](luts/build_luts.py), a partir de parâmetros escritos à mão, sem derivar de LUTs de terceiros. Para criar uma variação, edite os parâmetros e rode o script (detalhes em [`luts/README.md`](luts/README.md)).

## Usar os seus próprios LUTs (opcional)

A skill também funciona sem LUT: a cor vem dos looks de `config/style.json`. Se você tiver LUTs seus, use assim:

1. **Escolha arquivos `.cube` 3D**, com `LUT_3D_SIZE` no cabeçalho. O vídeo chega ao LUT em Rec.709 (HDR do iPhone é convertido antes), então use LUTs feitos para Rec.709. Material gravado em log não é convertido: nesse caso, use um LUT feito para aquele log.
2. **Guarde-os fora da pasta da skill**, em `~/travel-vlog-luts`. Para usar outra pasta, mude `lut_dir` em `config/style.json`.
   ```bash
   mkdir ~/travel-vlog-luts
   ```
3. **Compare (opcional).** Depois da análise do projeto, gere `analysis/lut_compare.jpg`, com cada LUT (os seus e os do pacote) aplicado a quadros do seu vídeo. `--variant texto` filtra pelo nome do arquivo.
   ```bash
   ~/.travel-vlog-venv/bin/python ~/.claude/skills/travel-vlog/scripts/lut_compare.py "<pasta do projeto>"
   ```
   No Windows: `& "$HOME\.travel-vlog-venv\Scripts\python.exe" "$HOME\.claude\skills\travel-vlog\scripts\lut_compare.py" "<pasta do projeto>"`.
4. **Ative o LUT.** Peça ao Claude ("use o meu LUT `meu-lut` neste vídeo") ou edite você mesmo:

   | Onde | Vale para |
   |---|---|
   | `style_overrides` em `edit_plan.json` e em `reel_plan.json` | só aquele projeto |
   | `config/style.json` | todos os projetos |

   ```json
   {"lut": "meu-lut", "lut_strength": 0.8, "look": "natural"}
   ```

   - `lut`: nome do arquivo, com ou sem `.cube`. A skill procura primeiro em `lut_dir` e depois no pacote incluso (`luts/`); um arquivo seu com o mesmo nome tem prioridade.
   - `lut_file`: caminho completo do arquivo (no Windows, use barras normais: `C:/luts/meu-lut.cube`). Se preenchido, tem prioridade sobre `lut`.
   - `lut_strength`: intensidade, de 0 a 1.
   - `look`: é somado por cima do LUT. `natural` interfere pouco; `cinematic_film` acrescenta contraste, halation, vinheta e grão.
5. **Confira numa prévia** (`--draft`). O log mostra `LUT: <arquivo>`, com a intensidade no fim do nome quando ela é menor que 1 (ex.: `meu-lut_80.cube`). Se o arquivo não for encontrado, ele avisa e o render segue sem LUT.

Para desativar, use `"lut": null` e `"lut_file": null`. Se trocar o conteúdo de um `.cube`, mude também o nome do arquivo, porque os resultados ficam em cache.

Verifique a licença dos LUTs que usar. O `.gitignore` bloqueia arquivos `.cube` fora de `luts/` para que LUTs seus não sejam publicados por engano.

## Uso

> Edite um vlog para o YouTube com os vídeos da pasta Lisboa-Dia-1

A skill pergunta o lettering e as black bars, mostra uma prévia e pede observações antes do render final.

## Estrutura

- `SKILL.md`: fluxo e regras que o Claude segue
- `config/style.json`: parâmetros de cor, áudio, edição e saída
- `references/`: linguagem visual, roteiro e formato do plano de edição
- `scripts/`: pipeline de análise, transcrição e render
- `tests/smoke.py`: teste de ponta a ponta com vídeos sintéticos
