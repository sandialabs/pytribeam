# General Settings

- **slice_thickness_um** (*float*): The sectioning slice thickness in micron units, a float. This parameter controls stage movements, and should generally be larger than the observed stage repeatability. Limits are enforced from the **slice_thickness_limit_um** variable in the `constants` module, which defaults to an inclusive range of 0.0 to 30.0 microns. Slice thicknesses greater than or equal to 2.0 microns are recommended depending on stage precision and accuracy. Slice thicknesses larger than 30.0 microns are not recommended due to the laser spot size, but these can be achieved using multiple thinner laser milling operations in conjunction with the **frequency** parameter (see **[General Step Settings](../steps/general/index.html)**) to intermittently perform any imaging or other data collection step. 

- **max_slice_num** (*int*): The number of slices to collect in the experiemnt, an integer. This parameter must be greater than 0.

- **pre_tilt_deg** (*float*): The pre-tilt angle of the specimen in degree units, a float. This controls compound stage movements to ensure pre-tilted specimens move toward the respective beam (electron, ion, or laser) correctly. To correctly identify the **pre_tilt_deg** for your specimen, please consult **[Reference Frame Conventions](../../reference_frame/#pre-tilt-angles)** for examples and a more detailed description of the conventions adopted in this tool. For a **sectioning_axis** of **Z**, limits are enforced by the **pre_tilt_limit_deg_generic** variable in the ``constants`` module, which defaults to an inclusive range of -60.0 to 60.0 degrees. For all other **sectioning_axis** values, **pre_tilt_deg** is enforced by the **pre_tilt_limit_deg_non_Z_sectioning** variable in the ``constants`` module, which defaults to a **pre_tilt_deg** of 0.0 degrees only.

- **sectioning_axis** (*str*): The sectioning direction used to calculate stage movements, a string which must be a member of the **SectioningAxis** enum in the ``types`` module. Please consult **[Reference Frame Conventions](../../reference_frame/#stage-axes)** for examples and a more detailed description of the conventions adopted in this tool to understand the signs of these directions. The available enumeration values are:

  - **X+**: sectioning along the positive x-axis    
  - **X-**: sectioning along the negative x-axis
  - **Y+**: sectioning along the positive y-axis. **Not implemented**: validation rejects it, because its stage sign has no hardware check. Use **Y-**.
  - **Y-**: sectioning along the negative y-axis
  - **Z**: sectioning along the positive z-axis

  **Which axis to choose.** The axis sets two things: the stage move, and the direction the cut face recedes. The face direction sets the face angle, which [track_cut_face](../steps/general/index.html#track_cut_face) uses for the per-slice working distance and EDAX scan-box shift.

  - **Z**: the cut face is the pre-tilted surface and recedes along its normal. This covers laser sectioning, where the stage Z move (with its Y part for a pre-tilted sample) brings the face back to the same place. It also covers the static FIB geometry on a pre-tilted holder, where the ion beam runs parallel to the pre-tilted surface and planes it. The FIB-only minimum working example is this case: **pre_tilt_deg** 36, the FIB step at **t_deg** −2 (the ion beam, 52° from the electron beam, meets the surface normal at 90°), and the EBSD step at **t_deg** 34 after a 180° rotation (the face at 70° to the electron beam). Any **pre_tilt_deg** is allowed, and each step needs a **rotation_side** (see [Reference Frame Conventions](../../reference_frame/index.html#rotation-side)).
  - **Y-**: a cross-section face perpendicular to an unpre-tilted top surface, receding along the stage -Y axis. Validation requires **pre_tilt_deg** of 0.0, because a pre-tilted Y cut would also need a Z move. Every implemented **stage_update_mode** is allowed: **every_slice** suits thick cuts, and **never** suits thin FIB cuts. The **rotation_side** does not change the face direction. It sets the sign of the stage Y move (see below).
  - **Y+**, **X+**, and **X-**: not implemented. Validation rejects them with the message `sectioning_axis '<value>' is not implemented. Use 'Z' or 'Y-'.` **Y+** needs a hardware check of its stage sign first.

  **Stage move for Y-.** The stage moves only along Y, by the stage part $S_n$ of the advance (see **stage_update_mode** below). With $s = +1$ for **fsl_mill** and $s = -1$ for **fib_mill**, the stage Y move is $-s\,S_n$. The signs come from the FIB-only minimum working example. With **never**, $S_n = 0$ and the stage does not move. **ebeam_normal** is not implemented for Y cuts.

  Every version rejects the value **FIB_SS**. The error names the replacement: set **config_file_version: 1.3** and **stage_update_mode: never**.

- **stage_update_mode** (*str*, version `1.3`, optional): How often the stage position updates as material is removed, a string. Every slice removes **slice_thickness_um** of material. Before slice $n$ (counting from 1), the total advance is $A_n = (n-1)\,t$, where $t$ is **slice_thickness_um**. This setting splits that advance between a stage move and a beam-side correction. See the [stage-update design page](../../dev/stage_update_design.md) for the math. The available values are:

  - **every_slice**: The stage moves by the full advance before every slice. The cut face returns to the same place under every beam. This is the +Z laser sectioning workflow. It is the default when the key is missing or `null`, and the only mode for files at versions `1.0` to `1.2`. Files at versions `1.0` to `1.2` that set **stage_update_mode** or **stage_update_interval_um** fail validation.
  - **never**: The stage stays at each step's **initial_position** for the whole experiment. The full advance goes to the beam side: FIB steps advance their pattern (see [pattern advance](../steps/fib/index.html#advance)), and steps with [alignment](../steps/general/index.html#alignment) re-center the field of view with beam shift. Use this for thin FIB slicing.
  - **interval**: The stage moves every **stage_update_interval_um** of advance, and the beam side absorbs the remainder. **Not yet supported:** validation rejects it with an error, so no run starts.

  > [!WARNING]
  > With **never** or **interval**, laser patterns do not yet track the receding cut face, and thin slicing with the laser is not proven. Pre-flight validation prints a warning for each laser step.
  > EBSD and EDS steps run without a warning. Their working distance and scan box stay fixed while the face recedes, unless the step tracks the cut face ([track_cut_face](../steps/general/index.html#track_cut_face), on by default for electron-beam image, EBSD, and EDS steps).

- **stage_update_interval_um** (*float*, version `1.3`): The advance between stage moves in micron units, a float. Required when **stage_update_mode** is **interval**, and must be a whole multiple of **slice_thickness_um**. It must be `null` for the other modes.

- **stage_translational_tol_um** (*float*): The allowable tolerance for translation stages (X, Y, and Z axes), in micron units. During requested stage movements, requests to individual translation axes for movement will only be sent if the target position is further than this value from the current axis position. A default value of 0.5 micron is included in the `constants` module, but this default will be overwritten by the user-provided value in the configuration file. This value should be significantly smaller than the **slice_thickness_um** to minimize slice thickness variation throughout an experiment. 

- **stage_angular_tol_deg** (*float*): The allowable tolerance for angular stages (R and T axes), in degree units. During requested stage movements, requests to individual angular axes for movement will only be sent if the target position is further than this value from the current axis position. A default value of 0.02 degrees is included in the `constants` module, but this default will be overwritten by the user-provided value in the configuration file. 

- **connection_host** (*str*): The host server or IP address to connect to the microscope, a string. The value of this variable is system-dependent and is related to the setup configuration utilized while installing the `autoscript` software from Thermo Fisher Scientific. Examples include `localhost` and `196.168.0.1`. This connection, along with the provided **connection_port** will be tested during `.yml` validation.

- **connection_port** (*int*): The port on the **connection_host** with which to initialize the microscope connection, an integer and optional parameter. If no **connection_port** is needed, leave this entry blank or enter the the `NoneType` keyword in the `.yml` (`null`).

- **EBSD_OEM** (*str*): The original equipment manufacturer (OEM) of the EBSD detector used in the system, a string which must be a member of the **ExternalDeviceOEM** enum in the `types` module. If no OEM is provided, control over the EBSD detector will not be enabled during data collection. If EDS is also enabled in this experiment, the values must match, but EDS can be disabled by providing the `NoneType` keyword in the `.yml` (`null`). The available enumeration values are:

  - **Oxford**: Oxford Instruments detector
  - **EDAX**: EDAX detector
  - `None`: Enter the keyword `null` or leave the entry blank in the .yml file. This will disable EDS detector control for the experiment.

- **EDS_OEM** (*str*): The original equipment manufacturer (OEM) of the EDS detector used in the system, a string which must be a member of the **ExternalDeviceOEM** enum in the `types` module. If no OEM is provided, control over the EDS detector will not be enabled during data collection. If EBSD is also enabled in this experiment, the values must match, but EBSD can be disabled by providing the `NoneType` keyword in the `.yml` (`null`). The available enumeration values are:

  - **Oxford**: Oxford Instruments detector
  - **EDAX**: EDAX detector
  - `None`: Enter the keyword `null` or leave the entry blank in the .yml file. This will disable EDS detector control for the experiment.

- **EDAX_settings** (*dict*, version `1.1`): The EDAX project folder, project name, and connection (`save_directory`, `project_name`, `connection.host`, `connection.port`). Required when **EBSD_OEM** or **EDS_OEM** is **EDAX**. Otherwise omit the block or leave every value `null`; validation then skips the EDAX connection check.

- **exp_dir** (*str*): Experimental directory to store the log file and any images captured by the microscope, a string. The specific directory does not need to exist and will be automatically generated at the start of the experiment, but a valid creatable path must be provided (e.g. `exp_dir = "C:/path/to/experimental/directory"`). As EBSD and EDS data is generally collected on a separate machine and specific map settings must be preset by the user (see **[EBSD and EDS Settings](../steps/ebsd_eds/index.html)** for details on external device integration), these data will not be automatically included in the experimental directory, are likely to not be stored on the same machine, and may have unqiue file naming conventions that do not correspond with those handled directly by the `pytribeam` package.

- **h5_log_name** (*str*): Filename for the log file that automatically stores various state information during data collection, a string. Log files are saved in the `.h5` HDF (Hierarchical Data Format) extension. The suffix `.h5` is automatically added to the end of the user-provided value (if needed), so an entry of `h5_log_name` or `h5_log_name.h5` will result in the creation of the same log file (`h5_log_name.h5`) within the experimental directory. The [Experiment Log](../../logging/index.html) page lists every dataset in the file and when it is written.

- **step_count** (*int*): The number of steps in the experiment, an integer. Used to validate the configuration file. Must be greater than zero and be equal to the number of steps contained in the **steps** section of the `.yml` settings as described in **[Step Settings](../steps/index.html)**. This value should auto-update when using the **[GUI](../../gui/index.html)**.