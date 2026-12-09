"""Numeração dos clipes dentro de uma pasta de trabalho.

Regras (definidas com o usuário):

* Um clipe é qualquer arquivo ``<número>.mp4`` na raiz da pasta (ex.: ``01.mp4``).
* O próximo número é ``maior número existente + 1``, começando em 1.
* Os nomes usam pelo menos 2 dígitos (``01``, ``02`` ... ``10``) para que o
  Explorer do Windows ordene corretamente; a ordenação interna é sempre numérica.
* Salvar com um número que já existe **insere** o clipe: o existente e os que
  vêm logo depois dele (sequência contínua) são empurrados +1.
* "Buracos" (ex.: 1, 2, 3, 5) podem ser corrigidos por ``renumber``.

Este módulo não depende de interface gráfica, por isso é coberto por testes.
"""

from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

CLIP_EXT = ".mp4"
_CLIP_RE = re.compile(r"^(\d+)\.mp4$", re.IGNORECASE)
MIN_DIGITS = 2


@dataclass(frozen=True)
class Clip:
    number: int
    path: Path


def clip_filename(number: int) -> str:
    """Nome de arquivo para o número dado (``3`` -> ``03.mp4``)."""
    if number < 1:
        raise ValueError("O número do clipe deve ser 1 ou maior.")
    return f"{number:0{MIN_DIGITS}d}{CLIP_EXT}"


def list_clips(folder: Path | str) -> list[Clip]:
    """Clipes da pasta em ordem numérica (ignora subpastas e outros arquivos)."""
    folder = Path(folder)
    clips: list[Clip] = []
    if not folder.is_dir():
        return clips
    for entry in folder.iterdir():
        if not entry.is_file():
            continue
        m = _CLIP_RE.match(entry.name)
        if m and int(m.group(1)) >= 1:
            clips.append(Clip(int(m.group(1)), entry))
    clips.sort(key=lambda c: (c.number, c.path.name))
    return clips


def next_number(folder: Path | str) -> int:
    clips = list_clips(folder)
    return clips[-1].number + 1 if clips else 1


def has_gaps(folder: Path | str) -> bool:
    """True se a numeração não for exatamente 1, 2, 3, ... n (ou houver duplicados)."""
    numbers = [c.number for c in list_clips(folder)]
    return numbers != list(range(1, len(numbers) + 1))


def renumber_plan(folder: Path | str) -> list[tuple[Path, Path]]:
    """Lista (origem, destino) para deixar a numeração 1..n. Só inclui o que muda."""
    folder = Path(folder)
    plan = []
    for i, clip in enumerate(list_clips(folder), start=1):
        target = folder / clip_filename(i)
        if clip.path.name != target.name:
            plan.append((clip.path, target))
    return plan


def _apply_renames(plan: list[tuple[Path, Path]]) -> None:
    """Renomeia em duas etapas (nome temporário -> final) para nunca colidir."""
    staged = []
    tag = uuid.uuid4().hex[:8]
    for src, dst in plan:
        tmp = src.with_name(f".renomeando-{tag}-{src.name}")
        os.replace(src, tmp)
        staged.append((tmp, dst))
    for tmp, dst in staged:
        if dst.exists():  # proteção extra: nunca sobrescrever
            raise FileExistsError(f"Destino já existe: {dst}")
        os.replace(tmp, dst)


def renumber(folder: Path | str) -> list[tuple[Path, Path]]:
    """Renumera os clipes para 1..n mantendo a ordem. Retorna o que foi renomeado."""
    plan = renumber_plan(folder)
    if plan:
        _apply_renames(plan)
    return plan


def shift_plan(folder: Path | str, number: int) -> list[tuple[Path, Path]]:
    """Renomeações necessárias para liberar ``number``.

    Empurra +1 o clipe ``number`` e os que vêm em sequência contínua depois dele
    (com 1,2,3,4,6 e inserção no 3: 3->4, 4->5; o 6 não precisa mudar).
    """
    folder = Path(folder)
    by_number = {c.number: c for c in list_clips(folder)}
    if number not in by_number:
        return []
    run = []
    n = number
    while n in by_number:
        run.append(by_number[n])
        n += 1
    return [(c.path, folder / clip_filename(c.number + 1)) for c in run]


def save_clip(folder: Path | str, source: Path | str, number: int) -> Path:
    """Move ``source`` para a pasta com o número dado, inserindo se necessário."""
    folder = Path(folder)
    source = Path(source)
    if number < 1:
        raise ValueError("O número do clipe deve ser 1 ou maior.")
    # 1º traz o arquivo novo para a pasta com nome provisório: se ele estiver travado
    # (ex.: player ainda aberto), falha aqui, ANTES de mexer na numeração dos outros.
    staging = folder / f".novo-{uuid.uuid4().hex[:8]}{CLIP_EXT}"
    os.replace(source, staging)
    try:
        plan = shift_plan(folder, number)
        if plan:
            _apply_renames(plan)
    except OSError:
        os.replace(staging, source)  # devolve o clipe para onde estava
        raise
    target = folder / clip_filename(number)
    os.replace(staging, target)
    return target
