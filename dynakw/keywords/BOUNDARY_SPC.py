"""Implementation of the *BOUNDARY_SPC_NODE keyword.

The manual documents *BOUNDARY_SPC_OPTION1_{OPTION2}_{OPTION3}, with OPTION1
either NODE or SET.  The two have the identical card layout; only Card 1
column 1 differs, a node ID (NID) for NODE and a node set ID (NSID) for SET.
SET is implemented in BOUNDARY_SPC_SET.py; NODE reuses it here and swaps only
Card 1.
"""

from dynakw.core.card_schema import CardField, CardSchema
from dynakw.keywords.BOUNDARY_SPC_SET import BoundarySpcSet, _dof


class BoundarySpcNode(BoundarySpcSet):
    """Implements the *BOUNDARY_SPC_NODE keyword.

    NODE is one value of OPTION1 on *BOUNDARY_SPC_OPTION1_{OPTION2}_{OPTION3};
    OPTION2 is BIRTH_DEATH and OPTION3 is ID.  The block holds one Card 1 per
    node.  With BIRTH_DEATH each Card 1 is followed by its own Card 2; with ID
    a single ID card comes first and applies to every node in the block.

    Parsing and writing are inherited from :class:`BoundarySpcSet`.
    """

    # Every accepted name is registered, and never the bare *BOUNDARY_SPC
    # stem: *BOUNDARY_SPC_SYMMETRY_PLANE is a separate keyword with its own
    # layout and must not be claimed.  The SET names are registered by
    # BoundarySpcSet.
    keyword_string = "*BOUNDARY_SPC_NODE"
    keyword_aliases = [
        "*BOUNDARY_SPC_NODE_ID",
        "*BOUNDARY_SPC_NODE_BIRTH_DEATH",
        "*BOUNDARY_SPC_NODE_BIRTH_DEATH_ID",
    ]
    exact_match = True

    description = (
        "Constrains translational and rotational degrees of freedom of single "
        "nodes, optionally in a local coordinate system and between a birth "
        "and a death time."
    )
    manual_section = "Vol I, *BOUNDARY_SPC"

    _CARD_ID = CardSchema("Card ID", [
        CardField("ID", "I", width=10,
                  description="SPC set ID the nodes belong to; need not be "
                              "unique",
                  required=True),
        CardField("HEADING", "A", width=70, default="",
                  description="Optional descriptor written to the d3hsp and "
                              "spcforc files"),
    ], write_header=True,
       condition=lambda kw: kw.has_option("ID"),
       condition_doc="only with the ID option; once, before the first Card 1",
       description="SPC set ID and heading.")

    _CARD_1 = CardSchema("Card 1", [
        CardField("NID", "I", width=10,
                  description="Node ID", required=True),
        CardField("CID", "I", width=10,
                  description="Coordinate system ID; see "
                              "*DEFINE_COORDINATE_SYSTEM.  0 is the global "
                              "system"),
        _dof("DOFX", "translation in local x"),
        _dof("DOFY", "translation in local y"),
        _dof("DOFZ", "translation in local z"),
        _dof("DOFRX", "rotation about local x"),
        _dof("DOFRY", "rotation about local y"),
        _dof("DOFRZ", "rotation about local z"),
    ], repeating=True, write_header=True,
       description="One constrained node per line.")

    # Card 2 (BIRTH, DEATH) is unchanged from BoundarySpcSet.
    _CARD_2 = BoundarySpcSet._CARD_2

    card_schemas = [_CARD_ID, _CARD_1, _CARD_2]
