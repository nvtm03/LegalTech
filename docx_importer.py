"""Read the visible Word story and its list labels, without resolving external parts."""
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def _part(archive, name):
    path = f"word/{name}.xml"
    if name != "document" and path not in archive.namelist():
        return ET.Element(name)
    root = ET.fromstring(archive.read(path))
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
        node.attrib = {k.split("}")[-1]: v for k, v in node.attrib.items()}
    return root


def _val(node, path, default=None):
    child = node.find(path) if node is not None else None
    return child.get("val", default) if child is not None else default


def _format(number, fmt):
    if fmt in ("russianLower", "russianUpper", "lowerLetter", "upperLetter") and number > 0:
        alphabet = "абвгдежзийклмнопрстуфхцчшщъыьэюя" if fmt.startswith("russian") else "abcdefghijklmnopqrstuvwxyz"
        char = alphabet[(number - 1) % len(alphabet)] * ((number - 1) // len(alphabet) + 1)
        return char.upper() if "upper" in fmt.lower() else char
    return str(number)


class Lists:
    def __init__(self, archive):
        nums = _part(archive, "numbering")
        self.styles = {s.get("styleId"): s for s in _part(archive, "styles").findall("style")}
        self.abstract = {a.get("abstractNumId"): a for a in nums.findall("abstractNum")}
        self.instances = {n.get("numId"): n for n in nums.findall("num")}
        self.counts = {}

    def label(self, p):
        props = [p]
        style = _val(p, "pPr/pStyle")
        while style in self.styles and self.styles[style] not in props:
            props.append(self.styles[style])
            style = _val(props[-1], "basedOn")

        def prop(key):
            return next((v for node in props if (v := _val(node, "pPr/numPr/" + key)) is not None), None)

        num = prop("numId")
        if not num or num == "0" or num not in self.instances:
            return ""
        instance = self.instances[num]
        abstract = self.abstract.get(_val(instance, "abstractNumId"))
        if abstract is None:
            return ""
        levels = {int(l.get("ilvl")): l for l in abstract.findall("lvl")}
        starts = {}
        for override in instance.findall("lvlOverride"):
            i = int(override.get("ilvl"))
            if override.find("lvl") is not None:
                levels[i] = override.find("lvl")
            starts[i] = _val(override, "startOverride")
        level = int(prop("ilvl") or next((i for i, l in levels.items()
                                         if _val(l, "pStyle") == _val(p, "pPr/pStyle") and _val(l, "pStyle")), 0))
        if level not in levels or not 0 <= level <= 8:
            return ""
        counts = self.counts.setdefault(num, {})
        for i in list(counts):
            if i > level and _val(levels.get(i), "lvlRestart") != "0":
                del counts[i]
        for i in range(level + 1):
            counts.setdefault(i, int(starts.get(i) or _val(levels.get(i), "start", "1")) - (i == level))
        counts[level] += 1
        label = _val(levels[level], "lvlText", f"%{level+1}.")
        if _val(levels[level], "numFmt") == "bullet":
            label = "•"
        for i in range(level + 1):
            label = label.replace(f"%{i+1}", _format(counts[i], _val(levels.get(i), "numFmt")))
        return label + " "


def extract(raw, warnings):
    with ZipFile(BytesIO(raw)) as archive:
        if sum(x.file_size for x in archive.infolist()) > 40_000_000:
            raise ValueError("DOCX exceeds expanded size limit")
        doc = _part(archive, "document")
        lists = Lists(archive)
        notes = {}
        for kind in ("footnote", "endnote"):
            for note in _part(archive, kind + "s").findall(kind):
                notes[kind + "Reference", note.get("id")] = " ".join(t.text or "" for t in note.iter("t"))
        if "word/comments.xml" in archive.namelist() or doc.find(".//commentReference") is not None:
            warnings.append("В Word есть примечания. Они не входят в проверяемый текст.")
    if any(n.tag in ("ins", "del", "moveFrom", "moveTo", "pPrChange", "rPrChange") for n in doc.iter()):
        warnings.append("Есть непринятые исправления. Показан текст с учётом вставок и удалений. Сверьте его с Word.")
    if any(n.tag in ("blip", "imagedata") for n in doc.iter()):
        warnings.append("Текст на изображениях и сканах не распознан. Проверьте полноту импорта.")

    def render(node):
        tag = node.tag
        if tag in ("del", "moveFrom", "pPr", "rPr"):
            return ""
        if tag == "AlternateContent":
            choice = node.find("Choice")
            return render(choice if choice is not None and choice.find(".//t") is not None else node[-1]) if len(node) else ""
        if tag == "t":
            return node.text or ""
        if tag in ("tab", "br", "cr"):
            return " " if tag == "tab" else "\n"
        if tag in ("footnoteReference", "endnoteReference"):
            note = notes.get((tag, node.get("id")))
            return f" [{note}]" if note else ""
        if tag == "tr":
            return " | ".join(" ".join(render(c).split()) for c in node.findall("tc")) + "\n\n"
        prefix = lists.label(node) if tag == "p" else ""
        value = "".join(render(child) for child in node)
        if tag == "p":
            value = re.sub(r"[ \t]+", " ", value).strip()
            return prefix + value + "\n\n" if value else ""
        return value

    return render(doc).strip()
