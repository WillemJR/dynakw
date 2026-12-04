"""Regressions found by a port reading a real deck (MODEL.k).

* ``parameters()`` called before ``keywords()`` left every other keyword in the
  cache as ``Unknown``.
* ``*SET_NODE_GENERAL_TITLE`` was read as a list of node IDs (the ``_TITLE``
  hid ``GENERAL``), failed, and the block was replaced by ``*UNKNOWN`` /
  ``Parsing failed`` -- so writing the deck deleted it.
* A ``&VAR`` in a field that decides the card layout raised in the keyword's
  own parser.

Every deck here is taken verbatim from a real input file; none is invented.
"""

import sys
sys.path.append('.')

import logging

from dynakw.core.keyword_file import DynaKeywordReader
from dynakw.core.enums import KeywordType
from dynakw.core.parameter_ref import ParameterRef
from dynakw.keywords.UNKNOWN import Unknown


# Verbatim excerpts of MODEL.k: lines 1-43, 68-77 and 153-161, then *END.
MODEL_K = """*KEYWORD
*KEYWORD
*PARAMETER
r    sxmin       0.0
r    sxmax      80.0
r    symin     0.001
r    symax   56.0523
r    szmin        -1
r    szmax       1.0
r      agw      12.7
r      asw      25.4
r      agl     57.15
i      mid      5000
i      nip         5
i   elform        16
r    thick    1.9740
r   thick2       1.0
i      vad         2
r     dura  161.5080
r     dist   44.4147
r     type         0
i    lcint      2000
r    dt2ms         0
i   istupd         4
r    dtbin       1.0
r    dtasc       0.1
i   imflag         0
i    imass         0
i      dt0    0.1000
i   ilimit        10
i   maxref        15
i     iacc         0
i   iflush      5000
r  gripdst      50.0
r gagewdth     50.00
*PARAMETER_EXPRESSION
rdurat, dura*1.2
*PARAMETER_EXPRESSION
rSHLDRL, sxmax - sxmin
rB1XMIN, sxmin - 1
rB1XMAX, sxmin + 0.1
rB2XMIN, sxmax - 0.1
rB2XMAX, sxmax + 1
*PART
E8_Tension_Specimen_Shell
$#     pid     secid       mid     eosid      hgid      grav    adpopt      tmid
         1         1&mid               0         0         0         0         0
*SECTION_SHELL_TITLE
E8_Tension_Specimen_Shell
$#   secid    elform      shrf       nip     propt   qr/irid     icomp     setyp
         1&elform          1.0&nip             1.0         0         0         1
$#      t1        t2        t3        t4      nloc     marea      idof    edgset
&thick,&thick,&thick,&thick
*BOUNDARY_SPC_SET
$#    nsid       cid      dofx      dofy      dofz     dofrx     dofry     dofrz
         1         0         1         1         1         1         1         1
*BOUNDARY_SPC_SET
$#    nsid       cid      dofx      dofy      dofz     dofrx     dofry     dofrz
         2         0         0         1         1         1         1         1
*BOUNDARY_PRESCRIBED_MOTION_SET
$#    nsid       dof       vad      lcid        sf       vid     death     birth
         2         1&vad               1&dist              0
*END
"""


def _deck(tmp_path, text=MODEL_K):
    path = tmp_path / "deck.k"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _types(reader):
    return [kw.type for kw in reader.keywords()]


def test_parameters_before_keywords_parses_everything(tmp_path):
    path = _deck(tmp_path)
    expected = _types(DynaKeywordReader(path))
    assert KeywordType.PART in expected
    assert KeywordType.SECTION_SHELL in expected
    assert expected.count(KeywordType.BOUNDARY_SPC_SET) == 2

    reader = DynaKeywordReader(path)
    params = reader.parameters()
    assert params["thick"] == 1.974
    assert params["elform"] == 16
    assert params["vad"] == 2
    assert _types(reader) == expected


def test_parameters_before_find_keywords(tmp_path):
    reader = DynaKeywordReader(_deck(tmp_path))
    reader.parameters()
    assert len(reader.find_keywords(KeywordType.PART)) == 1
    assert len(reader.find_keywords(KeywordType.BOUNDARY_SPC_SET)) == 2


def test_parameters_mid_iteration_does_not_duplicate(tmp_path):
    path = _deck(tmp_path)
    n = len(list(DynaKeywordReader(path).keywords()))

    reader = DynaKeywordReader(path)
    it = reader.keywords()
    next(it), next(it)
    reader.parameters()
    assert len(list(reader.keywords())) == n


def test_set_parameters_then_keywords_and_write(tmp_path):
    path = _deck(tmp_path)
    reader = DynaKeywordReader(path)
    reader.set_parameters({"thick": 2.5})
    assert KeywordType.PART in _types(reader)

    out = tmp_path / "out.k"
    reader.write(str(out))
    assert DynaKeywordReader(str(out)).parameters()["thick"] == 2.5


def test_section_shell_parameter_in_layout_field(tmp_path):
    """ELFORM = &elform and NIP = &nip; ICOMP = 0, so the layout is known."""
    reader = DynaKeywordReader(_deck(tmp_path))
    (sec,) = reader.find_keywords(KeywordType.SECTION_SHELL)
    assert sec.title == "E8_Tension_Specimen_Shell"
    assert sec.cards["Card 1"]["ELFORM"][0] == ParameterRef("elform")
    assert sec.cards["Card 1"]["NIP"][0] == ParameterRef("nip")
    assert sec.cards["Card 2"]["T1"][0] == ParameterRef("thick")


def test_failed_block_is_kept_verbatim(tmp_path, caplog):
    """VAD = &vad decides whether Card 3 follows, so the block cannot be
    parsed -- but it must survive a write unchanged."""
    path = _deck(tmp_path)
    reader = DynaKeywordReader(path)
    with caplog.at_level(logging.ERROR, logger="dynakw"):
        kws = list(reader.keywords())
    failed = [kw for kw in kws
              if kw.full_keyword == "*BOUNDARY_PRESCRIBED_MOTION_SET"]
    assert len(failed) == 1 and isinstance(failed[0], Unknown)
    assert "kept verbatim" in caplog.text
    assert not any(kw.full_keyword == "*UNKNOWN" for kw in kws)

    out = tmp_path / "out.k"
    reader.write(str(out))
    written = out.read_text()
    assert "Parsing failed" not in written
    assert "         2         1&vad               1&dist              0" in written


# The two *SET_NODE_GENERAL_TITLE blocks of MODEL.k, verbatim: free format,
# an SID that is not right-aligned, and a space after the comma.
MODEL_K_SETS = """*KEYWORD
*SET_NODE_GENERAL_TITLE
stationary
1
box,1
*SET_NODE_GENERAL_TITLE
moving
2
box, 2
*END
"""


def test_model_k_general_title_sets(tmp_path):
    path = _deck(tmp_path, MODEL_K_SETS)
    want = [("stationary", 1, 1), ("moving", 2, 2)]

    def check(reader):
        sets = reader.find_keywords(KeywordType.SET_NODE)
        got = [(s.title, int(s.cards["Card 1"]["SID"][0]),
                int(s.cards["Card 2"]["E1"][0])) for s in sets]
        assert got == want
        for s in sets:
            assert s.option1 == "GENERAL"
            assert s.cards["Card 2"]["OPTION"][0].strip().upper() == "BOX"

    reader = DynaKeywordReader(path)
    check(reader)

    # And they survive a write.
    out = tmp_path / "out.k"
    reader.write(str(out))
    check(DynaKeywordReader(str(out)))


# *BOUNDARY_SPC_NODE as supplied from MODEL.k, verbatim.
SPC_NODE = """*KEYWORD
*BOUNDARY_SPC_NODE
$#     nid       cid      dofx      dofy      dofz     dofrx     dofry     dofrz
       415         0         1         1         1         1         1         1
       532         0         1         1         1         1         1         1
*END
"""


def test_boundary_spc_node(tmp_path):
    def check(reader):
        (spc,) = reader.find_keywords(KeywordType.BOUNDARY_SPC)
        assert spc.full_keyword == "*BOUNDARY_SPC_NODE"
        card = spc.cards["Card 1"]
        assert card["NID"].tolist() == [415, 532]
        assert card["CID"].tolist() == [0, 0]
        for dof in ("DOFX", "DOFY", "DOFZ", "DOFRX", "DOFRY", "DOFRZ"):
            assert card[dof].tolist() == [1, 1], dof

    reader = DynaKeywordReader(_deck(tmp_path, SPC_NODE))
    check(reader)

    out = tmp_path / "out.k"
    reader.write(str(out))
    check(DynaKeywordReader(str(out)))
