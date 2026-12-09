from typing import Any, Dict, NamedTuple, Optional, Type, Union
from copy import deepcopy
import tkinter as tk
import pytribeam.GUI.CustomTkinterWidgets as ctk

from pytribeam import advance
from pytribeam import autofocus
from pytribeam import types as tbt
from pytribeam import utilities as ut


VERSIONS = [version.version for version in tbt.YMLFormatVersion]

# Import options from types
beam_types = [i.value for i in tbt.BeamType]
wavelengths = [i.value for i in tbt.LaserWavelength]
polarizations = [i.value for i in tbt.LaserPolarization]
coordinate_refs = [i.value for i in tbt.CoordinateReference]
laser_scan_types_box = [i.value for i in tbt.LaserScanType]
laser_scan_types_line = [i.value for i in tbt.LaserScanType]
laser_pattern_modes = [i.value for i in tbt.LaserPatternMode]
detector_types = [i.value for i in tbt.DetectorType]
detector_modes = [i.value for i in tbt.DetectorMode]
resolutions = [i.value for i in tbt.PresetResolution]
fib_scan_dirs = [i.value for i in tbt.FIBPatternScanDirection]
fib_scan_types = [i.value for i in tbt.FIBPatternScanType]
bit_depths = [i.value for i in tbt.ColorDepth]
rotation_sides = [i.value for i in tbt.RotationSide]
ebsd_grid_types = [
    i.name for i in tbt.EBSDGridType
]  # Use names for better readability, requires tbt.EBSDGridType[selection] instead of tbt.EBSDGridType(selection)

# Version 1.3 menus. An empty choice means "key not set", so the parser applies
# its default. `stage_update_mode` leaves out `interval`, which validation rejects.
stage_update_modes = [
    m.value
    for m in advance.StageUpdateMode
    if m is not advance.StageUpdateMode.INTERVAL
]
sectioning_axes = [
    a.value
    for a in (
        advance.SectioningAxis.Z,
        advance.SectioningAxis.Y_NEG,
    )
]
autofocus_methods = [m.value for m in autofocus.AutofocusMethod]
autofocus_wd_guesses = [""] + [g.value for g in autofocus.WDGuess]
autofocus_resolution_widths = [""] + [str(w) for w in autofocus.RESOLUTION_WIDTHS_PX]
pattern_advance_axes = [""] + [a.value for a in advance.PatternAxis]
pattern_advance_signs = ["", "1", "-1"]

# Options need empty values
beam_types.append("")
wavelengths.append("")
coordinate_refs.append("")
laser_scan_types_box.append("")
laser_scan_types_line.append("")
laser_pattern_modes.append("")
detector_types.append("")
detector_modes.append("")
resolutions.append("WIDTHxHEIGHT")
fib_scan_dirs.append("")
fib_scan_types.append("")
rotation_sides.append("")


class LUTField(NamedTuple):
    """Represents a single field in the LUT with both GUI and type information"""

    label: str
    default: Any
    widget: Type[tk.Widget]
    widget_kwargs: Dict[str, Any]
    help_text: str
    dtype: Type
    version: tbt.Limit


class LUT:
    """Base class for type-aware lookup tables"""

    def __init__(self, name: Optional[str] = None):
        self._entries = {}
        self.name = name

    def __repr__(self):
        return f"LUT({self.name})"

    def __str__(self):
        """Should behave like a dictionary."""
        return str(self._entries)

    def __getitem__(self, key: str) -> LUTField:
        return self.get_entry(key)

    def __setitem__(self, key: str, value: Union[LUTField, "LUT"]):
        self.add_entry(key, value)

    def __eq__(self, other: "LUT") -> bool:
        """Compare two TypedLUTs for equality"""
        if not isinstance(other, LUT):
            return False

        # Compare flattened versions to check structure and content
        this = self._flatten()
        that = other._flatten()
        return this == that

    def keys(self):
        return self._entries.keys()

    def values(self):
        return self._entries.values()

    def items(self):
        return self._entries.items()

    def add_entry(self, name: str, field: Union[LUTField, "LUT"]):
        self._entries[name] = field

    def get_entry(self, name: str) -> LUTField:
        return self._entries[name]

    def remove_entry(self, name: str):
        return self._entries.pop(name)

    def _prune_empty(self) -> bool:
        """
        Recursively remove empty nested LUTs.
        Returns True if this node is empty after pruning.
        """
        to_delete = []

        for name, entry in self._entries.items():
            if isinstance(entry, LUT):
                if entry._prune_empty():
                    to_delete.append(name)

        for name in to_delete:
            del self._entries[name]

        return len(self._entries) == 0

    def flatten(self, separator: str = "/") -> Dict[str, LUTField]:
        """Flatten the LUT into a dictionary of fields with paths as keys."""
        self._entries = self._flatten(separator=separator)

    def _flatten(self, separator: str = "/", prefix: str = ""):
        """Flattens the fields using a separator. This is done in place."""
        flattened = {}

        for name, entry in self._entries.items():
            current_path = f"{prefix}{name}" if prefix else name

            if isinstance(entry, LUTField):
                flattened[current_path] = entry
            elif isinstance(entry, LUT):
                # Recursively flatten nested LUT
                nested_flat = entry._flatten(
                    separator=separator, prefix=f"{current_path}{separator}"
                )
                flattened.update(nested_flat)

        return flattened

    def unflatten(self, separator: str = "/") -> "LUT":
        """Reconstruct a TypedLUT from a flattened dictionary."""
        self._entries = self._unflatten(self._entries, separator=separator)._entries

    @classmethod
    def _unflatten(cls, flat_dict: Dict[str, LUTField], separator: str = "/") -> "LUT":
        """
        Reconstruct a TypedLUT from a flattened dictionary.
        Args:
            flat_dict: Dictionary with path-based keys and LUTField values
            separator: String used as path separator in the keys

        Returns:
            TypedLUT: Reconstructed hierarchical structure
        """
        root = cls()

        for path, field in flat_dict.items():
            # Split path into components
            parts = path.split(separator)

            # Start at root
            current = root

            # Create/traverse path
            for i, part in enumerate(parts[:-1]):  # All but last component
                if part not in current._entries:
                    current._entries[part] = cls(name=part)
                current = current._entries[part]

            # Add the field at the final location
            current._entries[parts[-1]] = field

        return root

    @property
    def entries(self) -> Dict[str, LUTField]:
        return self._entries


### EDAX LUT ###
edax_host = LUTField(
    "EDAX Host Address",
    "",
    ctk.Entry,
    {"dtype": str},
    "The host IP address of the computer that runs the EDAX machines.",
    str,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_port = LUTField(
    "EDAX Port",
    "",
    ctk.Entry,
    {"dtype": int},
    "The port used to access the computer that runs the EDAX machines.",
    int,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_save_directory = LUTField(
    "Save Folder",
    "",
    ctk.Entry,
    {"dtype": str},
    "The folder on the EDAX PC where the collected EBSD images should be saved.",
    str,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_project_name = LUTField(
    "Project Name",
    "",
    ctk.Entry,
    {"dtype": str},
    "The name under which to save the EBSD images on the EDAX PC.",
    str,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_connection_lut = LUT("connection")
edax_connection_lut.add_entry("host", edax_host)
edax_connection_lut.add_entry("port", edax_port)
edax_settings_lut = LUT("EDAX_settings")
edax_settings_lut.add_entry("connection", edax_connection_lut)
edax_settings_lut.add_entry("save_directory", edax_save_directory)
edax_settings_lut.add_entry("project_name", edax_project_name)

### Email LUT ###
email_ssh_host = LUTField(
    "SSH Tunnel Host",
    "",
    ctk.Entry,
    {"dtype": str},
    "The IP address of the host to tunnel through for the email server.",
    str,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_ssh_port = LUTField(
    "SSH Tunnel Port",
    1025,
    ctk.Entry,
    {"dtype": int},
    "The port to tunnel through for the email server.",
    int,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_ssh_user = LUTField(
    "SSH Tunnel User",
    "",
    ctk.Entry,
    {"dtype": str},
    "The username of the PC hosting the SSH tunnel.",
    str,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_ssh_key_path = LUTField(
    "SSH Key Path",
    "",
    ctk.PathEntry,
    {"dtype": str, "directory": False, "operation": "open"},
    "The path to the SSH private key used for passwordless authentication through tunnel.",
    str,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_smtp_server = LUTField(
    "SMTP Server",
    "smtp.gmail.com",
    ctk.Entry,
    {"dtype": str},
    "The SMTP server to use for sending the email.",
    str,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_smtp_port = LUTField(
    "SMTP Port",
    587,
    ctk.Entry,
    {"dtype": int},
    "The port of the SMTP server to use for sending the email.",
    int,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_sender = LUTField(
    "Email User",
    "",
    ctk.Entry,
    {"dtype": str},
    "The email address used to send the email.",
    str,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_password = LUTField(
    "Email Password",
    "",
    ctk.Entry,
    {"dtype": str},
    "The password for the email address used to send the email. For Gmail, this should be a 'App Password' generated from the Google account settings.",
    str,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_recipients = LUTField(
    "Recipients",
    "",
    ctk.Entry,
    {"dtype": str},
    "The email addresses to send the email to. Separate multiple addresses with commas.",
    str,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_update_frequency = LUTField(
    "Update Frequency (slices)",
    50,
    ctk.Entry,
    {"dtype": int},
    "The frequency (in number of slices) at which to send email updates.",
    int,
    tbt.Limit(min=1.2, max=max(VERSIONS)),
)
email_lut = LUT("email")
email_lut.add_entry("ssh_host", email_ssh_host)
email_lut.add_entry("ssh_port", email_ssh_port)
email_lut.add_entry("ssh_user", email_ssh_user)
email_lut.add_entry("ssh_key_path", email_ssh_key_path)
email_lut.add_entry("smtp_server", email_smtp_server)
email_lut.add_entry("smtp_port", email_smtp_port)
email_lut.add_entry("sender", email_sender)
email_lut.add_entry("sender_password", email_password)
email_lut.add_entry("recipients", email_recipients)
email_lut.add_entry("update_frequency", email_update_frequency)

### General LUT ###
slice_thickness_um = LUTField(
    "Slice Thickness (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "Thickness of the laser cut slice in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
max_slice_num = LUTField(
    "Max Slice Number",
    "",
    ctk.Entry,
    {"dtype": int},
    "The maximum slice number to cut. The experiment will stop after this slice number is complete.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
pre_tilt_deg = LUTField(
    "Pre-Tilt Angle (deg)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The glancing angle between the sample top surface and the stage plate, in degrees. "
    "It sets the Y part of the Z move and the face angle. Use 0.0 for sectioning axis Y-.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
sectioning_axis = LUTField(
    "Sectioning Axis",
    "Z",
    ctk.MenuButton,
    {"options": sectioning_axes, "dtype": str},
    "The direction the cut face recedes. Z: laser-style sectioning along the top-surface normal "
    "(the stage Z move brings the face back). Y-: sectioning along stage -Y, "
    "which needs pre_tilt_deg 0.0.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
stage_translational_tol_um = LUTField(
    "Stage Translational Tolerance (um)",
    0.5,
    ctk.Entry,
    {"dtype": float},
    "The tolerance for translational stage movements in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
stage_angular_tol_deg = LUTField(
    "Stage Angular Tolerance (deg)",
    0.02,
    ctk.Entry,
    {"dtype": float},
    "The tolerance for angular stage movements in degrees.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
connection_host = LUTField(
    "Connection Host",
    "localhost",
    ctk.Entry,
    {"dtype": str},
    "The host of the connection to the SEM.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
connection_port = LUTField(
    "Connection Port",
    "",
    ctk.Entry,
    {"dtype": int},
    "The port of the connection to the SEM.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
ebsd_oem = LUTField(
    "EBSD OEM",
    "",
    ctk.MenuButton,
    {"options": ["EDAX", "Oxford", "null"], "dtype": str},
    "The OEM of the EBSD system being used.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
eds_oem = LUTField(
    "EDS OEM",
    "",
    ctk.MenuButton,
    {"options": ["EDAX", "Oxford", "null"], "dtype": str},
    "The OEM of the EDS system being used.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
exp_dir = LUTField(
    "Experiment Directory",
    "./",
    ctk.PathEntry,
    {"directory": True},
    "The directory where the experiment data is saved.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
h5_log_name = LUTField(
    "H5 Log Name",
    "log",
    ctk.Entry,
    {"dtype": str},
    "The name of the HDF5 log file.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
step_count = LUTField(
    "Step Count",
    0,
    ctk.Entry,
    {"dtype": int},
    "The number of steps in the experiment.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
stage_update_mode = LUTField(
    "Stage Update Mode",
    "every_slice",
    ctk.MenuButton,
    {"options": stage_update_modes, "dtype": str},
    "every_slice: the stage takes up the whole advance each slice. "
    "never: the stage stays put, the FIB pattern advances, and image, EBSD and EDS steps "
    "follow the cut face with track_cut_face. Each fib step then needs a pattern advance.",
    str,
    tbt.Limit(min=1.3, max=max(VERSIONS)),
)
general_lut = LUT("general")
general_lut.add_entry("slice_thickness_um", deepcopy(slice_thickness_um))
general_lut.add_entry("max_slice_num", deepcopy(max_slice_num))
general_lut.add_entry("pre_tilt_deg", deepcopy(pre_tilt_deg))
general_lut.add_entry("sectioning_axis", deepcopy(sectioning_axis))
general_lut.add_entry("stage_update_mode", deepcopy(stage_update_mode))
general_lut.add_entry(
    "stage_translational_tol_um", deepcopy(stage_translational_tol_um)
)
general_lut.add_entry("stage_angular_tol_deg", deepcopy(stage_angular_tol_deg))
general_lut.add_entry("connection_host", deepcopy(connection_host))
general_lut.add_entry("connection_port", deepcopy(connection_port))
general_lut.add_entry("EBSD_OEM", deepcopy(ebsd_oem))
general_lut.add_entry("EDS_OEM", deepcopy(eds_oem))
general_lut.add_entry("exp_dir", deepcopy(exp_dir))
general_lut.add_entry("h5_log_name", deepcopy(h5_log_name))
general_lut.add_entry("email_update_settings", deepcopy(email_lut))
general_lut.add_entry("EDAX_settings", deepcopy(edax_settings_lut))
general_lut.add_entry("step_count", deepcopy(step_count))

### STAGE ###
x_mm = LUTField(
    "Start X Position (mm)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The starting X position of the laser cut.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
y_mm = LUTField(
    "Start Y Position (mm)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The starting Y position of the laser cut.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
z_mm = LUTField(
    "Start Z Position (mm)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The starting Z position of the laser cut.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
t_deg = LUTField(
    "Start T Position (°)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The starting T position of the laser cut.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
r_deg = LUTField(
    "Start R Position (°)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The starting R position of the laser cut.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
rotation_side = LUTField(
    "Rotation Side",
    rotation_sides[-1],
    ctk.MenuButton,
    {"options": rotation_sides, "dtype": str},
    "Whether the sample pretilt is in the laser position or the FIB position.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
initial_pos_lut = LUT("initial_position")
initial_pos_lut.add_entry("x_mm", x_mm)
initial_pos_lut.add_entry("y_mm", y_mm)
initial_pos_lut.add_entry("z_mm", z_mm)
initial_pos_lut.add_entry("t_deg", t_deg)
initial_pos_lut.add_entry("r_deg", r_deg)
stage_lut = LUT("stage")
stage_lut.add_entry("rotation_side", rotation_side)
stage_lut.add_entry("initial_position", initial_pos_lut)

### COMMON ###
step_name = LUTField(
    "Step Name",
    "",
    ctk.Entry,
    {"dtype": str},
    "The name of the step.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
step_number = LUTField(
    "Step Number",
    "",
    ctk.Entry,
    {"state": "disabled", "dtype": int},
    "The number of the step in the sequence of steps.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
step_type = LUTField(
    "Step Type",
    "",
    ctk.Entry,
    {"state": "disabled", "dtype": str},
    "The step type.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
frequency = LUTField(
    "Frequency",
    1,
    ctk.Entry,
    {"dtype": int},
    "The frequency that this step is activated (i.e. 1 means every slice, 2 means every other slice, etc.).",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
common_lut = LUT("step_general")
common_lut.add_entry("step_name", step_name)
common_lut.add_entry("step_number", step_number)
common_lut.add_entry("step_type", step_type)
common_lut.add_entry("frequency", frequency)
common_lut.add_entry("stage", stage_lut)

### AUTO_CB ###
left = LUTField(
    "Left Fraction",
    "",
    ctk.Entry,
    {"dtype": float},
    "Fractional position (of the entire image) for the left edge of the reduced area for auto contrast and brightness adjustment. Empty/None/null for all fractions turns off ACB.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
width = LUTField(
    "Width Fraction",
    "",
    ctk.Entry,
    {"dtype": float},
    "The fractional width (of the entire image) to use for auto contrast and brightness. Empty/None for all fractions turns off ACB.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
top = LUTField(
    "Top Fraction",
    "",
    ctk.Entry,
    {"dtype": float},
    "Fractional position (of the entire image) for the top edge of the reduced area for auto contrast and brightness adjustment. Empty/None for all fractions turns off ACB.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
height = LUTField(
    "Height Fraction",
    "",
    ctk.Entry,
    {"dtype": float},
    "The fractional height (of the entire image) to use for auto contrast and brightness. Empty/None for all fractions turns off ACB.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
auto_cb_lut = LUT("auto_cb")
auto_cb_lut.add_entry("left", left)
auto_cb_lut.add_entry("width", width)
auto_cb_lut.add_entry("top", top)
auto_cb_lut.add_entry("height", height)

### BEAM ###
beam_type = LUTField(
    "Beam Type",
    beam_types[-1],
    ctk.MenuButton,
    {"options": beam_types, "dtype": str},
    "The type of beam used to acquire the image.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
voltage_kv = LUTField(
    "Beam Voltage (kV)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The voltage of the beam in keV.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
voltage_tol_kv = LUTField(
    "Beam Voltage Tolerance (kV)",
    0.1,
    ctk.Entry,
    {"dtype": float},
    "The tolerance of the beam voltage in kV.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
current_na = LUTField(
    "Beam Current (nA)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The current of the beam in nA.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
current_tol_na = LUTField(
    "Beam Current Tolerance (nA)",
    0.5,
    ctk.Entry,
    {"dtype": float},
    "The tolerance of the beam current in nA.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
hfw_mm = LUTField(
    "Horizontal Field Width (mm)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The horizontal field width of the image in mm.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
working_dist_mm = LUTField(
    "Working Distance (mm)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The working distance of the image in mm.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
dynamic_focus = LUTField(
    "Use Dynamic Focus",
    False,
    ctk.Checkbutton,
    {"offvalue": False, "onvalue": True, "bd": 0, "dtype": bool},
    "Whether to use dynamic focusing.",
    bool,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
tilt_correction = LUTField(
    "Use Tilt Correction",
    False,
    ctk.Checkbutton,
    {"offvalue": False, "onvalue": True, "bd": 0, "dtype": bool},
    "Whether to use tilt correction.",
    bool,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
beam_lut = LUT("beam")
beam_lut.add_entry("type", beam_type)
beam_lut.add_entry("voltage_kv", voltage_kv)
beam_lut.add_entry("voltage_tol_kv", voltage_tol_kv)
beam_lut.add_entry("current_na", current_na)
beam_lut.add_entry("current_tol_na", current_tol_na)
beam_lut.add_entry("hfw_mm", hfw_mm)
beam_lut.add_entry("working_dist_mm", working_dist_mm)
beam_lut.add_entry("dynamic_focus", dynamic_focus)
beam_lut.add_entry("tilt_correction", tilt_correction)

### LASER ###
laser_pulse_wavelength_nm = LUTField(
    "Wavelength (nm)",
    wavelengths[-1],
    ctk.MenuButton,
    {"options": wavelengths, "dtype": int},
    "The wavelength of the laser.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pulse_divider = LUTField(
    "Pulse Divider",
    "",
    ctk.Entry,
    {"dtype": int},
    "Determines the repetition rate of the laser.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pulse_energy_uj = LUTField(
    "Energy (uJ)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The energy of the laser pulse in microjoules.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pulse_polarization = LUTField(
    "Polarization",
    polarizations[0],
    ctk.MenuButton,
    {"options": polarizations, "dtype": str},
    "The polarization of the laser.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_objective_position_mm = LUTField(
    "Objective Position (mm)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The position of the objective lens in millimeters.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_passes = LUTField(
    "Passes",
    "",
    ctk.Entry,
    {"dtype": int},
    "The number of passes the laser will make.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_size_x_um = LUTField(
    "Size X (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The size of the box in the X direction in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_size_y_um = LUTField(
    "Size Y (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The size of the box in the Y direction in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_pitch_x_um = LUTField(
    "Pitch X (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The pitch of the box in the X direction in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_pitch_y_um = LUTField(
    "Pitch Y (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The pitch of the box in the Y direction in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_scan_type = LUTField(
    "Scan Type",
    laser_scan_types_box[-1],
    ctk.MenuButton,
    {"options": laser_scan_types_box, "dtype": str},
    "The type of scan to perform.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_coordinate_ref = LUTField(
    "Coordinate Reference",
    coordinate_refs[-1],
    ctk.MenuButton,
    {"options": coordinate_refs, "dtype": str},
    "The reference coordinate for the scan.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_size_um = LUTField(
    "Size (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The size of the line in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_pitch_um = LUTField(
    "Pitch (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The pitch of the line in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_rotation_deg = LUTField(
    "Scan Rotation (deg)",
    0.0,
    ctk.Entry,
    {"dtype": float},
    "The rotation of the scan in degrees.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_mode = LUTField(
    "Mode",
    laser_pattern_modes[-1],
    ctk.MenuButton,
    {"options": laser_pattern_modes, "dtype": str},
    "The mode of the laser.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_pulses_per_pixel = LUTField(
    "Pulses Per Pixel",
    "",
    ctk.Entry,
    {"dtype": int},
    "The number of pulses per pixel (only matters for fine).",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pattern_pixel_dwell_ms = LUTField(
    "Pixel Dwell Time (ms)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The dwell time of the laser in milliseconds (only matters for coarse).",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_beam_shift_x_um = LUTField(
    "Beam Shift X (um)",
    0.0,
    ctk.Entry,
    {"dtype": float},
    "The beam shift in the X direction in micrometers. Is applied on top of the hardware shift (i.e. it is applied in addition to any 'Beam Centering' values).",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_beam_shift_y_um = LUTField(
    "Beam Shift Y (um)",
    0.0,
    ctk.Entry,
    {"dtype": float},
    "The beam shift in the Y direction in micrometers. Is applied on top of the hardware shift (i.e. it is applied in addition to any 'Beam Centering' values).",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_pulse_lut = LUT("pulse")
laser_pulse_lut.add_entry("wavelength_nm", laser_pulse_wavelength_nm)
laser_pulse_lut.add_entry("divider", laser_pulse_divider)
laser_pulse_lut.add_entry("energy_uj", laser_pulse_energy_uj)
laser_pulse_lut.add_entry("polarization", laser_pulse_polarization)
laser_line_pattern_lut = LUT("line")
laser_line_pattern_lut.add_entry("passes", laser_pattern_passes)
laser_line_pattern_lut.add_entry("size_um", laser_pattern_size_um)
laser_line_pattern_lut.add_entry("pitch_um", laser_pattern_pitch_um)
laser_line_pattern_lut.add_entry("scan_type", laser_pattern_scan_type)
laser_box_pattern_lut = LUT("box")
laser_box_pattern_lut.add_entry("passes", laser_pattern_passes)
laser_box_pattern_lut.add_entry("size_x_um", laser_pattern_size_x_um)
laser_box_pattern_lut.add_entry("size_y_um", laser_pattern_size_y_um)
laser_box_pattern_lut.add_entry("pitch_x_um", laser_pattern_pitch_x_um)
laser_box_pattern_lut.add_entry("pitch_y_um", laser_pattern_pitch_y_um)
laser_box_pattern_lut.add_entry("scan_type", laser_pattern_scan_type)
laser_box_pattern_lut.add_entry("coordinate_ref", laser_pattern_coordinate_ref)
laser_pattern_type_lut = LUT("type")
laser_pattern_type_lut.add_entry("box", laser_box_pattern_lut)
laser_pattern_type_lut.add_entry("line", laser_line_pattern_lut)
laser_pattern_lut = LUT("pattern")
laser_pattern_lut.add_entry("type", laser_pattern_type_lut)
laser_pattern_lut.add_entry("rotation_deg", laser_pattern_rotation_deg)
laser_pattern_lut.add_entry("mode", laser_pattern_mode)
laser_pattern_lut.add_entry("pulses_per_pixel", laser_pattern_pulses_per_pixel)
laser_pattern_lut.add_entry("pixel_dwell_ms", laser_pattern_pixel_dwell_ms)
laser_beam_shift_lut = LUT("beam_shift")
laser_beam_shift_lut.add_entry("x_um", laser_beam_shift_x_um)
laser_beam_shift_lut.add_entry("y_um", laser_beam_shift_y_um)
laser_lut = LUT("laser")
laser_lut.add_entry("step_general", deepcopy(common_lut))
laser_lut.add_entry("pulse", deepcopy(laser_pulse_lut))
laser_lut.add_entry("objective_position_mm", deepcopy(laser_objective_position_mm))
laser_lut.add_entry("beam_shift", deepcopy(laser_beam_shift_lut))
laser_lut.add_entry("pattern", deepcopy(laser_pattern_lut))
# Laser should have a step type and name of laser

### IMAGE ###
detector_type = LUTField(
    "Detector Type",
    detector_types[-1],
    ctk.MenuButton,
    {"options": detector_types, "dtype": str},
    "The type of detector used to acquire the image.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
detector_mode = LUTField(
    "Detector Mode",
    detector_modes[-1],
    ctk.MenuButton,
    {"options": detector_modes, "dtype": str},
    "The mode of the detector used to acquire the image.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
brightness_fraction = LUTField(
    "Brightness Fraction",
    "",
    ctk.Entry,
    {"dtype": float},
    "(If auto contrast/brightness is False) The fractional brightness value to use.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
contrast_fraction = LUTField(
    "Contrast Fraction",
    "",
    ctk.Entry,
    {"dtype": float},
    "(If auto contrast/brightness is False) The fractional contrast value to use.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
image_rotation_deg = LUTField(
    "Scan Rotation (deg)",
    0.0,
    ctk.Entry,
    {"dtype": float},
    "The rotation of the scan in degrees.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
image_dwell_time_us = LUTField(
    "Dwell Time (us)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The dwell time of the image in microseconds.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
image_resolution = LUTField(
    "Resolution",
    resolutions[-1],
    ctk.EntryMenuButton,
    {"options": resolutions, "dtype": str},
    "The resolution of the image. Can be a present or custom resolution.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
image_bit_depth = LUTField(
    "Bit Depth",
    bit_depths[0],
    ctk.MenuButton,
    {"options": bit_depths, "dtype": int},
    "The bit depth of the image.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
detector_lut = LUT("detector")
detector_lut.add_entry("type", detector_type)
detector_lut.add_entry("mode", detector_mode)
detector_lut.add_entry("brightness", brightness_fraction)
detector_lut.add_entry("contrast", contrast_fraction)
detector_lut.add_entry("auto_cb", auto_cb_lut)
scan_lut = LUT("scan")
scan_lut.add_entry("rotation_deg", image_rotation_deg)
scan_lut.add_entry("dwell_time_us", image_dwell_time_us)
scan_lut.add_entry("resolution", image_resolution)
image_lut = LUT("image")
image_lut.add_entry("step_general", deepcopy(common_lut))
image_lut.add_entry("beam", deepcopy(beam_lut))
image_lut.add_entry("detector", deepcopy(detector_lut))
image_lut.add_entry("scan", deepcopy(scan_lut))
image_lut.add_entry("bit_depth", deepcopy(image_bit_depth))
# Image should have a step type and name of image

### EDS ###
eds_lut = LUT("eds")
eds_lut.add_entry("step_general", deepcopy(common_lut))
eds_lut.add_entry("beam", deepcopy(beam_lut))
eds_lut.add_entry("detector", deepcopy(detector_lut))
eds_lut.add_entry("scan", deepcopy(scan_lut))
eds_lut.add_entry("bit_depth", deepcopy(image_bit_depth))
# EDS should be electron beam types only, and should have a step type and name of eds

### EBSD ###
ebsd_concurrent_eds = LUTField(
    "Concurrent EDS",
    False,
    ctk.Checkbutton,
    {"offvalue": False, "onvalue": True, "bd": 0, "dtype": bool},
    "Whether to acquire EDS data concurrently with the EBSD data.",
    bool,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
edax_x_start_um = LUTField(
    "X Start (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The starting X position of the EBSD scan in micrometers.",
    float,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_y_start_um = LUTField(
    "Y Start (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The starting Y position of the EBSD scan in micrometers.",
    float,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_x_size_um = LUTField(
    "X Size (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The horizontal span of the EBSD scan in micrometers.",
    float,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_y_size_um = LUTField(
    "Y Size (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The vertical span of the EBSD scan in micrometers.",
    float,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_step_size_um = LUTField(
    "Step Size (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The step size of the EBSD scan in micrometers.",
    float,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_grid_type = LUTField(
    "Grid Type",
    ebsd_grid_types[-1],
    ctk.MenuButton,
    {"dtype": str, "options": ebsd_grid_types},
    "The type of grid to use for the EBSD scan. 0 is hexagonal, 1 is square.",
    str,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_save_patterns = LUTField(
    "Save Patterns",
    False,
    ctk.Checkbutton,
    {"offvalue": False, "onvalue": True, "bd": 0, "dtype": bool},
    "Whether to save the patterns.",
    bool,
    tbt.Limit(min=1.1, max=max(VERSIONS)),
)
edax_scan_box_lut = LUT("scan_box")
edax_scan_box_lut.add_entry("x_start_um", edax_x_start_um)
edax_scan_box_lut.add_entry("y_start_um", edax_y_start_um)
edax_scan_box_lut.add_entry("x_size_um", edax_x_size_um)
edax_scan_box_lut.add_entry("y_size_um", edax_y_size_um)
edax_scan_box_lut.add_entry("step_size_um", edax_step_size_um)
edax_params_lut = LUT("edax_settings")
edax_params_lut.add_entry("scan_box", edax_scan_box_lut)
edax_params_lut.add_entry("grid_type", edax_grid_type)
edax_params_lut.add_entry("save_patterns", edax_save_patterns)
ebsd_lut = LUT("ebsd")
ebsd_lut.add_entry("step_general", deepcopy(common_lut))
ebsd_lut.add_entry("beam", deepcopy(beam_lut))
ebsd_lut.add_entry("detector", deepcopy(detector_lut))
ebsd_lut.add_entry("scan", deepcopy(scan_lut))
ebsd_lut.add_entry("bit_depth", deepcopy(image_bit_depth))
ebsd_lut.add_entry("concurrent_EDS", deepcopy(ebsd_concurrent_eds))
ebsd_lut.add_entry("edax_settings", deepcopy(edax_params_lut))
# EBSD should be electron beam types only, and should have a step type and name of ebsd

### PFIB ###
center_x_um = LUTField(
    "Center X (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The X coordinate of the center of the milling pattern.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
center_y_um = LUTField(
    "Center Y (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The Y coordinate of the center of the milling pattern.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
width_um = LUTField(
    "Width (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The width of the rectangle in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
height_um = LUTField(
    "Height (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The height of the rectangle in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
depth_um = LUTField(
    "Depth (um)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The depth of the rectangle in micrometers.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
scan_direction = LUTField(
    "Scan Direction",
    fib_scan_dirs[-1],
    ctk.MenuButton,
    {"options": fib_scan_dirs, "dtype": str},
    "The direction of the scan.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
scan_type = LUTField(
    "Scan Type",
    fib_scan_types[-1],
    ctk.MenuButton,
    {"options": fib_scan_types, "dtype": str},
    "The type of scan to perform.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
dwell_us = LUTField(
    "Mill Dwell Time (us)",
    "",
    ctk.Entry,
    {"dtype": float},
    "The dwell time of the mill in microseconds.",
    float,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
repeats = LUTField(
    "Pattern Repeats",
    "",
    ctk.Entry,
    {"dtype": int},
    "The number of times to repeat the pattern.",
    int,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
recipe_file = LUTField(
    "Image Processing Recipe",
    "",
    ctk.PathEntry,
    {"directory": False, "defaultextension": ".py"},
    "The recipe to use for image processing. Must be a python (.py) file.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
mask_file = LUTField(
    "Mask File",
    "",
    ctk.PathEntry,
    {"directory": False, "defaultextension": ".tif"},
    "During this step, the mask file to use for milling will be saved (and overwritten) in this location. Should be a tiff (.tif) file. All masks will be saved automatically during the experiment.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
application_file = LUTField(
    "Mill Pattern Preset",
    "",
    ctk.EntryMenuButton,
    {"options": [], "dtype": str},
    "The preset (application file) to use for milling. Type a name, or sync options from the microscope to choose from its application files.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_center_lut = LUT("center")
fib_center_lut.add_entry("x_um", center_x_um)
fib_center_lut.add_entry("y_um", center_y_um)
fib_rectangle_pattern_lut = LUT("rectangle")
fib_rectangle_pattern_lut.add_entry("center", fib_center_lut)
fib_rectangle_pattern_lut.add_entry("width_um", width_um)
fib_rectangle_pattern_lut.add_entry("height_um", height_um)
fib_rectangle_pattern_lut.add_entry("depth_um", depth_um)
fib_rectangle_pattern_lut.add_entry("scan_direction", scan_direction)
fib_rectangle_pattern_lut.add_entry("scan_type", scan_type)
fib_selected_pattern_lut = LUT("selected_area")
fib_selected_pattern_lut.add_entry("dwell_us", dwell_us)
fib_selected_pattern_lut.add_entry("repeats", repeats)
fib_selected_pattern_lut.add_entry("recipe_file", recipe_file)
fib_selected_pattern_lut.add_entry("mask_file", mask_file)
fib_pattern_type_lut = LUT("type")
fib_pattern_type_lut.add_entry("rectangle", fib_rectangle_pattern_lut)
fib_pattern_type_lut.add_entry("regular_cross_section", fib_rectangle_pattern_lut)
fib_pattern_type_lut.add_entry("cleaning_cross_section", fib_rectangle_pattern_lut)
fib_pattern_type_lut.add_entry("selected_area", fib_selected_pattern_lut)
fib_pattern_lut = LUT("pattern")
fib_pattern_lut.add_entry("application_file", application_file)
fib_pattern_lut.add_entry("type", fib_pattern_type_lut)
fib_mill_lut = LUT("mill")
fib_mill_lut.add_entry("beam", beam_lut)
fib_mill_lut.add_entry("pattern", fib_pattern_lut)
fib_image_lut = LUT("image")
fib_image_lut.add_entry("beam", beam_lut)
fib_image_lut.add_entry("detector", detector_lut)
fib_image_lut.add_entry("scan", scan_lut)
fib_image_lut.add_entry("bit_depth", image_bit_depth)
fib_lut = LUT("fib")
fib_lut.add_entry("step_general", deepcopy(common_lut))
fib_lut.add_entry("image", deepcopy(fib_image_lut))
fib_lut.add_entry("mill", deepcopy(fib_mill_lut))
# FIB should be ion beam types only, dynamic focus should be off, and tilt correction should be off, and step type and name should be fib

### Custom step ###
custom_executable_path = LUTField(
    "Executable Path",
    "",
    ctk.PathEntry,
    {"directory": False, "operation": "open"},
    "The path to the executable to run. For python, this would be the location of the python executable.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
custom_script_path = LUTField(
    "Custom Script Path",
    "",
    ctk.PathEntry,
    {"directory": False, "operation": "open"},
    "The path to the custom script to run.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
custom_lut = LUT("custom")
custom_lut.add_entry("step_general", deepcopy(common_lut))
custom_lut.add_entry("executable_path", deepcopy(custom_executable_path))
custom_lut.add_entry("script_path", deepcopy(custom_script_path))
# Custom should have a step type and name of custom

# Apply edits to luts based on step type (enforce names/types, disable/enable fields, etc.)
laser_lut["step_general"]["step_type"] = LUTField(
    "Step Type",
    "laser",
    ctk.Entry,
    {"state": "disabled", "dtype": str},
    "The step type.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
laser_lut["step_general"]["step_name"] = LUTField(
    "Step Name",
    "laser",
    ctk.Entry,
    {"dtype": str},
    "The name of the step.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
image_lut["step_general"]["step_type"] = LUTField(
    "Step Type",
    "image",
    ctk.Entry,
    {"state": "disabled", "dtype": str},
    "The step type.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
image_lut["step_general"]["step_name"] = LUTField(
    "Step Name",
    "image",
    ctk.Entry,
    {"dtype": str},
    "The name of the step.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
eds_lut["step_general"]["step_type"] = LUTField(
    "Step Type",
    "eds",
    ctk.Entry,
    {"state": "disabled", "dtype": str},
    "The step type.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
eds_lut["step_general"]["step_name"] = LUTField(
    "Step Name",
    "eds",
    ctk.Entry,
    {"dtype": str},
    "The name of the step.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
eds_lut["beam"]["type"] = LUTField(
    "Beam Type",
    beam_types[0],
    ctk.MenuButton,
    {"options": beam_types, "dtype": str, "state": "disabled"},
    "The type of beam used to acquire the image.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
ebsd_lut["step_general"]["step_type"] = LUTField(
    "Step Type",
    "ebsd",
    ctk.Entry,
    {"state": "disabled", "dtype": str},
    "The step type.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
ebsd_lut["step_general"]["step_name"] = LUTField(
    "Step Name",
    "ebsd",
    ctk.Entry,
    {"dtype": str},
    "The name of the step.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
ebsd_lut["beam"]["type"] = LUTField(
    "Beam Type",
    beam_types[0],
    ctk.MenuButton,
    {"options": beam_types, "dtype": str, "state": "disabled"},
    "The type of beam used to acquire the image.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["step_general"]["step_type"] = LUTField(
    "Step Type",
    "fib",
    ctk.Entry,
    {"state": "disabled", "dtype": str},
    "The step type.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["step_general"]["step_name"] = LUTField(
    "Step Name",
    "fib",
    ctk.Entry,
    {"dtype": str},
    "The name of the step.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["image"]["beam"]["type"] = LUTField(
    "Beam Type",
    beam_types[1],
    ctk.MenuButton,
    {"options": beam_types, "dtype": str, "state": "disabled"},
    "The type of beam used to acquire the image.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["image"]["beam"]["dynamic_focus"] = LUTField(
    "Use Dynamic Focus",
    False,
    ctk.Checkbutton,
    {
        "offvalue": False,
        "onvalue": True,
        "bd": 0,
        "dtype": bool,
        "state": "disabled",
    },
    "Whether to use dynamic focusing.",
    bool,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["image"]["beam"]["tilt_correction"] = LUTField(
    "Use Tilt Correction",
    False,
    ctk.Checkbutton,
    {
        "offvalue": False,
        "onvalue": True,
        "bd": 0,
        "dtype": bool,
        "state": "disabled",
    },
    "Whether to use tilt correction.",
    bool,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["mill"]["beam"]["type"] = LUTField(
    "Beam Type",
    beam_types[1],
    ctk.MenuButton,
    {"options": beam_types, "dtype": str, "state": "disabled"},
    "The type of beam used to acquire the image.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["mill"]["beam"]["dynamic_focus"] = LUTField(
    "Use Dynamic Focus",
    False,
    ctk.Checkbutton,
    {
        "offvalue": False,
        "onvalue": True,
        "bd": 0,
        "dtype": bool,
        "state": "disabled",
    },
    "Whether to use dynamic focusing.",
    bool,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
fib_lut["mill"]["beam"]["tilt_correction"] = LUTField(
    "Use Tilt Correction",
    False,
    ctk.Checkbutton,
    {
        "offvalue": False,
        "onvalue": True,
        "bd": 0,
        "dtype": bool,
        "state": "disabled",
    },
    "Whether to use tilt correction.",
    bool,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
custom_lut["step_general"]["step_type"] = LUTField(
    "Step Type",
    "custom",
    ctk.Entry,
    {"state": "disabled", "dtype": str},
    "The step type.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)
custom_lut["step_general"]["step_name"] = LUTField(
    "Step Name",
    "custom",
    ctk.Entry,
    {"dtype": str},
    "The name of the step.",
    str,
    tbt.Limit(min=1.0, max=max(VERSIONS)),
)


### Version 1.3 step_general blocks: track_cut_face, alignment, autofocus ###
_V13 = tbt.Limit(min=1.3, max=max(VERSIONS))


def _checkbox(label: str, default: bool, help_text: str) -> LUTField:
    """A true/false key. The default equals the parser's, so a fresh step is unchanged."""
    return LUTField(
        label,
        default,
        ctk.Checkbutton,
        {"offvalue": False, "onvalue": True, "bd": 0, "dtype": bool},
        help_text,
        bool,
        _V13,
    )


def _optional_entry(label: str, help_text: str, dtype: type) -> LUTField:
    return LUTField(label, "", ctk.Entry, {"dtype": dtype}, help_text, dtype, _V13)


def _optional_menu(label: str, help_text: str, options, dtype: type) -> LUTField:
    return LUTField(
        label,
        "",
        ctk.MenuButton,
        {"options": options, "dtype": str},
        help_text,
        dtype,
        _V13,
    )


track_cut_face = _checkbox(
    "Track Cut Face",
    True,
    "Follow the receding cut face when the stage does not take up the advance "
    "(stage update mode never): the working distance changes by +slice * cos(alpha) per slice, "
    "and the EDAX scan box y_start by -slice * tan(alpha). On by default. Uncheck it on a step "
    "that images with the ion beam, because only an electron-beam step can track the cut face.",
)

edax_box_sign = _optional_menu(
    "EDAX Box Sign",
    "Temporary. 1 (default) moves the EDAX scan box y_start by -slice * tan(alpha) per "
    "slice. -1 moves it by +slice * tan(alpha). Set by hardware testing.",
    pattern_advance_signs,
    int,
)

alignment_lut = LUT("alignment")
alignment_lut.add_entry(
    "enabled",
    LUTField(
        "Enabled",
        False,
        ctk.Checkbutton,
        {"offvalue": False, "onvalue": True, "bd": 0, "dtype": bool},
        "Hold the field of view with template matching before the step's operation.",
        bool,
        _V13,
    ),
)
alignment_lut.add_entry(
    "reference_image_path",
    LUTField(
        "Reference Image",
        "",
        ctk.PathEntry,
        {"dtype": str, "directory": False, "operation": "open"},
        "The full reference image the step's alignment images are matched against. Required when enabled.",
        str,
        _V13,
    ),
)
alignment_lut.add_entry(
    "reference_patch_path",
    LUTField(
        "Reference Patch",
        "",
        ctk.PathEntry,
        {"dtype": str, "directory": False, "operation": "open"},
        "The patch cut from the reference image that is searched for in each new image. Required when enabled.",
        str,
        _V13,
    ),
)
alignment_lut.add_entry(
    "match_threshold",
    _optional_entry(
        "Match Threshold",
        "The lowest template-match score (0 to 1) accepted. Empty: the default (0.85).",
        float,
    ),
)
alignment_lut.add_entry(
    "max_pixel_shift",
    _optional_entry(
        "Converged Below (px)",
        "The residual, in pixels of the alignment image, at which alignment counts as converged. Empty: the default (2.0).",
        float,
    ),
)
alignment_lut.add_entry(
    "max_iterations",
    _optional_entry(
        "Max Iterations",
        "The most image-match-shift rounds per slice. Empty: the default (3).",
        int,
    ),
)
alignment_lut.add_entry(
    "max_beam_shift_um",
    _optional_entry(
        "Max Beam Shift (um)",
        "The largest total beam shift allowed. Empty: the physical limit of the beam shift.",
        float,
    ),
)
alignment_lut.add_entry(
    "max_residual_for_pattern_shift_um",
    _optional_entry(
        "Max Residual for Pattern Shift (um)",
        "The largest final residual, in um, that a fib step may apply as a pattern shift. Empty: no limit.",
        float,
    ),
)
alignment_lut.add_entry(
    "use_beam_shift",
    _checkbox(
        "Use Beam Shift",
        True,
        "Correct the measured shift with the beam shift.",
    ),
)
alignment_lut.add_entry(
    "use_pattern_shift",
    _checkbox(
        "Use Pattern Shift",
        True,
        "Move the FIB pattern by the residual shift. Fib steps only.",
    ),
)
alignment_lut.add_entry(
    "save_debug_images",
    _checkbox(
        "Save Debug Images",
        True,
        "Save an overlay of each match, with the matched box drawn, to <parent>/alignment/<step name>/match_box.",
    ),
)
alignment_lut.add_entry(
    "save_debug_heatmap",
    _checkbox(
        "Save Score Maps",
        True,
        "Save the cross-correlation score map of each match as a PNG in <parent>/alignment/<step name>/heatmap. "
        "On by default. Uncheck it for a long run: each map costs a second template-match pass.",
    ),
)
alignment_lut.add_entry(
    "debug_dir",
    LUTField(
        "Debug Folder",
        "",
        ctk.PathEntry,
        {"dtype": str, "directory": True},
        "The parent folder for debug output. Alignment writes to <parent>/alignment/<step name>/ "
        "(subfolders match_box and heatmap), so you do not name it. Empty: <exp_dir>/debug.",
        str,
        _V13,
    ),
)

autofocus_lut = LUT("autofocus")
autofocus_lut.add_entry(
    "enabled",
    LUTField(
        "Enabled",
        False,
        ctk.Checkbutton,
        {"offvalue": False, "onvalue": True, "bd": 0, "dtype": bool},
        "Focus before the step's operation, starting from the predicted working distance.",
        bool,
        _V13,
    ),
)
autofocus_lut.add_entry(
    "method",
    LUTField(
        "Method",
        autofocus_methods[0],
        ctk.MenuButton,
        {"options": autofocus_methods, "dtype": str},
        "The autofocus routine. The only one today is sobel_bounded. Required when enabled.",
        str,
        _V13,
    ),
)
autofocus_lut.add_entry(
    "wd_guess",
    _optional_menu(
        "Working Distance Guess",
        "Where the search window centers. nominal_plus_advance: the predicted working distance. "
        "previous_plus_advance: the last autofocus result plus the predicted change since then. "
        "Empty: the default.",
        autofocus_wd_guesses,
        str,
    ),
)
autofocus_lut.add_entry(
    "search_range_mm",
    _optional_entry(
        "Search Range (mm)",
        "Half-width of the working-distance search window. Empty: the default.",
        float,
    ),
)
autofocus_lut.add_entry(
    "resolution_width_px",
    _optional_menu(
        "Frame Width (px)",
        "Width of the live frames scored. Empty: the default.",
        autofocus_resolution_widths,
        int,
    ),
)
autofocus_lut.add_entry(
    "hfw_mm",
    _optional_entry(
        "Horizontal Field Width (mm)",
        "Field width of the frames scored. Empty: the default.",
        float,
    ),
)
autofocus_lut.add_entry(
    "dwell_us",
    _optional_entry(
        "Dwell Time (us)", "Dwell time of the frames scored. Empty: the default.", float
    ),
)
autofocus_lut.add_entry(
    "tolerance_um",
    _optional_entry(
        "Tolerance (um)",
        "The working-distance resolution at which the search stops. Empty: the default.",
        float,
    ),
)
autofocus_lut.add_entry(
    "max_iterations",
    _optional_entry(
        "Max Iterations",
        "The most search evaluations per window. Empty: the default (15).",
        int,
    ),
)
autofocus_lut.add_entry(
    "save_frames",
    _checkbox(
        "Save Frames",
        False,
        "Save every frame the search scores to <exp_dir>/<step name>_autofocus/<slice>/, "
        "with the microscope metadata.",
    ),
)

pattern_advance_lut = LUT("advance")
pattern_advance_lut.add_entry(
    "axis",
    _optional_menu(
        "Advance Axis",
        "The pattern axis the pattern center moves along each slice (patterning frame, +y up). "
        "Required when the stage update mode is never.",
        pattern_advance_axes,
        str,
    ),
)
pattern_advance_lut.add_entry(
    "sign",
    _optional_menu(
        "Advance Sign",
        "1 or -1: the direction along the axis. Required when the stage update mode is never.",
        pattern_advance_signs,
        int,
    ),
)

# Electron-beam image, EBSD and EDS steps follow the cut face.
for _lut in (image_lut, ebsd_lut, eds_lut):
    _lut["step_general"].add_entry("track_cut_face", deepcopy(track_cut_face))
# The EDAX box exists only on EBSD steps.
ebsd_lut["step_general"].add_entry("edax_box_sign", deepcopy(edax_box_sign))
# Alignment applies to image, fib, EBSD and EDS steps. Autofocus skips fib steps.
for _lut in (image_lut, fib_lut, ebsd_lut, eds_lut):
    _lut["step_general"].add_entry("alignment", deepcopy(alignment_lut))
for _lut in (image_lut, ebsd_lut, eds_lut):
    _lut["step_general"].add_entry("autofocus", deepcopy(autofocus_lut))
# Pattern shift moves a FIB pattern, so only fib steps keep that key.
for _lut in (image_lut, ebsd_lut, eds_lut):
    _lut["step_general"]["alignment"].remove_entry("use_pattern_shift")
    _lut["step_general"]["alignment"].remove_entry("max_residual_for_pattern_shift_um")
fib_lut["mill"]["pattern"].add_entry("advance", deepcopy(pattern_advance_lut))


LUTs = {
    "general": general_lut,
    "laser": laser_lut,
    "image": image_lut,
    "fib": fib_lut,
    "eds": eds_lut,
    "ebsd": ebsd_lut,
    "custom": custom_lut,
}


class VersionedLUT:
    def __init__(self):
        self.versions = VERSIONS
        self._default_version = max(VERSIONS)
        self.LUTs = deepcopy(LUTs)

    def get_lut(self, step_type: str, version: Optional[str] = None) -> LUT:
        """Retrieve the LUT for the given version and step type.
        This is done by walking through the LUTs and removing the ones that don't match the version and the step type.
        If the version is not provided, the highest version is used.
        """
        if version is None:
            version = self._default_version
        if not any(version == v for v in self.versions):
            raise ValueError(
                f"Version {version} is not in the list of versions: {self.versions}"
            )
        if step_type.lower() not in self.LUTs:
            raise ValueError(
                f"Step type {step_type} is not in the list of step types: {list(self.LUTs.keys())}"
            )

        lut = deepcopy(self.LUTs[step_type.lower()])
        lut.flatten()
        items = list(lut.entries.items())
        for name, entry in items:
            if not ut.in_interval(version, entry.version, tbt.IntervalType.CLOSED):
                lut.remove_entry(name)
        lut.unflatten()
        lut._prune_empty()
        return lut


def get_lut(step_type: str, version: Optional[str] = None) -> LUT:
    """Retrieve the LUT for the given version and step type.
    This is done by walking through the LUTs and removing the ones that don't match the version and the step type.
    If the version is not provided, the highest version is used.
    """
    VLUT = VersionedLUT()
    return VLUT.get_lut(step_type, version)


if __name__ == "__main__":
    out_1_1 = get_lut("general", 1.1)
    print(out_1_1.keys())
    out_1_1.flatten()
    print(out_1_1.keys())
