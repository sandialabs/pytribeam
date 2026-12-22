# Testing the Oxford wrapper on macOS

Whether pyTriBeam's Oxford code can drive AZtec from a Mac is unverified.
This page lists the checks, in order. Each stage has a pass condition. Stop at
the first stage that fails, and send back its output.

AZtec itself stays on its Windows PC. The Mac only runs pyTriBeam and talks to
AZtec over the network, the same way a support PC does.

## What the plugin DLL needs

These facts come from reading the shipped DLLs in `oxford_api/` (AZtec 6.1
plugin SDK):

| Fact | Evidence | What it means on a Mac |
|---|---|---|
| Built for .NET Framework 4.5.2 | `.NETFramework,Version=v4.5.2` in `OINA.Plugin.AcquisitionClient.dll` | needs a runtime that can load .NET Framework assemblies |
| Pure IL, AnyCPU | PE machine `0x14c`, CLR flags `0x9` (IL only, no 32-bit requirement), same for `log4net.dll` | runs on Apple Silicon (arm64) and Intel; no native Windows code |
| No Windows API calls | no `DllImport`, `kernel32`, `user32` or registry use | no blocker here |
| WCF client over TCP | references `System.ServiceModel`, `NetTcpBinding`, `DuplexClientBase`, endpoint `net.tcp://…/ZebraPluginServer/…`, port 22201 | **the main risk**: see below |

### CoreCLR or Mono

pythonnet 3 can host two runtimes on macOS:

- **CoreCLR** (.NET 8 or later). Microsoft's current runtime, with arm64
  support. It can load many .NET Framework assemblies, but it ships **no
  WCF**. The WCF client lives in separate NuGet packages
  (`System.ServiceModel.Primitives`, `System.ServiceModel.NetTcp`,
  `System.ServiceModel.Duplex`), which must be supplied by hand (stage 3).
  Those packages cover the NetTcp duplex client this DLL uses. They don't
  cover every WCF feature.
- **Mono.** It has its own partial `System.ServiceModel`. Its NetTcp duplex
  support is incomplete, and Mono is no longer developed. Use it only as a
  fallback.

An earlier summary of this work said .NET Framework code runs on a Mac "only
through Mono". That was incomplete. CoreCLR is the better first try, as long
as the WCF client packages are supplied.

### The likely hard blocker: authentication

WCF `NetTcpBinding` defaults to Transport security with Windows credentials
(Negotiate: Kerberos or NTLM). The DLL contains the strings `SecurityMode` and
`ReliableSession`. I could not read from the binary which security mode it
sets. If it uses Windows credentials, a Mac that is not joined to the Windows
domain will probably fail at connect time (stage 5). The AZtec server's
configuration decides this, not pyTriBeam.

## Stage 0: prerequisites

- [ ] A Mac with Python 3.8 to 3.11 and `uv`.
- [ ] The repo checked out on `external_oem_support`, then `uv sync`.
- [ ] The .NET 8 SDK (`brew install --cask dotnet-sdk`). Check with
      `dotnet --info`. The architecture it reports must match Python's
      (`python -c "import platform; print(platform.machine())"`).
- [ ] pythonnet. `pyproject.toml` installs it on Windows only
      (`sys_platform == 'win32'`), so install it by hand:
      `uv pip install "pythonnet>=3,<4"`.
- [ ] The plugin DLLs on the Mac. Copy the AZtec PC's plugin folder
      (`C:\Program Files\Oxford Instruments NanoAnalysis\Plugin`), or use
      `oxford_api/` in the repo. Then `export AZTEC_PLUGIN_DIR=<that folder>`.
      The default search paths in `_dotnet.py` are Windows paths only.

## Stage 1: everything that needs no .NET

```bash
uv run pytest tests/oxford -m detached -o tmp_path_retention_policy=failed
```

**Pass:** 0 failed. These tests run the wrapper against the in-process
simulator. They show the pure-Python side works on macOS, including the path
handling for a remote AZtec PC.

## Stage 2: start CoreCLR

```bash
uv run python -c "from pythonnet import load; load('coreclr'); import System; print(System.Environment.Version, System.Runtime.InteropServices.RuntimeInformation.OSArchitecture)"
```

**Pass:** it prints a version of 8 or later, and `Arm64` or `X64`.

If it fails, the runtime isn't installed or isn't found. Set `DOTNET_ROOT` to
the folder that `dotnet --info` reports, and retry.

## Stage 3: supply the WCF client

Build a throwaway .NET project outside the repo. Its only job is to collect
the WCF client DLLs and a runtime config in one folder:

```bash
mkdir -p ~/aztec_wcf && cd ~/aztec_wcf
dotnet new classlib -f net8.0 -n WcfHost
cd WcfHost
dotnet add package System.ServiceModel.Primitives
dotnet add package System.ServiceModel.NetTcp
dotnet add package System.ServiceModel.Duplex
dotnet add package log4net
dotnet publish -c Release -o ~/aztec_wcf/publish
```

Then create `~/aztec_wcf/publish/aztec.runtimeconfig.json`:

```json
{
  "runtimeOptions": {
    "tfm": "net8.0",
    "framework": { "name": "Microsoft.NETCore.App", "version": "8.0.0" },
    "rollForward": "LatestMajor"
  }
}
```

**Pass:** `~/aztec_wcf/publish` contains `System.ServiceModel.Primitives.dll`
and `System.ServiceModel.NetTcp.dll`.

The package versions are whatever NuGet picks today. Note them; nothing here
pins them.

## Stage 4: load the plugin assembly

Save this as `~/aztec_wcf/load_check.py`:

```python
import os
import sys

from pythonnet import load

publish = os.path.expanduser("~/aztec_wcf/publish")
load("coreclr", runtime_config=os.path.join(publish, "aztec.runtimeconfig.json"))

import clr  # noqa: E402

plugin_dir = os.environ["AZTEC_PLUGIN_DIR"]
sys.path[:0] = [publish, plugin_dir]  # WCF client first, then the plugin
for name in (
    "System.ServiceModel.Primitives",
    "System.ServiceModel.NetTcp",
    "System.ServiceModel.Duplex",
    "OINA.Plugin.AcquisitionClient",
):
    clr.AddReference(name)
    print("loaded", name)

import OINA.Plugin.AcquisitionClient as root  # noqa: E402

print("RectangleRegion:", root.RectangleRegion(0.1, 0.1, 0.5, 0.5))
print("Session type:", root.Session)
```

```bash
uv run python ~/aztec_wcf/load_check.py
```

**Pass:** all four `loaded` lines, then the `RectangleRegion(X = 0.1, …)`
text, then the `Session` type. This shows CoreCLR can load the plugin and
resolve its WCF types.

| Error | Meaning |
|---|---|
| `FileNotFoundException: System.ServiceModel, Version=4.0.0.0` | the .NET Framework facade isn't found; the WCF packages don't map onto it. Try adding the `System.ServiceModel.Http` package, then the Mono fallback |
| `TypeLoadException` naming a `System.ServiceModel` type | that type isn't in the CoreCLR WCF client; the plugin needs a feature the packages lack |
| `BadImageFormatException` | Python and .NET are different architectures (stage 0) |

## Stage 5: connect to AZtec (read only)

First check the network path from the Mac:

```bash
nc -vz <AZtec PC host> 22201
```

**Pass:** `succeeded`. Otherwise the AZtec PC's firewall blocks the port, or
AZtec isn't running.

pyTriBeam loads the runtime only when it first imports `clr`, and pythonnet
reads its choice from the environment. So point it at the runtime config, and
the wrapper needs no code change:

```bash
export PYTHONNET_RUNTIME=coreclr
export PYTHONNET_CORECLR_RUNTIME_CONFIG=~/aztec_wcf/publish/aztec.runtimeconfig.json
```

Unverified: that pythonnet 3 reads these two variable names. If stage 5 shows
the Mono or "no runtime" error, pass the runtime in code instead:
`AztecSession(..., pythonnet_runtime=("coreclr", {"runtime_config": path}))`.

The WCF client DLLs must also be on `sys.path` before the plugin loads, so
this check adds them itself. Save it as `~/aztec_wcf/connect_check.py`:

```python
import os
import sys

sys.path.insert(0, os.path.expanduser("~/aztec_wcf/publish"))

from pytribeam.external_oem.oxford.session import AztecSession  # noqa: E402

host = sys.argv[1]
with AztecSession(host) as az:
    print("ping:", az.ping())
    print("AZtec:", az.server_version, "client:", az.client_version)
    print("profiles:", [p.name for p in az.acquisition.profiles()])
    print("EBSD:", az.ebsd.name, az.ebsd.insertion_state())
    print("EDS:", az.eds.name, az.eds.insertion_state())
    print("projects:", [p.file_name for p in az.data.projects()])
```

```bash
uv run python ~/aztec_wcf/connect_check.py <AZtec PC host>
```

**Pass:** `ping: True`, AZtec's version, your profile names, and both detector
states. Nothing moves.

| Error | Meaning |
|---|---|
| `Nothing is listening at …` | the port check failed; see the `nc` step |
| an error naming Negotiate, SSPI, Kerberos, NTLM or `SecurityNegotiationException` | the authentication blocker above. Report it; pyTriBeam can't fix it from the client side |
| `PlatformNotSupportedException` | the CoreCLR WCF client lacks a feature the binding uses (for example a reliable-session or security option) |
| a timeout after the port check passed | the TCP connection opened but the WCF handshake stalled; often the same security mismatch |

Events matter too. AZtec reports acquisition, export and motion progress
through WCF duplex callbacks. Stage 5 doesn't prove those arrive. Stage 7
does.

## Stage 6: the read-only hardware tests

With the stage 5 variables still set, and `.env` filled in as for the
hardware session (`PYTRIBEAM_TEST_OEM=oxford`, the host and both profiles):

```bash
PYTHONPATH=~/aztec_wcf/publish uv run pytest tests/oxford -m oxford_hardware -v -o tmp_path_retention_policy=failed
```

**Pass:** `test_oxford_adapter_hardware.py` passes 7 of 7. The AutoScript
tests skip.

Unverified: that `PYTHONPATH` is enough for pythonnet to find the WCF DLLs
here. If the tests fail with stage 4's `FileNotFoundException`, the pytest
process didn't see them.

## Stage 7: preflight through the hardware check script

```bash
PYTHONPATH=~/aztec_wcf/publish uv run python scripts/oxford_hardware_check.py --exp-dir ~/pytribeam_runs/mac_1
```

**Pass:** `Preflight passed`. Preflight loads both profiles and waits for
AZtec's "profile loaded" event, so this is the first check that **duplex
callbacks reach the Mac**.

Only after this passes, and with someone watching the chamber, try one map:
`--allow-motion --slices 1`. That checks the long-running acquisition and
export events.

## What to send back

1. The first stage that failed, and its full output.
2. `dotnet --info` (the runtime section) and `uv run python -VV`.
3. The NuGet package versions from stage 3
   (`dotnet list ~/aztec_wcf/WcfHost package`).

## If CoreCLR fails at stage 4 or 5

- **Mono:** `brew install mono`, then rerun stages 4 and 5 with
  `load("mono")` (or `PYTHONNET_RUNTIME=mono`) and without the WCF packages.
  Mono brings its own `System.ServiceModel`. Its NetTcp duplex support is
  incomplete, so expect stage 7 to be the test that decides.
- **Otherwise:** run pyTriBeam's Oxford code on a Windows machine, the AZtec
  PC or a support PC, which is the supported setup today.

## What passing does not show

- Behaviour over a long run (many slices, large exports, reconnects).
- Anything that needs AutoScript. AutoScript is Windows-only, so a Mac can
  only ever run the Oxford side.
