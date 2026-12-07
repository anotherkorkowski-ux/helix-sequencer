"""Named xLights subtitle displays and editable lyric timing (no singer routing)."""
from pathlib import Path
import re
from xml.etree import ElementTree as ET

TRACK = "Helix Lyrics"
_EFFECT_LABEL = "Helix automatic subtitles"
_TOKEN = re.compile(r"(?<![^\W_])(?:lyrics|subtitles)(?![^\W_])", re.IGNORECASE)
_STAMP = re.compile(r"^(\d{1,3}):(\d{2}):(\d{2})[,.](\d{3})$")


def spans(events, duration_ms):
    """Retain source timestamps; clip out-of-bounds and duplicate/overlapping marks."""
    raw = sorted(set((max(0, int(e.start_ms)), min(duration_ms, int(e.end_ms)),
                      " ".join(str(e.text).split())) for e in events))
    result = []
    for start, end, text in raw:
        if not text or end <= start:
            continue
        if result and start < result[-1][2]:
            word, a, b = result[-1]
            if start == a:
                continue
            result[-1] = (word, a, start)
        result.append((text, start, end))
    return result


def _ms(stamp):
    m = _STAMP.fullmatch(stamp)
    if m is None:
        raise ValueError("Invalid SRT timestamp")
    h, m, s, ms = (int(i) for i in m.groups())
    if m >= 60 or s >= 60:
        raise ValueError("Invalid SRT timestamp")
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def load_srt(path):
    """Read explicit, timed text without sending audio or captions to a service."""
    from core.audio_intelligence import LyricEvent
    if path.stat().st_size > 2_000_000:
        raise ValueError("Subtitle file exceeds 2 MB")
    events = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip()):
        rows = block.splitlines()
        if rows and rows[0].strip().isdigit():
            rows.pop(0)
        if len(rows) < 2:
            continue
        timing = rows[0].split("-->", 1)
        if len(timing) != 2:
            raise ValueError("Missing subtitle timing")
        start, end = (_ms(v.strip().split()[0]) for v in timing)
        text = " ".join(rows[1:]).strip()
        if end > start and text:
            events.append(LyricEvent(start_ms=start, end_ms=end, text=text, confidence=1.0))
    return events


def named_matrices(layout):
    """Match standalone words in actual real model names, not groups or aliases."""
    if not layout or not Path(layout).is_file():
        return {}
    selected = {}
    for node in ET.parse(layout).findall("./models/model"):
        name = node.get("name", "")
        display = node.get("DisplayAs", "").strip().lower()
        if not _TOKEN.search(name) or display not in {
                "vert matrix", "horiz matrix", "matrix", "vertical matrix", "horizontal matrix"}:
            continue
        if node.get("SingleNode", "0") in {"1", "true"}:
            continue
        string = node.get("StringType", "").lower()
        if not string or "single color" in string or "dumb" in string or "intensity" in string:
            continue
        try:
            strings, nodes, strands = (int(node.get("parm"+str(i), "1")) for i in (1, 2, 3))
        except ValueError:
            continue
        if min(strings, nodes, strands) <= 0:
            continue
        w, h = strings * strands, nodes // strands
        if display.startswith("horiz"):
            w, h = h, w
        if w >= 5 and h >= 5:
            selected[name] = w
    return selected


def write(root, timing, layout=None, *, enabled=True, allow_display=True):
    from xlights.timing_tracks import write_timing_track
    if not enabled or not timing:
        return []
    write_timing_track(root, TRACK, timing, active=False)
    targets = named_matrices(layout) if allow_display else {}
    if not targets:
        return []
    elements = root.find("ElementEffects")
    for n, width in targets.items():
        row = next((el for el in elements if el.get("name")==n and el.get("type")=="model"), None)
        if row is None:
            row = ET.SubElement(elements, "Element", type="model", name=n)
        display = root.find("DisplayElements")
        if not any(el.get("name") == n and el.get("type") == "model" for el in display):
            ET.SubElement(display, "Element", type="model", name=n, visible="1", collapsed="1")
        # A named, compatible matrix is dedicated while subtitles exist.
        # With other generated layers underneath, xLights lights the entire
        # board instead of displaying readable glyphs against the dark.
        for child in list(row):
            if child.tag in {"EffectLayer", "SubModelEffectLayer"}:
                row.remove(child)
        layer = ET.SubElement(row, "EffectLayer")
        for text, start, end in timing:
            safe = text.replace(",", " ").replace("=", " ").replace("${", "$ {")[:150].strip()
            if not safe:
                continue
            direction = "none" if len(safe)*6-1 <= width else "left"
            ET.SubElement(layer, "Effect", name="Text", label=_EFFECT_LABEL,
                          startTime=str(start), endTime=str(end),
                          settings=("T_CHOICE_LayerMethod=Normal,E_CHOICE_Text_Font=5-5x5 Thin,"
                                    f"E_CHOICE_Text_Effect=normal,E_CHOICE_Text_Count=none,"
                                    f"E_CHOICE_Text_Dir={direction},E_TEXTCTRL_Text_Speed=12,"
                                    f"E_TEXTCTRL_Text={safe}"),
                          palette="C_BUTTON_Palette1=#FFFFFF,C_CHECKBOX_Palette1=1")
    return sorted(targets)


def is_generated_caption_effect(effect):
    return effect.get("name") == "Text" and effect.get("label") == _EFFECT_LABEL


def clear_generated(root):
    for section in ("DisplayElements", "ElementEffects"):
        parent = root.find(section)
        if parent is None:
            continue
        for row in list(parent):
            if row.get("type") == "timing" and row.get("name") == TRACK:
                parent.remove(row)
            elif section == "ElementEffects":
                for layer in row:
                    for effect in list(layer):
                        if is_generated_caption_effect(effect):
                            layer.remove(effect)


def finalize_file(path, layout, *, allow_display=True):
    """Restore dedicated matrix rows after generic orchestration/finishing."""
    if not allow_display or not layout:
        return []
    from xlights.xml_io import materialize_native_effect_tables
    tree = ET.parse(path)
    timing = read_track(tree.getroot())
    if not timing:
        return []
    targets = write(tree.getroot(), timing, layout, allow_display=allow_display)
    if targets:
        materialize_native_effect_tables(tree.getroot())
        tree.write(path, encoding="utf-8", xml_declaration=True)
    return targets


def read_track(root):
    return [(node.get("label", ""), int(node.get("startTime", "0")), int(node.get("endTime", "0")))
            for node in root.findall(f"./ElementEffects/Element[@type='timing'][@name='{TRACK}']/EffectLayer/Effect")
            if node.get("label")]


def add_lor_grid(timing_grids, timing, duration_cs):
    """Legacy LMS freeform marks carry boundaries; SRT carries the text labels."""
    if not timing:
        return
    grid = ET.SubElement(timing_grids, "timingGrid", saveID="1", name=TRACK, type="freeform")
    for time in sorted({min(duration_cs, max(0, round(t/10))) for _, a, b in timing for t in (a,b)}):
        ET.SubElement(grid, "timing", centisecond=str(time))


def write_srt(path, timing):
    def stamp(t):
        s, ms = divmod(t, 1000)
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"
    path.write_text("\n\n".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{label}"
                                 for i, (label, a, b) in enumerate(timing, 1))+"\n", encoding="utf-8")
