"""Etapa 0: busca os videos diretamente no app Fotos do macOS (somente leitura).

- Seleciona videos por album e/ou intervalo de datas (Live Photos e fotos ficam de fora).
- Videos ja presentes no Mac sao vinculados por link simbolico (sem copia, sem tocar na biblioteca).
  Se houver versao editada no Fotos (corte, ajuste), ela e usada no lugar do original.
- Videos que estao apenas no iCloud ("Otimizar Armazenamento") sao baixados via osxphotos.
- Salva _photos_index.json com local (cidade/pais ja geocodificados pelo Fotos), favoritos e titulo,
  usados para nomear capitulos e priorizar planos.

Exemplos:
  python photos_import.py --list-albums
  python photos_import.py <pasta_destino> --album "Italia 2026"
  python photos_import.py <pasta_destino> --from 2026-10-01 --to 2026-10-09
"""
import argparse
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from common import log, save_json


def open_db(library):
    if sys.platform != "darwin":
        sys.exit("O app Fotos so existe no macOS. Neste sistema, informe a pasta de videos ao pipeline.py.")
    try:
        import osxphotos
    except ImportError:
        sys.exit("osxphotos nao instalado. Execute scripts/setup_mac.sh.")
    try:
        return osxphotos.PhotosDB(dbfile=library) if library else osxphotos.PhotosDB()
    except Exception as e:
        sys.exit("Nao foi possivel abrir a biblioteca do Fotos. Conceda 'Acesso Total ao Disco' ao "
                 "Terminal (ou ao app que executa o Claude) em Ajustes do Sistema > Privacidade e "
                 f"Seguranca, e tente novamente.\nDetalhe: {e}")


def place_label(p):
    pl = getattr(p, "place", None)
    if not pl:
        return None, None
    names = getattr(pl, "names", None)
    city = None
    if names:
        for field in ("city", "additional_city_info", "sub_administrative_area", "area_of_interest"):
            v = getattr(names, field, None)
            if v:
                city = v[0] if isinstance(v, (list, tuple)) else v
                break
    country = None
    if names and getattr(names, "country", None):
        country = names.country[0] if isinstance(names.country, (list, tuple)) else names.country
    return city or getattr(pl, "name", None), country


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dest", nargs="?")
    ap.add_argument("--album", action="append", help="Nome do album (pode repetir)")
    ap.add_argument("--from", dest="date_from", help="AAAA-MM-DD (inclusive)")
    ap.add_argument("--to", dest="date_to", help="AAAA-MM-DD (inclusive)")
    ap.add_argument("--favorites-only", action="store_true")
    ap.add_argument("--library", default=None, help="Caminho de outra biblioteca .photoslibrary")
    ap.add_argument("--list-albums", action="store_true")
    ap.add_argument("--no-download", action="store_true", help="Ignora videos que estao so no iCloud")
    args = ap.parse_args()

    db = open_db(args.library)
    if args.list_albums:
        for a in sorted(db.album_info, key=lambda a: a.title or ""):
            n = sum(1 for p in a.photos if p.ismovie)
            if n:
                print(f"{a.title}  ({n} videos)")
        return
    if not args.dest or not (args.album or args.date_from):
        sys.exit("Informe a pasta de destino e --album e/ou --from/--to.")

    kw = {"images": False, "movies": True}
    if args.album:
        kw["albums"] = args.album
    if args.date_from:
        kw["from_date"] = datetime.fromisoformat(args.date_from)
    if args.date_to:
        kw["to_date"] = datetime.fromisoformat(args.date_to) + timedelta(days=1)
    photos = [p for p in db.photos(**kw) if not p.hidden and (p.favorite or not args.favorites_only)]
    if not photos:
        sys.exit("Nenhum video encontrado com esses criterios.")

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    index, missing = {}, []
    for p in sorted(photos, key=lambda p: p.date):
        stem = f"{p.date.strftime('%Y%m%d_%H%M%S')}_{Path(p.original_filename).stem}"
        src = p.path_edited if p.hasadjustments and p.path_edited else p.path
        city, country = place_label(p)
        meta = {"uuid": p.uuid, "date": p.date.isoformat(), "city": city, "country": country,
                "favorite": bool(p.favorite), "title": p.title, "edited": bool(p.hasadjustments)}
        if src and Path(src).exists() and not p.ismissing:
            link = dest / f"{stem}{Path(src).suffix.lower()}"
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(src)
            index[link.name] = meta
        else:
            missing.append((p, stem, meta))

    if missing and not args.no_download:
        log(f"{len(missing)} videos estao apenas no iCloud; baixando (o app Fotos sera aberto)...")
        dl = dest / "_icloud"
        dl.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write("\n".join(p.uuid for p, _, _ in missing))
            uuid_file = f.name
        cmd = [sys.executable, "-m", "osxphotos", "export", str(dl), "--uuid-from-file", uuid_file, "--download-missing",
               "--use-photokit", "--skip-original-if-edited", "--update", "--only-movies",
               "--filename", "{created.strftime,%Y%m%d_%H%M%S}_{original_name}"]
        if args.library:
            cmd += ["--library", args.library]
        r = subprocess.run(cmd)
        if r.returncode != 0:
            log("Aviso: parte dos downloads do iCloud falhou; os videos locais seguem normalmente.")
        for p, stem, meta in missing:
            got = sorted(dl.glob(f"{stem}*"))
            if got:
                index[str(got[0].relative_to(dest))] = meta
            else:
                log(f"Nao baixado: {p.original_filename}")
    elif missing:
        log(f"{len(missing)} videos so no iCloud foram ignorados (--no-download).")

    save_json(dest / "_photos_index.json", index)
    log(f"{len(index)} videos prontos em {dest} (biblioteca do Fotos nao foi alterada).")


if __name__ == "__main__":
    main()
