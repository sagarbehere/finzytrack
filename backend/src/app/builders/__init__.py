"""Builders of the engine's write requests that several slices share (shared-layer §7.1: "a new layer `app.builders`
… between the slices' line and `app.ops`", I-investments [JR2-T9]; created by A-accounts AC4b, S2006, as T12 of the
S1040 dependency review planned): pure functions from a slice's decided values to a mutator's request, so Accounts'
balance checks and Investments' events write one shape. A builder decides nothing (no read, no policy): its caller
has checked the values."""
