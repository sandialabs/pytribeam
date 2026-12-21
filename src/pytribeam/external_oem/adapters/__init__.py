"""Backend adapters for the external OEM dispatcher.

One module per `ExternalBackend`; see the adapter contract in
`pytribeam.external_oem.dispatch`. `tfs_laser` calls ThermoFisher LaserControl
(`Laser.PythonControl`), which imports no AutoScript.
"""
