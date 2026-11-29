"""The app's boot (ARCHITECTURE.md §2.2 `boot/`; ADR-0019; S0173): the boot's end from its recover-all and the
assessment of the workspace it was asked to open (`core`, pure), and the holder that runs that sequence and publishes
its state for `GET /api/boot` (`sequence`). The lifecycle executor, migrations and content packs join here in M3."""
