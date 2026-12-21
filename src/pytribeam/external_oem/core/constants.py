"""Constants for the external OEM backends.

This module does not import AutoScript. `pytribeam.constants.Constants` reads
the values it shares from here, so each one has a single definition.
"""


class OemConstants:
    """
    Constants used by the external OEM adapters.

    ## Attributes

    - `bruker_ebsd_position_tolerance_mm` (`float`): A Bruker EBSD camera
      position within this distance of a configured position counts as at that
      position.
    """

    bruker_ebsd_position_tolerance_mm = 0.10
