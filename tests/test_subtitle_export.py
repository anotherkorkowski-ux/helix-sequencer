from types import SimpleNamespace as NS
from xml.etree import ElementTree as ET

from core import subtitle_export as s
from xlights.xml_io import materialize_native_effect_tables


def _layout(path):
    root=ET.Element('xrgb')
    models=ET.SubElement(root,'models')
    for name,kind,string,width in [
        ('Main Matrix','Vert Matrix','RGB Nodes',32),
        ('Yard_LyRiCs','Vert Matrix','RGB Nodes',32),
        ('SUBTITLES (roof)','Horiz Matrix','RGB Nodes',32),
        ('LyricsFake','Vert Matrix','RGB Nodes',32),
        ('Lyrics AC','Vert Matrix','Single Color White',32),
        ('Lyrics shape','Tree 180','RGB Nodes',32),
        ('Lyrics pixels','Vert Matrix','RGB Nodes',4),
    ]:
        ET.SubElement(models,'model',name=name,DisplayAs=kind,StringType=string,
                      parm1=str(width),parm2='8',parm3='1')
    ET.ElementTree(root).write(path)


def test_track_and_text_only_on_eligible_named_matrices(tmp_path):
    p=tmp_path/'layout.xml'
    _layout(p)
    root=ET.fromstring('<xsequence><ElementEffects><Element name="Main Matrix" type="model"><EffectLayer><Effect name="On" startTime="0" endTime="100"/></EffectLayer></Element></ElementEffects></xsequence>')
    timing=[("HELIX",100,500),("GLOW",800,1400)]
    assert s.write(root,timing,p)==['SUBTITLES (roof)','Yard_LyRiCs']
    assert s.read_track(root)==timing
    assert {r.get('name') for r in root.findall("./ElementEffects/Element") if r.find("./EffectLayer/Effect[@name='Text']") is not None}=={'SUBTITLES (roof)','Yard_LyRiCs'}
    assert root.find(".//Element[@name='Main Matrix']/EffectLayer/Effect").get("name")=="On"
    materialize_native_effect_tables(root)
    assert root.find(".//Effect[@name='Text']").get('ref').isdigit()


def test_missing_layout_and_ac_keep_track_without_display(tmp_path):
    for layout in (None,tmp_path/'layout.xml'):
        if layout:
            _layout(layout)
        root=ET.Element('xsequence')
        assert not s.write(root,[('HELLO',100,200)],layout,allow_display=False)
        assert s.read_track(root)==[('HELLO',100,200)]
        assert not root.findall(".//Effect[@name='Text']")


def test_opt_out_and_instrumental_do_not_emit_lyrics():
    root=ET.Element('xsequence')
    assert s.write(root,[('HELLO',100,200)],enabled=False)==[]
    assert s.write(root,[])==[]
    assert not list(root)


def test_normalization_prevents_overlaps_and_clips_end():
    events=[NS(start_ms=a,end_ms=b,text=t) for a,b,t in [(0,300,'Hi'),(0,300,'Hi'),(270,500,'There'),(500,800,'bye')]]
    assert s.spans(events,450)==[('Hi',0,270),('There',270,450)]


def test_lor_grid_uses_marks_and_sidecar_keeps_words(tmp_path):
    marks=ET.Element("timingGrids")
    timing=[("Hi",110,210),("There",210,545)]
    s.add_lor_grid(marks,timing,55)
    assert [n.get('centisecond') for n in marks.findall('./timingGrid/timing')]==['11','21','54']
    file=tmp_path/'test.lyrics.srt';s.write_srt(file,timing)
    assert s.spans(s.load_srt(file),550)==timing


def test_engine_flag_defaults_to_on_and_supports_explicit_off():
    from core import effect_engine as e
    assert e.RuntimeTuning().subtitles is True
    assert e.parse_args(NS(version="test", title="test"), ['--no-subtitles']).subtitles is False
    assert e.parse_args(NS(version="test", title="test"), []).subtitles is True


def test_reused_template_removes_only_helix_owned_rows(tmp_path):
    p = tmp_path/'layout.xml'
    _layout(p)
    root = ET.Element('xsequence')
    s.write(root,[('HELLO',100,200)],p)
    rows = root.find("ElementEffects")
    row = ET.SubElement(rows,'Element',type="model",name="Ordinary Matrix")
    ET.SubElement(ET.SubElement(row,'EffectLayer'),'Effect',name="Text",label="Authored sign")
    s.clear_generated(root)
    assert s.read_track(root)==[]
    assert [e.get("label") for e in root.findall(".//Effect[@name='Text']")]==["Authored sign"]


def test_generated_caption_marks_cannot_drive_the_vivid_hit_clock(tmp_path):
    from core.vivid_style import _hit_times
    p = tmp_path / "layout.xml"
    _layout(p)
    root = ET.fromstring("""<xsequence><ElementEffects>
      <Element name="Beats" type="timing"><EffectLayer>
        <Effect startTime="110" endTime="160"/>
      </EffectLayer></Element>
      <Element name="Main Matrix" type="model"><EffectLayer>
        <Effect name="Text" label="Authored" startTime="250" endTime="350"/>
      </EffectLayer></Element>
    </ElementEffects></xsequence>""")
    before = _hit_times(root)
    assert before == [110, 250]
    assert s.write(root, [("SNOW", 500, 1250), ("GLOW", 2250, 3100)], p)
    assert _hit_times(root) == before
