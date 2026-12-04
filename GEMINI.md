# Architecture and Logic

The `dynakw` library is structured to be modular and extensible. The main components are organized as follows:

```
dynakw/
├── core/              # Core parsing and data structures
│   ├── card_schema.py # CardField, CardSchema, CardGroup dataclasses
│   ├── enums.py       # Enumerations for KeywordType
│   ├── introspect.py  # Capability reporting: what the library can read and build
│   ├── keyword_file.py# Main class for reading and writing LS-DYNA keyword files
│   └── parameter_ref.py # ParameterRef: represents &VAR references in data fields
├── keywords/          # Keyword-specific implementations
│   ├── lsdyna_keyword.py # Abstract base class for all keywords
│   └── ...            # Individual keyword files (e.g., BOUNDARY_PRESCRIBED_MOTION.py)
├── manifest.py        # CLI: python -m dynakw.manifest
└── utils/             # Utilities
    └── format_parser.py # Parser for LS-DYNA's fixed-width format
```

## Core Components

*   **`dynakw/core/card_schema.py`**: Defines the declarative schema dataclasses used to
    describe keyword card layouts.  The declaration is the single source of truth: it
    drives parsing and writing, and it is also what introspection reports, so
    descriptive metadata belongs here rather than in a separate table that could drift.
    *   `CardField(name, type, width, default, header_name, description, units,
        required, choices, stored)` — one field in a card.  `type` is `'I'` (int),
        `'F'` (float), or `'A'` (string).  `header_name` overrides the label shown in
        the `$  …` comment header line (default: same as `name`).  `description` states
        what the field means, per the manual.  `units` gives the dimension of the
        quantity (`'length'`, `'stress'`, …) or None — LS-DYNA is unit-agnostic, so this
        is a hint for callers converting between unit systems.  `required=True` marks a
        field the manual gives no default for.  `choices` maps accepted value to meaning
        for fields with a short, closed value set (left None when the enumeration is
        long — a partial mapping would be worse than none).  `stored=False` marks a
        column that holds a position in the fixed-width layout but has no entry in
        `cards` (reserved/unused columns).

        **By default, `default` is metadata only — parsing does not apply it.**  `FormatParser`
        substitutes `0` for every blank field regardless of what the schema declares, so
        a field whose documented default is non-zero (`RPS` and `DAMP` on
        `*CONSTRAINED_JOINT` are 1.0, `SFA`/`SFO` on `*DEFINE_CURVE` are 1.0) reads back
        as `0` and is written out as `0`, changing what the deck means.  Set `default`
        correctly anyway so the declaration is truthful, and be aware of the gap.
        `*SET_NODE` works around it for `SOLVER` by patching the value after parsing.

        A class can close the gap by setting `blank_means_default = True`: the schema
        helpers then read each blank field as its declared `default`, so the value
        written back is the one LS-DYNA would have used for the blank.  It is opt-in
        because it changes what a keyword writes, and it is only sound when every
        `default` in the class is right — a default that depends on context (the
        contact type, the SOFT option) must be declared as 0 so LS-DYNA still decides
        it.  `*BOUNDARY_SPC_SET`, `*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE` and
        `*LOAD_BODY` use it.  It matters most where an explicit 0 is not the default:
        `INITITR = 0` on the contact MPP card means no iterations, where a blank
        means 2.

        The base helpers honour `stored=False`: the column is skipped when parsing,
        has no entry in `cards`, and is written blank with a blank header label.
    *   `CardSchema(name, fields, repeating, condition, write_header, description,
        condition_doc, dynamic)` — one card in a keyword.  `repeating=True` means the
        card spans one line per element/node.  `condition(kw) -> bool` makes the card
        conditional on keyword instance state; it **must be safe to call on an instance
        with no parsed data**, because introspection resolves a variant's cards by
        probing an empty instance — for a card whose presence depends on values parsed
        from an earlier card, give `condition_doc` alone and leave `condition` None.
        `condition_doc` states the rule in words, since a callable is opaque to a caller
        reading the schema.  `write_header=True` emits a `$  col1  col2  …` comment line
        before the data.  `dynamic=True` marks a card whose field list is not fixed
        (column or row count depends on data parsed earlier); `fields` then describes one
        representative line.
    *   `CardGroup(schemas)` — a group of `CardSchema` objects written and parsed in
        interleaved row order (one row per schema per element, all headers first).

*   **`dynakw/core/introspect.py`**: Reports what the library can read and build.
    Everything it returns is derived from the same `CardSchema` declarations that drive
    parsing and writing, so a capability report cannot drift from actual behaviour.  See
    [Capability introspection](#capability-introspection) below.

*   **`dynakw/core/enums.py`**: Defines the `KeywordType` enumeration, which provides a
    standardized way to identify all supported LS-DYNA keywords.

*   **`dynakw/core/keyword_file.py`**: Contains the `DynaKeywordReader` class, which is
    the main entry point for reading and writing LS-DYNA keyword files.  It handles file
    I/O, including following `*INCLUDE` directives, splits the file into keyword blocks,
    and dispatches each block to the appropriate keyword class via `LSDynaKeyword.KEYWORD_MAP`.

*   **`dynakw/core/parameter_ref.py`**: Contains `ParameterRef(name)`, a dataclass that
    represents an `&VARNAME` parameter reference in a data field.  `str(ref)` returns
    `"&name"`.  Fields containing `&` are stored as `ParameterRef` objects rather than
    raising a `ValueError`, so round-trip fidelity is preserved.

*   **`dynakw/utils/format_parser.py`**: Contains the `FormatParser` class, a utility for
    handling the fixed-width format of LS-DYNA card fields.  It can parse lines into data
    (integers, floats, strings, or `ParameterRef`) and format data back into fixed-width
    strings for writing.

    **Writing floats.**  A fixed-point rendering can fail in two directions: it can need
    more characters than the field has (`%.4f` of `2.1e11`), or it can have too few
    decimals to hold the value at all (`%.4f` of `7.85e-9` is `"0.0000"`, which writes a
    steel density as zero).  Only the first is a length problem, so `format_field`
    compares candidate renderings by **the value they read back as**, not by how long they
    are.  Fixed-point is kept whenever it holds the value to the precision it nominally
    offers, so ordinary numbers look as they always have; otherwise the closest
    representation wins, reserving one column so adjacent fields never run together.

    ```
    0.3      ->     0.3000        7.85e-9   -> 7.850E-09
    0.001    ->     0.0010        1.254e-4  -> 1.254E-04
    2.1e11   -> 2.100E+11
    ```

    The decimal count is a **floor, not a fixed count**, because fields are not all ten
    characters wide — `*NODE` coordinates are 16 and `*DEFINE_CURVE` points are 20.  Four
    decimals there discards digits the field had room for, so a wider field gets
    proportionally more, with the surplus trimmed back off when it is only trailing
    zeros.  `7.13` stays `7.1300` at every width; `7.13000011` is written in full at 16
    and 20, and still rounds at 10.

    Any change here needs `test/test_format_field.py` to stay green — it pins both
    failure directions, the conventional form of ordinary values, and the field width.

## Keyword Implementation

*   **`dynakw/keywords/lsdyna_keyword.py`**: Contains the abstract base class
    `LSDynaKeyword`.  All keyword classes inherit from this class.

    *   `__init_subclass__(...)`: Automatically registers every subclass in `KEYWORD_MAP`
        using its `keyword_string` and `keyword_aliases`.  No manual registration needed.
    *   `keyword_string`: Class attribute — the primary keyword string (e.g. `"*NODE"`).
    *   `keyword_aliases`: Optional list of alternative names for the same keyword.
    *   `description` / `manual_section`: Class attributes — what the keyword does and
        where it is documented (e.g. `"Vol I, *NODE"`).  Reported by introspection.
    *   **Register every name the class accepts — never rely on a prefix alone.**
        Dispatch takes the longest registered name that is a *prefix* of the keyword
        line, which is what lets an option suffix reach the right class.  It also means a
        short registration silently swallows unrelated keywords that happen to start the
        same way.  Two remedies, both in use:
        *   `exact_match = True` plus one registration per accepted name, when the set is
            small: `*MAT_ELASTIC` does this so it does not claim
            `*MAT_ELASTIC_PLASTIC_HYDRO` (MAT_010), and `*MAT_RIGID` so it does not claim
            `*MAT_RIGID_DISCRETE` (MAT_220).
        *   Register the qualified names and never the bare stem, when option suffixes
            must still resolve by prefix: `*CONSTRAINED_JOINT` registers its fourteen
            joint types rather than the stem, so `*CONSTRAINED_JOINT_SPHERICAL_ID` still
            resolves while `*CONSTRAINED_JOINT_COOR`, `_STIFFNESS` and `_USER_FORCE` —
            separate keywords with their own layouts — fall through to `Unknown`.

        Check a new keyword against its neighbours in the manual's contents before
        deciding.  Getting this wrong does not raise: it mis-parses the neighbour.
    *   `builds_from_cards`: Class attribute, default False.  Set it True on a class with
        a custom `write` once that writer is known to render correctly from a
        hand-populated `cards` dict, and cover it with a build → write → read test.  It
        changes no behaviour; it only changes what `describe_keyword` reports for
        `can_build`.  A class using the base `write` does not need it.
    *   `has_option(name)`: **Use this to test for a keyword option, not
        `name in self.options`.**  `self.options` is the option suffix split on `_`, so
        the options of `*PART_ATTACHMENT_NODES` are `['ATTACHMENT', 'NODES']` and a
        membership test for `'ATTACHMENT_NODES'` silently fails.  `has_option` matches a
        contiguous run of tokens, so multi-token names work while token boundaries are
        respected (`has_option("ID")` is False for `*BOUNDARY_PRESCRIBED_MOTION_RIGID`).
        Note one option name can be a prefix of another — for
        `*ELEMENT_SHELL_COMPOSITE_LONG` both `has_option("COMPOSITE")` and
        `has_option("COMPOSITE_LONG")` are True, so alternatives must test the longer
        name first.
    *   `supports_title` / `title`: Class attribute, default False.  Set it True when
        the manual gives the keyword the `TITLE` option — a free-form 80a line between
        the keyword line and Card 1 — and **cite where, next to the flag**.  The
        mechanics are handled once in the base class, so that is the only change a
        keyword needs: `_extract_title` lifts the line out of the block and stores it in
        `self.title` *before* `_parse_raw_data` is called, and `_write_keyword_line`
        writes it back after the keyword line.  A subclass with its own
        `_parse_raw_data` therefore still receives a block whose `raw_lines[0]` is the
        keyword line and whose next data line is Card 1.

        **The manual grants TITLE by family**, in the introduction to a section rather
        than in each keyword's option list, which is why grepping one keyword's option
        list is not enough to answer the question.  Vol I says it of all `*SET`, all
        `*SECTION`, all `*DEFINE` (bar `*DEFINE_FUNCTION`) and all `*SENSOR`,
        `*HOURGLASS`; Vol II says it of `*MAT` and `*EOS`.  Other families do not have
        it: `*NODE`, `*ELEMENT`, `*PART`, `*CONTROL`, `*PARAMETER`, `*BOUNDARY` and
        `*CONSTRAINED` list their options explicitly and TITLE is not among them.  Note
        that several of those have an `ID` option that reads an ID *and* a heading —
        that is a card of its own, not this.

        The default is False because of how each mistake fails.  A wrong True silently
        eats the first data line of every such block and shifts every card up by one; a
        wrong False leaves a `_TITLE` block to fall through to `Unknown`, which keeps it
        verbatim and logs it.  `test/test_title_option.py` pins the roster of keywords
        claiming the option, so adding one is deliberate.

        Two obligations follow.  A class with a custom `write` must open it with
        `self._write_keyword_line(file_obj)` rather than writing `full_keyword` itself,
        or the title is silently dropped.  And `Unknown` must never set the flag,
        whatever the default becomes: its block is written back verbatim, so nothing may
        be lifted out of it.

        The title is **not** a card: it has no `CardSchema` and no entry in `cards`.
        Introspection reports it as the `has_title` flag instead.

        Dispatch needed one adjustment for this.  A prefix-matching class already
        resolved `_TITLE` for free, but `exact_match` exists precisely to reject a
        longer line, so `resolve` accepts each registered name with `_TITLE` appended
        as well — `*MAT_RIGID_TITLE` is `*MAT_RIGID` with a title, while
        `*MAT_RIGID_DISCRETE` still falls through to `Unknown`.
    *   `card_schemas`: Class attribute — list of `CardSchema` objects.  When set, the base
        class provides default `_parse_raw_data` and `write` implementations automatically.
        **This is the preferred way to implement new keywords.**
        A class that overrides *both* `_parse_raw_data` and `write` should still declare
        its schemas here: the base implementations are the only consumers of the list, so
        it is inert for such a class, but without it the card layout is invisible to
        introspection.
    *   `card_groups`: Class attribute — list of `CardGroup` objects for interleaved
        (per-element) parse/write.  Takes precedence over `card_schemas` in the default
        implementations.
    *   `_parse_raw_data(raw_lines)`: Override only when the card layout cannot be
        expressed with `card_schemas`/`card_groups` (e.g. per-row conditional cards,
        variable-length composite layers).
    *   `write(file_obj)`: Override together with `_parse_raw_data` when custom logic is
        needed.

### Adding a new keyword (typical case)

Most keywords require only a class declaration — no `_parse_raw_data` or `write` needed:

```python
from dynakw.keywords.lsdyna_keyword import LSDynaKeyword
from dynakw.core.card_schema import CardField, CardSchema

class MyNewKeyword(LSDynaKeyword):
    keyword_string = "*MY_NEW_KEYWORD"

    description = "One or two sentences on what the keyword does."
    manual_section = "Vol I, *MY_NEW_KEYWORD"

    card_schemas = [
        CardSchema("Card 1", [
            CardField("ID",    "I", width=10,
                      description="Definition ID", required=True),
            CardField("PARAM", "F", width=10,
                      description="Scale factor applied to …"),
            CardField("NAME",  "A", width=10,
                      description="Optional label"),
        ], write_header=True,
           description="What this card holds."),

        CardSchema("Card 2", [
            CardField("VAL1", "F", width=10,
                      description="…", units="length"),
            CardField("VAL2", "F", width=10,
                      description="…", units="length"),
        ], write_header=True,
           description="What this card holds."),
    ]
```

`test/test_schema_metadata.py` enforces this: every keyword needs a `description` and a
`manual_section`, every card and field needs a `description`, and every conditional card
needs a `condition_doc`.

For a repeating card (one row per node/element):

```python
CardSchema("Card 1", [
    CardField("NID", "I", width=8),
    CardField("X",   "F", width=16),
    CardField("Y",   "F", width=16),
    CardField("Z",   "F", width=16),
], repeating=True, write_header=True)
```

For a conditional card (present only for certain keyword variants):

```python
CardSchema("Card 2", [
    CardField("VC", "F", description="Tensor viscosity coefficient"),
    CardField("CP", "F", description="Cavitation pressure", units="stress"),
], condition=lambda kw: kw.is_fluid, write_header=True,
   condition_doc="only with the FLUID option",
   description="Viscosity and cavitation.")
```

The condition may read option flags set in `__init__`, but not `self.cards` — it is
evaluated against an empty instance when introspection resolves a variant's cards.  For a
card whose presence depends on a value parsed from an earlier card (say `ICOMP = 1` on
Card 1), give `condition_doc` alone and leave `condition` as None.

*   **`dynakw/keywords/{KEYWORD_NAME}.py`**: Each LS-DYNA keyword is implemented in its
    own file.  For example, `NODE.py` contains `Node`, `MAT_ELASTIC.py` contains
    `MatElastic`, etc.

### Keyword data storage

Keyword data is stored in `cards: Dict[str, Dict[str, np.ndarray]]` — a two-level dict
where the outer key is the card name (`'Card 1'`, `'Card 2'`, …) and the inner key is the
field name (`'EID'`, `'PID'`, `'N1'`, …).  Values are numpy arrays.

Numpy dtypes follow the field type declared in `CardField`:
- `'I'` → `np.int32`
- `'F'` → `np.float64`
- `'A'` → `object`

A column that contains any `ParameterRef` values is stored as `dtype=object` to preserve
the reference.

Example:

```python
keyword.cards['Card 1']['N1'] = np.array([2, 11, 3, 99, 1], dtype=np.int32)
```

For repeating cards, each array has one element per row:

```python
nids = node_kw.cards['Card 1']['NID']   # shape (n_nodes,), dtype=np.int32
xs   = node_kw.cards['Card 1']['X']     # shape (n_nodes,), dtype=np.float64
```

For composite element cards (e.g. `ELEMENT_SHELL` Card 6), 2D arrays are used:

```python
mid = shell_kw.cards['Card 6']['MID']      # shape (n_elems, max_layers), dtype=np.int32
n   = shell_kw.cards['Card 6']['N_LAYERS'] # shape (n_elems,),            dtype=np.int32
```

### Parameter references (`&VAR`)

When a data field contains `&VARNAME`, it is stored as a `ParameterRef` object rather
than a numeric value.  The field's array dtype becomes `object`.  On write, the reference
is formatted back as `&VARNAME` in the correct field width.

```python
from dynakw import ParameterRef

e_val = mat_kw.cards['Card 1']['E'][0]
if isinstance(e_val, ParameterRef):
    print(e_val.name)   # e.g. "Emod"
    print(str(e_val))   # "&Emod"
```

## Capability introspection

Callers that generate decks — rather than read them — need to know which keywords exist
and what fields each card has.  That is what `dynakw.supported_keywords()`,
`describe_keyword()` and `capability_manifest()` report.  They read the `CardSchema`
declarations directly, so the report is always what the library actually does.

```python
import dynakw

for spec in dynakw.supported_keywords():
    print(spec.keyword, len(spec.cards), spec.can_build)

for spec in dynakw.supported_keywords("*SET_*"):    # fnmatch filter
    ...
```

**Every keyword name starts with `*`, which is also the glob wildcard**, so `"*NODE"`
matches `*SET_NODE` as well as `*NODE`.  Bracket the star — `"[*]NODE"` — to anchor it.

`describe_keyword(name)` describes a *concrete variant*, with option conditions resolved
by probing an instance built with no data:

```python
spec = dynakw.describe_keyword("*MAT_ELASTIC_FLUID")
[c.name for c in spec.cards]                        # ['Card 1', 'Card 2']
[f.name for f in spec.card("Card 1").fields]        # ['MID', 'RO', 'K']

dynakw.describe_keyword("*MAT_ELASTIC")             # Card 1 only, 7 fields
```

Names resolve exactly as they do when reading a file — `LSDynaKeyword.resolve()` is shared
by both — so `exact_match` is honoured and `*MAT_ELASTIC_PLASTIC_HYDRO` raises
`KeywordNotSupported` rather than being mistaken for an option of `*MAT_ELASTIC`.  The
error suggests near matches.

### What the flags mean

| Flag | Meaning |
|---|---|
| `can_parse` | A block with this name is parsed into cards.  False only for the raw-text fallback. |
| `can_build` | A `cards` dict shaped by the schemas below writes correctly.  True when the class uses the base `write`, or sets `builds_from_cards`. |
| `schema_driven` | Both parsing and writing come from the base class. |
| `custom_parse` / `custom_write` | Which half the class overrides. |
| `has_title` | The keyword accepts the `TITLE` option, per the manual.  The title is read into and written from `keyword.title`, so it appears in no card below. |

`can_build` is deliberately conservative: a class with its own `write` may expect keys the
schemas do not describe, so it reports False until that writer has been checked against
hand-built cards.  Once it has, the class sets `builds_from_cards = True` and must be
covered by a test that builds an instance from data, writes it and reads it back — the
flag is a claim, the test is the evidence.  Every implemented keyword has now been through
this, so all of them report `can_build`; the `*_build.py` test modules are the evidence.
Checking a writer found a real defect in five of the seven custom writers, none of which
the round-trip tests could see — see the table in `DECK_BUILDING_PLAN.md`.

Note the flag is about *constructing* a keyword from data.  Writing back a keyword that
was read from a file works regardless.

### Out of process

`capability_manifest()` returns the whole report as a JSON-serializable dict, versioned
with `manifest_version` and `dynakw_version`.  The CLI writes it out:

```bash
python -m dynakw.manifest                          # summary table
python -m dynakw.manifest --pattern '*SET_*'
python -m dynakw.manifest --describe '*MAT_ELASTIC_FLUID'
python -m dynakw.manifest --format json > dynakw_capabilities.json
```

`test/test_introspect.py` parses every file in `test/full_files` and asserts that each
card and field the parser produces is declared in the schemas.  A keyword that grows a
card or a column without declaring it fails there — that test is what keeps the report
honest.

## How it Works: From File to Object and Back

1.  **Reading**: `DynaKeywordReader` splits the file into keyword blocks on `*` lines.
2.  **Dispatching**: Each block's keyword line is matched against `LSDynaKeyword.KEYWORD_MAP`
    by `LSDynaKeyword.resolve()`, using longest-prefix matching.  The matching class is
    instantiated with the keyword name and its raw lines.  Introspection resolves names
    through the same method, so the two cannot disagree about what a name means.
3.  **Parsing**: `_parse_raw_data` is called.  If the subclass defines `card_schemas` or
    `card_groups`, the base class handles parsing automatically using `FormatParser` and
    stores properly-typed numpy arrays in `self.cards`.  Subclasses with custom logic
    override this method.
4.  **Manipulation**: Data in `keyword.cards` can be read and modified directly.
5.  **Writing**: `write(file_obj)` formats `self.cards` back into fixed-width LS-DYNA
    format.  For schema-driven keywords this is also fully automatic.

## Error Handling Strategy

- **Graceful Degradation**: Unrecognized keywords are stored as `Unknown`, preserving the
  entire block (including comment lines) as raw text.  No data is lost.
- **Unresolved keyword lines**: `LSDynaKeyword.explain_unresolved()` decides whether a
  miss is worth a warning, and `_parse_keyword_name` logs it at DEBUG when it is not.
  Most of the manual is unimplemented, so a plain absence (`*DATABASE_HISTORY_NODE`) is
  the expected path and says nothing about the library being wrong.  Two shapes do warn,
  because both are how a registration mistake looks:
  *  A registered name **is** a prefix of the line but its class sets `exact_match`
     (`*MAT_ELASTIC_PLASTIC_HYDRO`, `*MAT_RIGID_DISCRETE`).
  *  No registered name is a prefix, but one shares the first `NEAR_MISS_TOKENS` (2)
     `_`-separated tokens — a sibling at the same depth is covered and this name is not
     (`*CONSTRAINED_JOINT_STIFFNESS` against the fourteen registered joint types).

  One shared token is only the family word, so it does not warn: `*CONTROL_TIMESTEP` and
  `*ELEMENT_BEAM` are unimplemented keywords, not narrow registrations.  Note that a
  deliberate exclusion has the same shape as a mistake — the two are indistinguishable
  from inside dispatch — so several of the warnings above are expected and the message
  names the closest registered keyword for the reader to judge.  Pinned by
  `test/test_unresolved_warning.py`.
- **Malformed data**: A keyword block that raises an exception during parsing is logged
  at ERROR and returned as `Unknown` under its own keyword line, holding the block
  verbatim, so a write reproduces it.  The rest of the file continues parsing.  A
  keyword whose layout depends on a field value (`ICOMP`/`NIP`/`ELFORM` on
  `*SECTION_SHELL`, `DOF`/`VAD` on `*BOUNDARY_PRESCRIBED_MOTION`) raises deliberately
  when that field is a `&VAR` reference and the layout really depends on it.  The value
  is not known while parsing, and guessing would mis-read the following cards.
- **Selective reads**: `parameters()` and `set_parameters()` parse only the
  `*PARAMETER` blocks when nothing has been read yet.  The other blocks are cached as
  placeholders that `keywords()` and `find_keywords()` parse on first access, and that
  `write()` passes through verbatim, so call order does not matter.
- **Wrong-type fields**: `FormatParser.parse_line` catches `ValueError` from type
  conversion and stores the raw string.  This may cause a subsequent `astype` failure in
  the schema helpers, which is caught at the block level.

## Logging

`dynakw` uses Python's standard `logging` module and adds no handlers by default
(standard library practice).

```python
import logging

# Show warnings and errors on the console
logging.basicConfig(level=logging.WARNING)
```

To target only `dynakw` logs:

```python
import logging

logger = logging.getLogger('dynakw')
logger.setLevel(logging.DEBUG)

fh = logging.FileHandler('dynakw.log')
fh.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logger.addHandler(fh)
```
