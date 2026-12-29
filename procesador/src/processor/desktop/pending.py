"""Envío sin terminar (falló o se canceló): la ruta del PDF, su ficha y su DOC_ID.

Se guarda en ``pendiente.json`` en la carpeta de datos del programa, solo en el PC del cliente (no va
al registro de soporte), para ofrecer «Continuar» al abrir la ventana otra vez.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Pending:
    pdf_path: str
    metadata: dict = field(default_factory=dict)
    doc_id: str | None = None


class PendingStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def save(self, item: Pending) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pdf_path": item.pdf_path, "metadata": item.metadata, "doc_id": item.doc_id},
                                  ensure_ascii=False, indent=1), encoding="utf-8")  # fmt: skip
        os.replace(tmp, self.path)

    def load(self) -> Pending | None:
        if not self.path.is_file():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            metadata = data.get("metadata") or {}
            if not isinstance(data["pdf_path"], str) or not isinstance(metadata, dict):
                return None
            return Pending(data["pdf_path"], {str(k): str(v) for k, v in metadata.items()}, data.get("doc_id"))
        except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError):
            return None

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
