# Example configuration

Below is an example valid two-step configuration `.yml` file containing two different imaging steps:

```yml
<!-- cmdrun sh -lc "cat ./working_two_step.yml" -->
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

> [!NOTE]
> Version `1.3` is specified ahead of the code. The [development status page](../../dev/status.md) tracks the implementation.

```yml
<!-- cmdrun sh -lc "cat ./no_stage_update.yml" -->
```