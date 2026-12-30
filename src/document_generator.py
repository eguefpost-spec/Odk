from copy import deepcopy
from datetime import date
from pathlib import Path

from docx import Document

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]


def read_docx(path: str) -> str:
    doc = Document(path)
    lines = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            lines.extend(cell.text for cell in row.cells)
    return "\n".join(lines)


def _set_text(paragraph, text: str):
    """Replace the text while keeping the first run's formatting."""
    first, *rest = paragraph.runs
    first.text = text
    for run in rest:
        run._element.getparent().remove(run._element)


def _find(paragraphs, test, label: str) -> int:
    for i, p in enumerate(paragraphs):
        if test(p.text.strip()):
            return i
    raise ValueError(f"repère introuvable dans le modèle Word : {label}")


def create_cv(template: str, draft: dict, output: Path):
    doc = Document(template)
    paras = [p for p in doc.paragraphs if p.text.strip()]
    _set_text(paras[1], draft["titre_cv"])
    _set_text(paras[_find(paras, lambda t: t == "PROFIL", "PROFIL") + 1], draft["profil_cv"])
    doc.save(output)


def create_letter(template: str, draft: dict, job: dict, output: Path):
    doc = Document(template)
    paras = [p for p in doc.paragraphs if p.text.strip()]
    i_date = _find(paras, lambda t: ", le " in t and len(t) < 60, "date")
    i_objet = _find(paras, lambda t: t.startswith("Objet"), "Objet")
    i_salut = i_objet + 1
    i_politesse = len(paras) - 2

    today = date.today()
    city = paras[i_date].text.split(", le ")[0]
    _set_text(paras[i_date - 2], job["company"])
    _set_text(paras[i_date], f"{city}, le {today.day} {MOIS[today.month - 1]} {today.year}")
    _set_text(paras[i_objet], f"Objet : {draft['objet']}")
    _set_text(paras[i_salut], draft["salutation"])
    _set_text(paras[i_politesse], draft["formule_politesse"])

    body = paras[i_salut + 1:i_politesse]
    model = deepcopy(body[0]._element)
    for p in body:
        p._element.getparent().remove(p._element)
    anchor = paras[i_politesse]
    for text in draft["paragraphes"]:
        anchor._element.addprevious(deepcopy(model))
        _set_text(type(anchor)(anchor._element.getprevious(), anchor._parent), text)
    doc.save(output)
