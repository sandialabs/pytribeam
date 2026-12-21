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
    - `edax_timeout_scalar` (`float`): An EDAX map that has not finished after
      this multiple of its predicted time is an error.
    - `edax_map_start_delay_s` (`float`): Wait after starting an EDAX map before
      the first status poll.
    - `edax_map_status_interval_s` (`float`): Interval between EDAX map status
      polls.
    - `edax_eds_map_start_timeout_s` (`float`): Longest wait for an EDAX EDS map
      to start scanning. APEX identifies elements first, which can take minutes.
    - `EDAX_GUID` (`str`): Project GUID pyTriBeam gives EDAX.
    - `min_map_time_s` (`float`): A LaserControl map that returns sooner than
      this did not collect; the vendor software needs a reset.
    - `laser_control_insert_timeout_s` (`float`): Longest wait for a
      LaserControl EBSD camera insertion to report inserted.
    - `laser_control_insert_poll_s` (`float`): Interval between LaserControl
      EBSD insert attempts. Oxford needs two insert calls.
    - `laser_control_map_wait_s` (`float`): Longest wait, before retracting the
      EBSD camera, for LaserControl to report the map finished.
    - `laser_control_map_poll_s` (`float`): Map status poll interval while the
      map is active.
    - `laser_control_map_confirm_poll_s` (`float`): Poll interval once the map
      reports finished.
    - `laser_control_map_confirmations` (`int`): Finished readings needed before
      retracting. EDAX reports the end of a map late through LaserControl.
    - `laser_control_retract_settle_s` (`float`): Wait after a LaserControl
      retraction before reading the position back.
    """

    bruker_ebsd_position_tolerance_mm = 0.10
    edax_timeout_scalar = 3
    edax_map_start_delay_s = 10.0
    edax_map_status_interval_s = 10.0
    edax_eds_map_start_timeout_s = 600.0
    EDAX_GUID = "7b093500-6e8e-4657-bf45-03bc05ce8a32"
    min_map_time_s = 30
    laser_control_insert_timeout_s = 180.0
    laser_control_insert_poll_s = 4.0
    laser_control_map_wait_s = 300.0
    laser_control_map_poll_s = 10.0
    laser_control_map_confirm_poll_s = 3.0
    laser_control_map_confirmations = 3
    laser_control_retract_settle_s = 1.0
