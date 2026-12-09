# Example configuration

Below is an example valid two-step configuration `.yml` file containing two different imaging steps:

```yml
{{#include ./working_two_step.yml}}
```

## FIB slicing without stage updates (version `1.3`)

The next example slices 50 nm per slice with the FIB, and the stage never moves (`stage_update_mode: never`).
It has two steps, both at the same stage position:

1. **fib_slice** takes ion alignment images, beam-shifts the ion beam onto the fiducial, and mills a cleaning cross section.
   The pattern advances by $+0.05$ µm along the patterning y axis each slice, plus the final alignment residual.
2. **sem_image** aligns the electron beam on a second fiducial at the configured working distance.
   It then autofocuses on the cut face, starting from the last autofocus result plus the expected face advance, and saves the image.

The stage position, beam currents, pattern size, and file paths are placeholders. Replace them with values for your sample and microscope.
Make the reference images and fiducial patches before the run, with the same image settings as their steps.

```yml
{{#include ./no_stage_update.yml}}
```

## FIB-only EBSD on a pre-tilted holder (version `1.3`)

The next example follows the geometry of the FIB-only minimum working example: a 36° pre-tilted holder, 100 nm slices, and a stage that never moves.
The ion beam runs parallel to the pre-tilted surface and planes it, so **sectioning_axis** is **Z** (see [General Settings](../general/index.html)).

1. **fib_slice** mills at **t_deg** −2 with **fib_mill**. Its pattern advances 0.1 µm per slice along the patterning y axis, plus the alignment residual.
2. **sem_face** images the face face-on at **t_deg** 36 and the same rotation. Its face angle is $-36° + 36° = 0°$, so [track_cut_face](../steps/general/index.html#track_cut_face) adds 0.1 µm of working distance per slice.
3. **ebsd_map** maps the face at **t_deg** 34 after a 180° rotation, with **fsl_mill**. Its face angle is $36° + 34° = 70°$. Its working distance grows 34.2 nm per slice, and its EDAX scan box moves 274.7 nm toward $+y$ (down in EDAX) per slice.

The stage positions, beam currents, EDAX connection, and file paths are placeholders. Replace them with values for your sample and microscope.

> [!WARNING]
> This file has not run on a microscope, and no pytribeam run has tracked the cut face yet. Run [hardware check 10](../../dev/hardware_checks.md) before a long map series.

```yml
{{#include ./fib_only_ebsd.yml}}
```