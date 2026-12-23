# Testing the Oxford wrapper on macOS

pyTriBeam's Oxford code drives AZtec from a Mac through CoreCLR. Stage 7
passed on 2026-12-23 against AZtec 6.1 in simulation. This page lists the
checks, in order, with what each one found. Each stage has a pass condition. Stop at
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

### Authentication: not needed

The plugin builds its binding in `BindingHelper.GetBindingForAddress` as
`new NetTcpBinding(SecurityMode.None)` (read from the IL: `ldc.i4.0` before
the constructor call). It never enables a reliable session: it only sets
`ReliableSession.InactivityTimeout`. So the connection needs no Windows
credentials, and a Mac outside the Windows domain is not blocked by
authentication.

An earlier version of this page called authentication "the likely hard
blocker". That was a guess made before reading the IL. The IL shows
`SecurityMode.None`.

### The WCF members the plugin uses

`OINA.Plugin.AcquisitionClient.dll` references 18 types from
`System.ServiceModel`. It calls these members on them (read from its
MemberRef table):

| Type | Members |
|---|---|
| `DuplexClientBase<T>`, for 3 proxies | `.ctor(object callback, Binding, EndpointAddress)` |
| `ClientBase<T>` | `Channel`, `Abort()`, `Close()` |
| `NetTcpBinding` | `.ctor(SecurityMode)`, `ReaderQuotas`, `ReliableSession`, `MaxBufferPoolSize`, `MaxBufferSize`, `MaxReceivedMessageSize` |
| `Binding` | `OpenTimeout`, `CloseTimeout`, `SendTimeout`, `ReceiveTimeout` |
| `ReliableSession` | `InactivityTimeout` |
| `EndpointAddress` | `.ctor(Uri, AddressHeader[])` |

It also uses `CommunicationException`, `FaultException<T>` and the contract
attributes. The CoreCLR WCF packages must supply every member in this table.

## Stage 0: prerequisites

The commands below use bash/zsh syntax. In fish, write `export NAME=value`
as `set -gx NAME value` (this shell only) or `set -Ux NAME value` (every
fish shell from now on). Inline `NAME=value command` works in fish 3.1 and
later.

- [ ] A Mac with Python 3.8 to 3.11 and `uv`.
- [ ] The repo checked out on `external_oem_support`, then `uv sync`.
- [ ] The .NET 8 SDK (`brew install --cask dotnet-sdk`). Check with
      `dotnet --info`. The architecture it reports must match Python's
      (`python -c "import platform; print(platform.machine())"`).
- [ ] pythonnet. `pyproject.toml` installs it on Windows and macOS, so
      `uv sync` brings it.
- [ ] The plugin DLLs on the Mac. Copy the AZtec PC's plugin folder
      (`C:\Program Files\Oxford Instruments NanoAnalysis\Plugin`), or use
      `oxford_api/` in the repo. Then `export AZTEC_PLUGIN_DIR=<that folder>`,
      or set **Oxford_settings** / **dll_dir**. The default search paths in
      `_dotnet.py` are Windows paths only.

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

## Stage 3: build the WCF packages and the shim

```bash
uv run python -m pytribeam.external_oem.oxford.coreclr
```

This builds the two .NET projects in `oxford/wcf_projects/` into
`~/Library/Application Support/pytribeam/aztec_coreclr`
(`$AZTEC_CORECLR_DIR` overrides it; `--dir` builds somewhere else):

| Folder | Project | What it holds |
|---|---|---|
| `publish/` | `WcfHost` | the CoreCLR WCF client packages (`System.ServiceModel.Primitives`, `.NetTcp`, `.Duplex`) and log4net |
| `shim/` | `WcfShim` | `System.ServiceModel.dll`, the shim described below |
| `aztec.runtimeconfig.json` | | .NET 8 or any later major version |
| `versions.txt` | | the package versions NuGet chose |

The projects are copied to a temporary folder for the build, so no `bin` or
`obj` folders land in the repo. A rebuild replaces `publish/` and `shim/`.
The package versions are the latest stable release by default;
`--wcf-version <version>` pins them.

**Pass:** it ends with `Built into …`, after the package versions.

pyTriBeam uses that folder by itself from then on: CoreCLR with the runtime
config, and `shim/` then `publish/` ahead of the plugin folder on `sys.path`.
These variables still override the defaults: `PYTHONNET_RUNTIME` (with
`PYTHONNET_CORECLR_RUNTIME_CONFIG`), and `AZTEC_WCF_DIRS`.

### Why the shim exists

Both reasons were found on the Mac on 2026-12-23.

1. **A missing constructor.** The plugin builds its 3 WCF proxies with
   `DuplexClientBase<T>(object callback, Binding, EndpointAddress)`. The .NET
   Framework WCF has that constructor. The CoreCLR WCF packages do not, so
   every connect failed with `MissingMethodException` (stage 4b found it).
   The plugin finds WCF through an assembly named `System.ServiceModel`,
   version 4.0.0.0. The shim takes that name. It forwards 17 of the plugin's
   18 WCF types to the CoreCLR packages unchanged. For `DuplexClientBase<T>`,
   it defines a subclass of the package's class with the missing
   constructor, which wraps the callback in an `InstanceContext`.
2. **Stalled callbacks.** The plugin marks its callbacks
   `ConcurrencyMode.Reentrant`, and its status callback calls the server
   before it returns. On CoreCLR that stalled every reply for the plugin's
   600 s `SendTimeout` (stage 7). The shim sets the callbacks to `Multiple`.
   `AZTEC_CALLBACK_CONCURRENCY=Reentrant` keeps the plugin's own setting, to
   reproduce the stall.

Oxford's DLL is not modified. The shim is unsigned, and CoreCLR accepted it
for the plugin's strong-named reference.

## Stage 4: load the plugin assembly

Save this as `load_check.py`, outside the repo:

```python
import os
import sys

from pythonnet import load

from pytribeam.external_oem.oxford import coreclr  # noqa: E402

built = coreclr.layout(root=coreclr.coreclr_dir())
publish = str(built.publish_dir)
load("coreclr", runtime_config=str(built.runtime_config))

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
uv run python load_check.py
```

**Pass:** all four `loaded` lines, then the `RectangleRegion(X = 0.1, …)`
text, then the `Session` type. This shows CoreCLR can load the plugin and
resolve its WCF types.

| Error | Meaning |
|---|---|
| `FileNotFoundException: System.ServiceModel, Version=4.0.0.0` | the .NET Framework facade isn't found; the WCF packages don't map onto it. Try adding the `System.ServiceModel.Http` package, then the Mono fallback |
| `TypeLoadException` naming a `System.ServiceModel` type | that type isn't in the CoreCLR WCF client; the plugin needs a feature the packages lack |
| `BadImageFormatException` | Python and .NET are different architectures (stage 0) |

## Stage 4b: compile every plugin method (finds all missing WCF members)

Stage 4 only resolves types. A missing method shows up later, when .NET
compiles the first method that calls it. This check compiles every method in
the plugin with `RuntimeHelpers.PrepareMethod`. So one run lists every
missing member, instead of one per connect attempt. It makes no network
call. Save it as `jit_check.py`, outside the repo:

```python
import os
import sys

from pythonnet import load

from pytribeam.external_oem.oxford import coreclr  # noqa: E402

built = coreclr.layout(root=coreclr.coreclr_dir())
publish = str(built.publish_dir)
load("coreclr", runtime_config=str(built.runtime_config))

import clr  # noqa: E402

shim = str(built.shim_dir)
sys.path[:0] = [shim, publish, os.environ["AZTEC_PLUGIN_DIR"]]
for name in (
    "System.ServiceModel.Primitives",
    "System.ServiceModel.NetTcp",
    "System.ServiceModel.Duplex",
):
    clr.AddReference(name)
print("System.ServiceModel from:", clr.AddReference("System.ServiceModel").Location)
plugin = clr.AddReference("OINA.Plugin.AcquisitionClient")

import System  # noqa: E402
from System.Reflection import BindingFlags  # noqa: E402
from System.Runtime.CompilerServices import RuntimeHelpers  # noqa: E402

flags = (
    BindingFlags.Public
    | BindingFlags.NonPublic
    | BindingFlags.Instance
    | BindingFlags.Static
    | BindingFlags.DeclaredOnly
)
try:
    types = list(plugin.GetTypes())
except System.Reflection.ReflectionTypeLoadException as error:
    for loader in error.LoaderExceptions:
        print("TYPE LOAD:", loader.Message)
    types = [t for t in error.Types if t is not None]

failures = {}
compiled = 0
for t in types:
    is_delegate = t.BaseType is not None and t.BaseType.FullName == "System.MulticastDelegate"
    if t.ContainsGenericParameters or t.IsInterface or is_delegate:
        continue
    for m in list(t.GetConstructors(flags)) + list(t.GetMethods(flags)):
        if m.IsAbstract or m.ContainsGenericParameters:
            continue
        compiled += 1
        try:
            RuntimeHelpers.PrepareMethod(m.MethodHandle)
        except Exception as error:
            failures.setdefault(str(error).splitlines()[0], []).append(
                "%s::%s" % (t.FullName, m.Name)
            )

print("methods compiled:", compiled)
for message, users in failures.items():
    print("MISSING:", message)
    print("    in %d method(s), first: %s" % (len(users), users[0]))
print("distinct failures:", len(failures))
```

```bash
uv run python jit_check.py
```

**Pass:** `System.ServiceModel from:` names the `shim/` folder, and the only
failure left is the one below. Without the shim, it named `publish` (or
failed), and the `DuplexClientBase` failure was listed too.

One failure is expected and harmless: `DirectoryInfo.GetAccessControl()`,
in `AddAndRemoveSecurity::AddDirectorySecurity`. It sets Windows folder
permissions. The plugin calls it only when it creates its log folder (skipped:
pyTriBeam redirects the log) or its settings folder. On macOS the settings
folder is under `/usr/share`, so creating it fails before the permissions
call, and the plugin catches that error itself.

**First Mac run, without the shim (2026-12-23):** 1185 methods compiled, 2
distinct failures: the `DuplexClientBase` constructor (in all 3 proxy
constructors) and `GetAccessControl` (above). The shim (stage 3) fixes the
first.

## Stage 5: connect to AZtec (read only)

First check the network path from the Mac:

```bash
nc -vz <AZtec PC host> 22201
```

**Pass:** `succeeded`. Otherwise the AZtec PC's firewall blocks the port, or
AZtec isn't running.

Nothing needs setting after stage 3. pyTriBeam picks CoreCLR and the built
folders itself before it loads the plugin, so the check scripts, pytest and
`pytribeam_exp` all find the runtime, the shim and the WCF packages.

The shim must come before `publish` on the path. On 2026-12-23, stage 6 ran
with only `publish` on the path. The plugin then bound to the WCF package's
own `System.ServiceModel` facade and failed with the `DuplexClientBase` error.
pyTriBeam's default order puts the shim first.

Save this as `connect_check.py`, outside the repo:

```python
import logging
import sys

from pytribeam.external_oem.oxford.session import AztecSession

logging.basicConfig(level=logging.INFO)  # shows the folders pyTriBeam used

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
uv run python connect_check.py <AZtec PC host>
```

**Pass:** `ping: True`, AZtec's version, your profile names, and both detector
states. Nothing moves.

| Error | Meaning |
|---|---|
| `Nothing is listening at …` | the port check failed; see the `nc` step |
| `Access to the path '/usr/share/Oxford Instruments NanoAnalysis\Plugin\Logs' is denied` | the log redirect did not take effect; see below this table |
| `MissingMethodException` naming a `System.ServiceModel` member | the CoreCLR WCF client lacks a member the plugin calls; run stage 4b for the full list |
| `PlatformNotSupportedException` | the CoreCLR WCF client lacks a feature the binding uses (for example a reliable-session or security option) |
| a timeout after the port check passed | the TCP connection opened but the WCF handshake stalled. The plugin uses `SecurityMode.None`, so the client must too; report the output |

**The log folder (found on the first Mac run).** The plugin's `Session` class
sets up its own log the first time it is used. Read from the DLL's IL (AZtec
6.1 SDK), `Logger.Initialize` creates
`<CommonApplicationData>/Oxford Instruments NanoAnalysis\Plugin\Logs` only
when log4net has no `RollingFileAppender` yet. On macOS that folder is under
`/usr/share`, which no user can write, so the first Mac run failed there.

pyTriBeam now adds that appender itself before it touches `Session`, on every
platform except Windows (`_dotnet.DotNetApi._native_log_redirect`). The
plugin then skips the folder. Its log goes to
`~/Library/Logs/pytribeam/plugin-client-log.txt`, or to
`$AZTEC_PLUGIN_LOG_DIR` when that is set.

**Pass:** the `/usr/share` error is gone, and
`~/Library/Logs/pytribeam/plugin-client-log.txt` exists after the run. If the
run prints `Could not redirect the AZtec plugin log`, paste that line: it
names the step that failed.

Verified on the second Mac run (2026-12-23): `Session` initialized, and the
connect got as far as building the first WCF proxy. The file
`~/Library/Logs/pytribeam/plugin-client-log.txt` exists, so the redirect
created it. It was empty because the plugin's first log line in
`Session.Connect` comes after the 3 proxies are built, and building the first
proxy threw. The plugin also writes `PluginSettings.xml` into a second shared
folder; that code catches its own errors, so a failure there only adds an
"Error creating settings folders" line to the plugin log.

Events matter too. AZtec reports acquisition, export and motion progress
through WCF duplex callbacks. Stage 5 doesn't prove those arrive. Stage 7
does.

## Stage 6: the read-only hardware tests

With the stage 5 variables still set, and `.env` filled in as for the
hardware session (`PYTRIBEAM_TEST_OEM=oxford`, the host and both profiles):

```bash
uv run pytest tests/oxford -m oxford_hardware -v -o tmp_path_retention_policy=failed
```

**Pass:** `test_oxford_adapter_hardware.py` passes 7 of 7. The AutoScript
tests skip.

`PYTRIBEAM_OXFORD_PROJECT_FOLDER` is a folder **on the AZtec PC**, and it
must already exist there. From a Mac, AZtec is always remote, so pyTriBeam
cannot create it. If it is unset, the tests use the default
`C:/pytribeam_projects`. If that folder is missing on the AZtec PC,
`test_preflight` fails with "Project could not be created as the selected
location does not exist".

First Mac run (2026-12-23): 6 of 7 passed. `test_preflight` failed for that
reason. AZtec's reply came back as a `ProjectStateChanged` event, so WCF
duplex callbacks do reach the Mac.

If the tests fail with the `DuplexClientBase` error, the pytest process did
not see `$AZTEC_WCF_DIRS`. Check it with `echo $AZTEC_WCF_DIRS` in the same
shell.

## Stage 7: preflight through the hardware check script

```bash
uv run python scripts/oxford_hardware_check.py --exp-dir ~/pytribeam_runs/mac_1
```

**Pass:** `Preflight passed`. Preflight loads both profiles and waits for
AZtec's "profile loaded" event, so this is the first check that **duplex
callbacks reach the Mac**.

**First Mac run with motion (2026-12-23, AZtec 6.1.8733.1 in simulation):
the EBSD insert hung.** AZtec inserted the camera, but pyTriBeam's cached
state stopped at `MOVING_IN` 0.27 s after `DriveIn`. Ctrl+C did nothing.
The disconnect came at 09:50:09, which is 120 s (the insert timeout) plus
600 s after the last state update. 600 s is the plugin's `SendTimeout`
(`TimeSpan(0, 10, 0)` in `BindingHelper.GetBindingForAddress`).

Likely cause (read from the IL, not yet confirmed on the Mac):

- The plugin's `EbsdInsertionControl.OnStatusChanged` runs on every status
  callback. It makes a synchronous call back to the server,
  `CanInsertTo`, before it stores the new state.
- The callback classes are marked
  `[CallbackBehavior(ConcurrencyMode = Reentrant, UseSynchronizationContext = false)]`.
- On .NET Framework, `Reentrant` lets the client read the reply, and the next
  callback, while a callback handler waits on an outgoing call.
- If the CoreCLR WCF client dispatches callbacks one at a time, the next
  status callback waits behind the first. The `CanInsertTo` reply then
  queues behind it. Nothing moves again until the 600 s `SendTimeout`.
- pyTriBeam's insert timeout then sends `Stop`. That call waits behind the
  same queue, so the Python main thread stays inside .NET for 600 s and
  ignores Ctrl+C.

The AZtec simulator sends status updates about every 0.25 s. The hardware
sent them about every 2 s. So a second callback arriving during
`CanInsertTo` is more likely in simulation.

**What changed after that run:**

- The shim (stage 3) sets the plugin's callbacks to
  `ConcurrencyMode.Multiple`. Rebuild it, then rerun this stage with motion.
  Set `AZTEC_CALLBACK_CONCURRENCY=Reentrant` to keep the plugin's own setting
  and reproduce the hang.
- A Stop sent after a fault or timeout now waits at most 10 s
  (`detectors.STOP_WAIT_S`), so a blocked connection can no longer hold
  Ctrl+C for 600 s.

**Pass, with Multiple:**

- `oxford_debug.log` shows an `insert at …` line about every 0.25 s, with
  the position rising to 250 mm, then `insert complete`.
- The `WcfShim:` lines say `-> Multiple`.

`Multiple` runs callbacks in parallel, so an older state update could be
stored after a newer one.

**Second Mac run with motion (2026-12-23, Multiple):** updates arrived every
0.25 s, and the retract completed, 250 mm to 0 mm in 40 s. The insert failed
for a different reason: the cached state ended at `INTERMEDIATE, NOT_MOVING,
249.3 mm`, while AZtec had the camera `IN` at 250.0 mm (the next session read
that at once). The last callback had been stored out of order. pyTriBeam took
the stale state for a stop, sent a second `DriveIn`, then raised "after 2
drive-in command(s)".

Fixed since: when the cached state says a move stopped short, pyTriBeam asks
AZtec directly before it decides (`insertion_state(fresh=True)`, one server
call). The log shows that read as `… read from AZtec: …`.

**Pass now:** `insert complete` at about 250 mm, a single `DriveIn` on the
simulator, and `retract complete`.

**Third Mac run with motion (2026-12-23): stage 7 passed.** Connect,
preflight, EBSD insert, one map with its export, and retract all completed.
The only warning was the expected one: the AZtec project folder is on the
AZtec PC, so pyTriBeam cannot check the `.ebsp` file from the Mac.

Only after this passes, and with someone watching the chamber, try one map:
`--allow-motion --slices 1`. That checks the long-running acquisition and
export events.

## What to send back

1. The first stage that failed, and its full output.
2. `dotnet --info` (the runtime section) and `uv run python -VV`.
3. The NuGet package versions from stage 3
   (`versions.txt` in the stage 3 folder).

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
