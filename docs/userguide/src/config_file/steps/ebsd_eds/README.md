# EBSD and EDS Settings

Settings for EBSD and EDS type steps are exactly equivalent to those for Image type steps. Settings for imaging conditions can be found [here](../image/index.html).

Automation for the insertion and removal of these detectors, as well as starting collection of the maps with the $3^{rd}$ party vendor are included in these special step types and require no additional parameters in the ``pytribeam`` configuration file. However, due to current limitations in API access across vendors, users must setup their own maps independently, and only one map type is supported at this time. Therefore, users cannot create experiment pipelines that contain both EBSD and EDS type steps (only one or the other), which is enforced by validation at run time. However, both supported vendors do offer the capability to concurrently capture EDS spectra with EBSD patterns, which users can set up independently prior to inititaing an experiment.

The only difference in settings from a standard **Image** step type applies specifically to **EBSD** type steps, which have one additional parameter:

- **concurrent_EDS** (*bool*): `True` or `False` flag needed to ensure we insert and retract both detectors if requested. For concurrent EDS with EBSD, both sets of scan parameters must be defined first by the user.

## EDAX scan box and box shifting

An **ebsd** step with **EBSD_OEM: EDAX** (version `1.1` and later) has an `edax_settings` block:

- **scan_box** (*mapping*): The map's area and step, sent to EDAX on every slice the step runs. All values are in microns.
  - **x_start_um**, **y_start_um** (*float*): The start position of the map.
  - **x_size_um**, **y_size_um** (*float*): The width and height of the map.
  - **step_size_um** (*float*): The distance between map points.
- **grid_type** (*str*): `SQUARE` or `HEXAGONAL`.
- **save_patterns** (*bool*): Whether EDAX saves the diffraction patterns.

**Box shifting has no key of its own.** With **stage_update_mode: never**, the cut face moves away from the beam each slice, and the box would stay on the old face position. A tracked step moves **y_start_um** by $+B_n\tan\alpha$ every slice (toward EDAX $+y$, down) , where $B_n$ is the advance the stage did not take up and $\alpha$ is the face angle. **x_start_um**, the sizes, and the step size never change. The **track_cut_face** key in **step_general** switches this on or off, together with the working-distance change. It is on by default. The formula, its sign, and the validation rules are under [Working distance and scan box](../general/index.html#working-distance-and-scan-box).

- With **every_slice**, the stage takes up the whole advance, so $B_n = 0$ and **y_start_um** stays at the configured value.
- The configured **y_start_um** is the box position for the first slice. The shifted value is not written back to the file.
- The `Working Distance` dataset of the [experiment log](../../../logging/index.html#working-distance) records the **y_start_um** sent on each slice (`Box Y Start`).
- An **eds** step, and an **ebsd** step with another **EBSD_OEM**, has no EDAX scan box to shift. Tracking changes only its working distance.

Each slice, EBSD and EDS steps log the specimen current before the map. EBSD steps with **EBSD_OEM: EDAX** also log the camera saturation before the map and the map's average confidence index after it. See the [experiment log](../../../logging/index.html#specimen-current).
